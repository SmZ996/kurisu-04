import { describe, expect, it } from 'vitest';
import {
  NearFieldVoiceDetector,
  PCM_FRAME_BYTES,
  PCM_FRAME_SAMPLES,
  PcmFramePacker,
  downsampleFloat32ToInt16
} from '../src/renderer/audio/pcmResampler';
import {
  StreamingVoicePlayer,
  type PlaybackTelemetrySnapshot
} from '../src/renderer/audio/voicePlayer';
import { parseAudioServerMessage } from '../src/renderer/net/audioWsClient';
import {
  formatSttTestFeedback,
  normalizeSttEngineChoice
} from '../src/renderer/settings/sttPanel';

describe('WP-5.2 Phase 5 STT Resampler, VoicePlayer Ducking/Telemetry & /ws/audio Contract', () => {
  it('downsamples 48kHz Float32 to exact 16kHz Int16 little-endian 3200-byte (100ms) frames', () => {
    // 48000Hz * 0.25s = 12000 input samples -> 4000 output samples @ 16kHz -> 2 full frames + 800 buffered
    const input = new Float32Array(12000);
    for (let i = 0; i < input.length; i += 1) {
      input[i] = Math.sin((2 * Math.PI * 440 * i) / 48000) * 0.5;
    }

    const downsampled = downsampleFloat32ToInt16(input, 48000, 16000);
    expect(downsampled.length).toBe(4000);

    const packer = new PcmFramePacker();
    const frames = packer.pushFloat32(input, 48000);
    expect(frames).toHaveLength(2);
    expect(packer.bufferedSamples).toBe(800);

    for (const f of frames) {
      expect(f.sampleCount).toBe(PCM_FRAME_SAMPLES);
      expect(f.buffer.byteLength).toBe(PCM_FRAME_BYTES);
      expect(f.rms).toBeGreaterThan(0.2);
      expect(f.rms).toBeLessThan(0.6);
    }

    // Flush trailing 800 samples as padded 3200-byte final frame
    const tail = packer.flushPadded();
    expect(tail).not.toBeNull();
    expect(tail!.buffer.byteLength).toBe(PCM_FRAME_BYTES);
    expect(packer.bufferedSamples).toBe(0);
  });

  it('requires >= 180ms sustained near-field speech before triggering soft ducking', () => {
    const detector = new NearFieldVoiceDetector(0.045, 180);

    // Single brief 100ms cough/key tap -> must NOT duck
    expect(detector.feed(0.12, 100)).toBe(false);
    // Followed by silence -> resets accumulator
    expect(detector.feed(0.01, 100)).toBe(false);
    // Two consecutive 100ms speech frames (200ms >= 180ms) -> triggers duck
    expect(detector.feed(0.09, 100)).toBe(false);
    expect(detector.feed(0.08, 100)).toBe(true);
  });

  it('tracks spoken_utterance_ids, soft ducking gain, and emits idle telemetry on interrupt()', () => {
    const telemetryLog: PlaybackTelemetrySnapshot[] = [];
    const player = new StreamingVoicePlayer({
      onPlaybackTelemetry: (snap) => telemetryLog.push(snap)
    });

    // Soft ducking transitions cleanly between 1.0 and 0.22
    expect(player.isDucked()).toBe(false);
    expect(player.getCurrentGainTarget()).toBe(1.0);
    player.setDucking(true);
    expect(player.isDucked()).toBe(true);
    expect(player.getCurrentGainTarget()).toBe(0.22);

    // Record spoken sentence chunkIds for active turn (chunkId distinct from turn utteranceId)
    player.recordSpokenUtterance('srv-chunk-1', 'utt-turn-1');
    player.recordSpokenUtterance('srv-chunk-1', 'utt-turn-1'); // deduplicated
    player.recordSpokenUtterance('srv-chunk-2', 'utt-turn-1');
    expect(player.getSpokenUtteranceIds()).toEqual(['srv-chunk-1', 'srv-chunk-2']);
    expect(telemetryLog[telemetryLog.length - 1]).toEqual({
      playing: true,
      activeUtteranceId: 'utt-turn-1',
      spokenUtteranceIds: ['srv-chunk-1', 'srv-chunk-2']
    });

    // Interrupt immediately clears ducking, clears spoken list, and reports spoken ids in final telemetry
    player.interrupt();
    expect(player.isDucked()).toBe(false);
    expect(player.getCurrentGainTarget()).toBe(1.0);
    expect(player.getSpokenUtteranceIds()).toEqual([]);

    const lastSnap = telemetryLog[telemetryLog.length - 1];
    expect(lastSnap).toEqual({
      playing: false,
      activeUtteranceId: null,
      spokenUtteranceIds: ['srv-chunk-1', 'srv-chunk-2']
    });
  });

  it('parses /ws/audio server stt.status, stt.transcript, and stt.interrupt frames strictly', () => {
    const status = parseAudioServerMessage(
      JSON.stringify({
        type: 'stt.status',
        state: 'listening',
        provider: 'bailian',
        mode: 'auto',
        detail: 'cn-beijing connected'
      })
    );
    expect(status).toEqual({
      type: 'stt.status',
      state: 'listening',
      provider: 'bailian',
      mode: 'auto',
      detail: 'cn-beijing connected'
    });

    const transcript = parseAudioServerMessage(
      JSON.stringify({
        type: 'stt.transcript',
        text: '红莉栖帮我查一下今天的天气',
        is_final: true
      })
    );
    expect(transcript).toEqual({
      type: 'stt.transcript',
      text: '红莉栖帮我查一下今天的天气',
      is_final: true
    });

    const abort = parseAudioServerMessage(
      JSON.stringify({
        type: 'stt.interrupt',
        turn_epoch: 7,
        action: 'abort',
        reason: 'speech_word'
      })
    );
    expect(abort).toEqual({
      type: 'stt.interrupt',
      turn_epoch: 7,
      action: 'abort',
      reason: 'speech_word'
    });

    // Reject malformed or unknown action frames
    expect(parseAudioServerMessage('not-json')).toBeNull();
    expect(
      parseAudioServerMessage(
        JSON.stringify({ type: 'stt.interrupt', turn_epoch: 2, action: 'invalid' })
      )
    ).toBeNull();
  });

  it('normalizes Tab 3 STT engine choices and formats probe feedback cleanly in Chinese', () => {
    expect(normalizeSttEngineChoice('bailian')).toBe('bailian');
    expect(normalizeSttEngineChoice('soniox')).toBe('soniox');
    expect(normalizeSttEngineChoice('local_offline')).toBe('local_offline');
    expect(normalizeSttEngineChoice('disabled')).toBe('bailian');

    const okMsg = formatSttTestFeedback({
      ok: true,
      provider: 'bailian',
      detected_region: 'cn-beijing',
      latency_ms: 142,
      detail: '握手成功'
    });
    expect(okMsg).toContain('cn-beijing');
    expect(okMsg).toContain('142ms');

    const errMsg = formatSttTestFeedback({
      ok: false,
      provider: 'soniox',
      detected_region: '',
      latency_ms: 0,
      detail: '缺少 API Key'
    });
    expect(errMsg).toContain('未通过');
    expect(errMsg).toContain('缺少 API Key');
  });
});
