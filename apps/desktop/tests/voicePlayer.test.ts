import fs from 'node:fs';
import path from 'node:path';
import Ajv2020 from 'ajv/dist/2020';
import { describe, expect, it } from 'vitest';
import {
  LipSyncSmoother,
  StreamingVoicePlayer,
  VoiceQueueController,
  computeRmsFromTimeDomain,
  decodeBase64ToBytes,
  generateMockSpeechWav,
  sampleEnvelopeAtProgress
} from '../src/renderer/audio/voicePlayer';
import { buildSystemToggleMessage, type TtsMode } from '../src/shared/protocol';

const REPO_ROOT = path.resolve(__dirname, '../../..');
const SCHEMA_PATH = path.resolve(REPO_ROOT, 'shared/ws-protocol.schema.json');
const schema = JSON.parse(fs.readFileSync(SCHEMA_PATH, 'utf8'));
const ajv = new Ajv2020({ allErrors: true, strict: false });
const validate = ajv.compile(schema);

describe('WP-3.2 LipSyncSmoother, VoiceQueueController & TTS Mode Contract', () => {
  it('applies noise gate, asymmetric fast-attack/slow-release smoothing, and snaps cleanly to 0.0', () => {
    const smoother = new LipSyncSmoother({
      alphaAttack: 0.4,
      alphaRelease: 0.18,
      noiseGate: 0.035,
      gain: 3.2,
      zeroSnapThreshold: 0.008
    });

    // Below noise gate must stay strictly 0
    expect(smoother.updateFromRms(0.01)).toBe(0);
    expect(smoother.updateFromRms(0.035)).toBe(0);

    // Fast attack on voiced RMS
    const v1 = smoother.updateFromRms(0.28);
    expect(v1).toBeGreaterThan(0.25);
    const v2 = smoother.updateFromRms(0.28);
    expect(v2).toBeGreaterThan(v1);
    expect(v2).toBeLessThanOrEqual(1.0);

    // Slower release on silence
    const peak = smoother.value;
    const afterOneSilentFrame = smoother.updateFromRms(0);
    expect(afterOneSilentFrame).toBeLessThan(peak);
    expect(peak - afterOneSilentFrame).toBeCloseTo(peak * 0.18, 4);

    // Converges and snaps cleanly to exact 0.0
    for (let i = 0; i < 40; i += 1) {
      smoother.updateFromRms(0);
    }
    expect(smoother.value).toBe(0);

    // Hard reset immediately closes mouth
    smoother.updateTarget(0.9);
    expect(smoother.value).toBeGreaterThan(0);
    smoother.reset();
    expect(smoother.value).toBe(0);
  });

  it('computes accurate time-domain RMS and interpolates mouth_envelope arrays', () => {
    const silent = new Float32Array(128);
    expect(computeRmsFromTimeDomain(silent)).toBe(0);

    const constantHalf = new Float32Array(128).fill(0.5);
    expect(computeRmsFromTimeDomain(constantHalf)).toBeCloseTo(0.5, 5);

    const env = [0.0, 0.5, 1.0, 0.2];
    expect(sampleEnvelopeAtProgress(env, 0)).toBeCloseTo(0.0, 5);
    expect(sampleEnvelopeAtProgress(env, 0.5)).toBeCloseTo(0.75, 5);
    expect(sampleEnvelopeAtProgress(env, 1)).toBeCloseTo(0.2, 5);
  });

  it('preserves FIFO order within same utterance_id and interrupts cleanly on new utterance_id', () => {
    const q = new VoiceQueueController();

    expect(q.enqueue({ utteranceId: 'u1', audioB64: 'AAA=' })).toEqual({ interrupted: false });
    expect(q.enqueue({ utteranceId: 'u1', audioB64: 'BBB=' })).toEqual({ interrupted: false });
    expect(q.pendingCount).toBe(2);
    expect(q.currentUtteranceId).toBe('u1');

    // Different utterance_id interrupts and discards stale queued chunks
    expect(q.enqueue({ utteranceId: 'u2', audioB64: 'CCC=' })).toEqual({ interrupted: true });
    expect(q.pendingCount).toBe(1);
    expect(q.currentUtteranceId).toBe('u2');
    expect(q.shift()?.audioB64).toBe('CCC=');
    expect(q.pendingCount).toBe(0);

    // Explicit clear resets active utterance
    q.clear();
    expect(q.currentUtteranceId).toBeNull();
  });

  it('generates valid RIFF/WAVE PCM mock audio + normalized 30Hz envelope', () => {
    const mock = generateMockSpeechWav(1.0, 320);
    expect(mock.audioMime).toBe('audio/wav');
    expect(mock.mouthEnvelope.length).toBe(30);
    expect(Math.max(...mock.mouthEnvelope)).toBeGreaterThan(0.5);
    expect(Math.min(...mock.mouthEnvelope)).toBe(0);

    const bytes = decodeBase64ToBytes(mock.audioB64);
    const header = String.fromCharCode(bytes[0], bytes[1], bytes[2], bytes[3]);
    const wave = String.fromCharCode(bytes[8], bytes[9], bytes[10], bytes[11]);
    expect(header).toBe('RIFF');
    expect(wave).toBe('WAVE');
  });

  it('validates all three system.toggle(tts_mode) values against ws-protocol.schema.json (Ajv Draft 2020-12)', () => {
    const modes: TtsMode[] = ['bubble_only', 'fish_audio', 'gpt_sovits'];
    for (const mode of modes) {
      const msg = buildSystemToggleMessage({ target: 'tts_mode', value: mode });
      expect(validate(msg), JSON.stringify(validate.errors)).toBe(true);
    }

    // Invalid mode must be rejected by Schema
    const invalid = {
      type: 'system.toggle',
      payload: { target: 'tts_mode', value: 'unknown_tts' }
    };
    expect(validate(invalid)).toBe(false);
  });

  it('presents queued chunks in strict FIFO order (including headless fallback & silent terminal frames)', async () => {
    const presented: Array<{ text?: string; expr?: string; isFinal?: boolean }> = [];
    const player = new StreamingVoicePlayer({
      onChunkPresent: (chunk) => {
        presented.push({
          text: chunk.textChunk,
          expr: chunk.expression,
          isFinal: chunk.isFinal
        });
      }
    });

    player.enqueue({
      utteranceId: 'u-sync',
      audioB64: generateMockSpeechWav(0.2).audioB64,
      textChunk: '第一句。',
      expression: 'calm',
      isFinal: false
    });
    player.enqueue({
      utteranceId: 'u-sync',
      audioB64: generateMockSpeechWav(0.2).audioB64,
      textChunk: '第二句！',
      expression: 'flustered',
      isFinal: false
    });
    player.enqueue({
      utteranceId: 'u-sync',
      textChunk: '',
      isFinal: true
    });

    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(presented).toEqual([
      { text: '第一句。', expr: 'calm', isFinal: false },
      { text: '第二句！', expr: 'flustered', isFinal: false },
      { text: '', expr: undefined, isFinal: true }
    ]);
    player.dispose();
  });
});
