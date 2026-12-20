/**
 * Pure-memory audio DSP helpers for Phase 5 STT:
 * - Anti-aliased Float32 -> 16000 Hz Int16 signed little-endian mono PCM downsampling
 * - Exact 100ms (1600 samples = 3200 bytes) binary frame packer
 * - 180ms sustained near-field voice detector for soft ducking during speaker playback
 */

export const TARGET_STT_SAMPLE_RATE = 16000;
export const PCM_FRAME_SAMPLES = 1600; // 100ms @ 16kHz
export const PCM_FRAME_BYTES = PCM_FRAME_SAMPLES * 2; // 3200 bytes (Int16 little-endian)

function clampSample(v: number): number {
  if (!Number.isFinite(v)) return 0;
  return v > 1 ? 1 : v < -1 ? -1 : v;
}

export function float32ToInt16Sample(v: number): number {
  const c = clampSample(v);
  return c < 0 ? Math.round(c * 0x8000) : Math.round(c * 0x7fff);
}

/**
 * Downsamples arbitrary mono Float32 PCM (e.g. 48000Hz / 44100Hz / 16000Hz) to 16000Hz Int16
 * using box-filter anti-aliasing averaging.
 */
export function downsampleFloat32ToInt16(
  input: Float32Array,
  inputSampleRate: number,
  targetSampleRate = TARGET_STT_SAMPLE_RATE
): Int16Array {
  if (input.length === 0) return new Int16Array(0);
  if (!Number.isFinite(inputSampleRate) || inputSampleRate <= 0) {
    return new Int16Array(0);
  }

  if (Math.round(inputSampleRate) === targetSampleRate) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i += 1) {
      out[i] = float32ToInt16Sample(input[i]);
    }
    return out;
  }

  const ratio = inputSampleRate / targetSampleRate;
  const outputLength = Math.floor(input.length / ratio);
  if (outputLength <= 0) return new Int16Array(0);

  const out = new Int16Array(outputLength);
  let offsetBuffer = 0;

  for (let i = 0; i < outputLength; i += 1) {
    const nextOffsetBuffer = Math.min(input.length, Math.round((i + 1) * ratio));
    let accum = 0;
    let count = 0;
    for (let j = offsetBuffer; j < nextOffsetBuffer; j += 1) {
      accum += input[j];
      count += 1;
    }
    const avg = count > 0 ? accum / count : input[Math.min(offsetBuffer, input.length - 1)];
    out[i] = float32ToInt16Sample(avg);
    offsetBuffer = nextOffsetBuffer;
  }

  return out;
}

/**
 * Computes normalized RMS in [0, 1] from an Int16 PCM frame.
 */
export function computeInt16Rms(samples: Int16Array): number {
  if (samples.length === 0) return 0;
  let sumSq = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const norm = samples[i] / 32768;
    sumSq += norm * norm;
  }
  return Math.sqrt(sumSq / samples.length);
}

/**
 * Encodes an Int16Array into a strict little-endian ArrayBuffer (3200 bytes for 1600 samples).
 */
export function encodeInt16LittleEndian(samples: Int16Array): ArrayBuffer {
  const buf = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buf);
  for (let i = 0; i < samples.length; i += 1) {
    view.setInt16(i * 2, samples[i], true);
  }
  return buf;
}

export interface PackedPcmFrame {
  buffer: ArrayBuffer;
  rms: number;
  sampleCount: number;
}

/**
 * Accumulates incoming 16kHz Int16 samples and emits exact 1600-sample (3200-byte, 100ms)
 * little-endian PCM frames.
 */
export class PcmFramePacker {
  private readonly frameSamples: number;
  private pending: Int16Array;
  private pendingLen = 0;

  constructor(frameSamples = PCM_FRAME_SAMPLES) {
    this.frameSamples = Math.max(160, frameSamples);
    this.pending = new Int16Array(this.frameSamples * 4);
  }

  get bufferedSamples(): number {
    return this.pendingLen;
  }

  pushFloat32(input: Float32Array, inputSampleRate: number): PackedPcmFrame[] {
    const int16 = downsampleFloat32ToInt16(input, inputSampleRate, TARGET_STT_SAMPLE_RATE);
    return this.pushInt16(int16);
  }

  pushInt16(samples: Int16Array): PackedPcmFrame[] {
    if (samples.length === 0) return [];
    this.ensureCapacity(this.pendingLen + samples.length);
    this.pending.set(samples, this.pendingLen);
    this.pendingLen += samples.length;

    const frames: PackedPcmFrame[] = [];
    let readOffset = 0;

    while (this.pendingLen - readOffset >= this.frameSamples) {
      const slice = this.pending.subarray(readOffset, readOffset + this.frameSamples);
      frames.push({
        buffer: encodeInt16LittleEndian(slice),
        rms: computeInt16Rms(slice),
        sampleCount: this.frameSamples
      });
      readOffset += this.frameSamples;
    }

    if (readOffset > 0) {
      const remaining = this.pendingLen - readOffset;
      if (remaining > 0) {
        this.pending.copyWithin(0, readOffset, this.pendingLen);
      }
      this.pendingLen = remaining;
    }

    return frames;
  }

  /**
   * Pads and flushes any remaining samples as a final frame (useful right before ptt_end).
   */
  flushPadded(): PackedPcmFrame | null {
    if (this.pendingLen === 0) return null;
    const padded = new Int16Array(this.frameSamples);
    padded.set(this.pending.subarray(0, this.pendingLen), 0);
    this.pendingLen = 0;
    return {
      buffer: encodeInt16LittleEndian(padded),
      rms: computeInt16Rms(padded),
      sampleCount: this.frameSamples
    };
  }

  reset(): void {
    this.pendingLen = 0;
  }

  private ensureCapacity(needed: number): void {
    if (needed <= this.pending.length) return;
    let nextSize = this.pending.length * 2;
    while (nextSize < needed) nextSize *= 2;
    const next = new Int16Array(nextSize);
    next.set(this.pending.subarray(0, this.pendingLen), 0);
    this.pending = next;
  }
}

/**
 * Tracks sustained near-field speech energy after Chromium AEC3 to trigger soft ducking
 * only when user speech lasts >= sustainMs (default 180ms), ignoring brief coughs / key taps.
 */
export class NearFieldVoiceDetector {
  private readonly rmsThreshold: number;
  private readonly sustainMs: number;
  private sustainedMs = 0;

  constructor(rmsThreshold = 0.045, sustainMs = 180) {
    this.rmsThreshold = rmsThreshold;
    this.sustainMs = sustainMs;
  }

  /**
   * Feeds a frame's RMS and duration (ms). Returns true when sustained speech exceeds threshold.
   */
  feed(rms: number, frameDurationMs = 100): boolean {
    if (rms >= this.rmsThreshold) {
      this.sustainedMs += frameDurationMs;
    } else {
      this.sustainedMs = 0;
    }
    return this.sustainedMs >= this.sustainMs;
  }

  reset(): void {
    this.sustainedMs = 0;
  }
}
