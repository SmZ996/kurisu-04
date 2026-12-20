/**
 * In-process Chromium AEC3 microphone capture pipeline.
 *
 * Runs inside the SAME renderer process as WebAudio TTS playback so Chromium's
 * industrial-grade AEC3 automatically uses Kurisu's speaker playback as its reference
 * signal to suppress speaker echo without any native C++ addon.
 */

import { PcmFramePacker, type PackedPcmFrame } from './pcmResampler';

const WORKLET_PROCESSOR_SOURCE = `
class KurisuPcmTapProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (input && input.length > 0 && input[0] && input[0].length > 0) {
      const channel = input[0];
      const copy = new Float32Array(channel.length);
      copy.set(channel);
      this.port.postMessage(copy, [copy.buffer]);
    }
    return true;
  }
}
registerProcessor('kurisu-pcm-tap', KurisuPcmTapProcessor);
`;

export interface MicCaptureOptions {
  onFrame: (frame: PackedPcmFrame) => void;
  onError?: (err: Error) => void;
}

export class MicCaptureEngine {
  private readonly options: MicCaptureOptions;
  private readonly packer = new PcmFramePacker();

  private audioCtx: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private scriptNode: ScriptProcessorNode | null = null;
  private silentGain: GainNode | null = null;
  private workletBlobUrl: string | null = null;
  private active = false;
  private currentDeviceId = '';

  constructor(options: MicCaptureOptions) {
    this.options = options;
  }

  isActive(): boolean {
    return this.active;
  }

  getActiveDeviceId(): string {
    return this.currentDeviceId;
  }

  async start(micDeviceId = ''): Promise<boolean> {
    if (this.active && this.currentDeviceId === micDeviceId) {
      return true;
    }
    if (this.active) {
      this.stop();
    }

    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      this.options.onError?.(new Error('当前环境不支持麦克风采集'));
      return false;
    }

    const baseAudioConstraints: MediaTrackConstraints = {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: 1
    };

    let stream: MediaStream | null = null;
    try {
      if (micDeviceId) {
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            audio: {
              ...baseAudioConstraints,
              deviceId: { exact: micDeviceId }
            },
            video: false
          });
        } catch {
          // Selected mic disconnected or unavailable -> automatically fall back to default mic
          stream = await navigator.mediaDevices.getUserMedia({
            audio: baseAudioConstraints,
            video: false
          });
        }
      } else {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: baseAudioConstraints,
          video: false
        });
      }
    } catch (err) {
      const error = err instanceof Error ? err : new Error(String(err));
      this.options.onError?.(error);
      return false;
    }

    const AudioCtxCtor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtxCtor) {
      this.releaseStream(stream);
      this.options.onError?.(new Error('WebAudio AudioContext 不可用'));
      return false;
    }

    try {
      const ctx = new AudioCtxCtor();
      if (ctx.state === 'suspended') {
        await ctx.resume().catch(() => undefined);
      }

      const source = ctx.createMediaStreamSource(stream);
      const silentGain = ctx.createGain();
      silentGain.gain.value = 0;
      silentGain.connect(ctx.destination);

      this.audioCtx = ctx;
      this.mediaStream = stream;
      this.sourceNode = source;
      this.silentGain = silentGain;
      this.packer.reset();

      const inputSampleRate = ctx.sampleRate || 48000;

      if (ctx.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
        try {
          const blob = new Blob([WORKLET_PROCESSOR_SOURCE], {
            type: 'application/javascript'
          });
          this.workletBlobUrl = URL.createObjectURL(blob);
          await ctx.audioWorklet.addModule(this.workletBlobUrl);
          const worklet = new AudioWorkletNode(ctx, 'kurisu-pcm-tap', {
            numberOfInputs: 1,
            numberOfOutputs: 1,
            channelCount: 1
          });
          worklet.port.onmessage = (ev: MessageEvent<Float32Array>) => {
            if (!this.active || !ev.data) return;
            const frames = this.packer.pushFloat32(ev.data, inputSampleRate);
            for (const frame of frames) {
              this.options.onFrame(frame);
            }
          };
          source.connect(worklet);
          worklet.connect(silentGain);
          this.workletNode = worklet;
        } catch {
          this.attachScriptProcessorFallback(ctx, source, silentGain, inputSampleRate);
        }
      } else {
        this.attachScriptProcessorFallback(ctx, source, silentGain, inputSampleRate);
      }

      this.active = true;
      this.currentDeviceId = micDeviceId;
      return true;
    } catch (err) {
      this.stop();
      const error = err instanceof Error ? err : new Error(String(err));
      this.options.onError?.(error);
      return false;
    }
  }

  /**
   * Flushes any trailing buffered PCM samples (e.g. when releasing PTT) and stops the microphone.
   */
  flushAndStop(): void {
    if (this.active) {
      const tail = this.packer.flushPadded();
      if (tail) {
        this.options.onFrame(tail);
      }
    }
    this.stop();
  }

  /**
   * Immediately releases the microphone hardware and disconnects all audio nodes.
   */
  stop(): void {
    this.active = false;
    this.currentDeviceId = '';
    this.packer.reset();

    if (this.workletNode) {
      try {
        this.workletNode.port.onmessage = null;
        this.workletNode.disconnect();
      } catch {
        // ignore
      }
      this.workletNode = null;
    }

    if (this.scriptNode) {
      try {
        this.scriptNode.onaudioprocess = null;
        this.scriptNode.disconnect();
      } catch {
        // ignore
      }
      this.scriptNode = null;
    }

    if (this.sourceNode) {
      try {
        this.sourceNode.disconnect();
      } catch {
        // ignore
      }
      this.sourceNode = null;
    }

    if (this.silentGain) {
      try {
        this.silentGain.disconnect();
      } catch {
        // ignore
      }
      this.silentGain = null;
    }

    if (this.workletBlobUrl) {
      URL.revokeObjectURL(this.workletBlobUrl);
      this.workletBlobUrl = null;
    }

    if (this.mediaStream) {
      this.releaseStream(this.mediaStream);
      this.mediaStream = null;
    }

    if (this.audioCtx) {
      void this.audioCtx.close().catch(() => undefined);
      this.audioCtx = null;
    }
  }

  private attachScriptProcessorFallback(
    ctx: AudioContext,
    source: MediaStreamAudioSourceNode,
    silentGain: GainNode,
    inputSampleRate: number
  ): void {
    const proc = ctx.createScriptProcessor(2048, 1, 1);
    proc.onaudioprocess = (ev) => {
      if (!this.active) return;
      const input = ev.inputBuffer.getChannelData(0);
      const frames = this.packer.pushFloat32(input, inputSampleRate);
      for (const frame of frames) {
        this.options.onFrame(frame);
      }
    };
    source.connect(proc);
    proc.connect(silentGain);
    this.scriptNode = proc;
  }

  private releaseStream(stream: MediaStream): void {
    for (const track of stream.getTracks()) {
      try {
        track.stop();
      } catch {
        // ignore
      }
    }
  }
}
