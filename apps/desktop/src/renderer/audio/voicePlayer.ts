/**
 * WebAudio streaming sentence queue & real-time ParamMouthOpenY lip-sync engine.
 *
 * - Serial FIFO playback per utterance_id (never overlaps two sentences).
 * - Immediate interruption on new user.chat, new utterance_id, bubble_only switch, or hibernate.
 * - AnalyserNode time-domain RMS primary lip-sync with mouth_envelope fallback.
 * - Asymmetric exponential smoothing (fast attack, gentle release) + noise gate + clean zero close.
 * - Silent graceful fallback on corrupt/undecodable audio frames so subtitles keep working.
 */

export interface VoiceChunkInput {
  utteranceId: string;
  /** Per-sentence WS frame ID (`msg.id`) for surgical sentence-level spoken memory truncation on interrupt. */
  chunkId?: string;
  /** Raw Base64 audio payload; omit or pass '' for a silent FIFO presentation step (e.g. terminal frame or mid-turn fallback). */
  audioB64?: string;
  audioMime?: string | null;
  mouthEnvelope?: number[] | null;
  textChunk?: string;
  expression?: string;
  motion?: string;
  isFinal?: boolean;
}

export interface LipSyncSmootherOptions {
  /** Fast opening attack factor in (0, 1], default 0.40 */
  alphaAttack?: number;
  /** Gentle closing release factor in (0, 1], default 0.18 */
  alphaRelease?: number;
  /** Floor noise gate below which raw amplitude is treated as 0, default 0.035 */
  noiseGate?: number;
  /** Gain multiplier applied after noise gate, default 3.2 */
  gain?: number;
  /** Values below this threshold snap cleanly to 0.0 */
  zeroSnapThreshold?: number;
}

function clamp01(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return 0;
  return v >= 1 ? 1 : v;
}

/**
 * Strips optional `data:<mime>;base64,` prefix and decodes Base64 into Uint8Array.
 */
export function decodeBase64ToBytes(input: string): Uint8Array {
  const trimmed = input.trim();
  const prefixMatch = /^data:[^;,]+;base64,/i.exec(trimmed);
  const pure = prefixMatch ? trimmed.slice(prefixMatch[0].length) : trimmed;
  if (!pure) return new Uint8Array(0);

  if (typeof atob === 'function') {
    const binary = atob(pure);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  }
  return new Uint8Array(Buffer.from(pure, 'base64'));
}

/**
 * Computes normalized RMS energy in [0, 1] from WebAudio Float32 time-domain samples.
 */
export function computeRmsFromTimeDomain(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sumSq = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const s = samples[i];
    sumSq += s * s;
  }
  return Math.sqrt(sumSq / samples.length);
}

/**
 * Samples a precomputed backend mouth_envelope array at playback progress [0, 1].
 */
export function sampleEnvelopeAtProgress(
  envelope: readonly number[] | null | undefined,
  progress01: number
): number {
  if (!envelope || envelope.length === 0) return 0;
  if (envelope.length === 1) return clamp01(envelope[0]);
  const p = clamp01(progress01);
  const pos = p * (envelope.length - 1);
  const idx = Math.floor(pos);
  const nextIdx = Math.min(envelope.length - 1, idx + 1);
  const frac = pos - idx;
  return clamp01(envelope[idx] * (1 - frac) + envelope[nextIdx] * frac);
}

/**
 * Asymmetric exponential smoother for natural non-jittering Live2D ParamMouthOpenY.
 */
export class LipSyncSmoother {
  private readonly alphaAttack: number;
  private readonly alphaRelease: number;
  private readonly noiseGate: number;
  private readonly gain: number;
  private readonly zeroSnapThreshold: number;
  private current = 0;

  constructor(options: LipSyncSmootherOptions = {}) {
    this.alphaAttack = options.alphaAttack ?? 0.4;
    this.alphaRelease = options.alphaRelease ?? 0.18;
    this.noiseGate = options.noiseGate ?? 0.035;
    this.gain = options.gain ?? 3.2;
    this.zeroSnapThreshold = options.zeroSnapThreshold ?? 0.008;
  }

  get value(): number {
    return this.current;
  }

  /**
   * Feeds a raw RMS amplitude (from AnalyserNode) and returns smoothed mouth openness in [0, 1].
   */
  updateFromRms(rawRms: number): number {
    const gated = rawRms <= this.noiseGate ? 0 : (rawRms - this.noiseGate) * this.gain;
    return this.updateTarget(clamp01(gated));
  }

  /**
   * Feeds an already-normalized [0, 1] envelope target and returns smoothed value in [0, 1].
   */
  updateTarget(target01: number): number {
    const target = clamp01(target01);
    const alpha = target >= this.current ? this.alphaAttack : this.alphaRelease;
    this.current = this.current + (target - this.current) * alpha;
    if (target === 0 && this.current < this.zeroSnapThreshold) {
      this.current = 0;
    }
    return clamp01(this.current);
  }

  /**
   * Immediately snaps mouth closed to 0.0 (used on hard interrupt / hibernate).
   */
  reset(): void {
    this.current = 0;
  }
}

/**
 * Pure utterance-aware FIFO queue controller (decoupled from WebAudio DOM for deterministic unit testing).
 */
function isNonInterruptingSystemUtterance(utteranceId: string): boolean {
  return utteranceId.startsWith('task-') || utteranceId.startsWith('timer-');
}

export class VoiceQueueController {
  private activeUtteranceId: string | null = null;
  private readonly queue: VoiceChunkInput[] = [];

  get currentUtteranceId(): string | null {
    return this.activeUtteranceId;
  }

  get pendingCount(): number {
    return this.queue.length;
  }

  /**
   * Enqueues a chunk. If `utteranceId` differs from the active utterance, returns `interrupted: true`
   * after clearing all stale queued chunks — EXCEPT for background `task-*` / `timer-*` notifications,
   * which append smoothly behind the currently finishing sentence instead of chopping it mid-word!
   */
  enqueue(chunk: VoiceChunkInput): { interrupted: boolean } {
    let interrupted = false;
    if (
      this.activeUtteranceId !== null &&
      chunk.utteranceId !== this.activeUtteranceId &&
      !isNonInterruptingSystemUtterance(chunk.utteranceId)
    ) {
      this.queue.length = 0;
      interrupted = true;
    }
    this.activeUtteranceId = chunk.utteranceId;
    this.queue.push(chunk);
    return { interrupted };
  }

  shift(): VoiceChunkInput | undefined {
    return this.queue.shift();
  }

  clear(): void {
    this.queue.length = 0;
    this.activeUtteranceId = null;
  }
}

export interface PlaybackTelemetrySnapshot {
  playing: boolean;
  activeUtteranceId: string | null;
  spokenUtteranceIds: string[];
}

export interface StreamingVoicePlayerOptions {
  onPlaybackStateChange?: (playing: boolean, utteranceId: string | null) => void;
  /** Fired whenever playback starts a spoken sentence or returns to idle so /ws/audio stays synced. */
  onPlaybackTelemetry?: (snapshot: PlaybackTelemetrySnapshot) => void;
  /** Fired in strict FIFO order right as each chunk starts playing (or falls back cleanly) so expression/motion/subtitle never jump ahead of speech. */
  onChunkPresent?: (chunk: VoiceChunkInput) => void;
  onDecodeError?: (utteranceId: string, err: unknown) => void;
}

const DUCK_GAIN_VALUE = 0.22;
const NORMAL_GAIN_VALUE = 1.0;
const DUCK_RAMP_SECONDS = 0.06;

export class StreamingVoicePlayer {
  private readonly queueCtrl = new VoiceQueueController();
  private readonly smoother = new LipSyncSmoother();
  private readonly options: StreamingVoicePlayerOptions;

  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private masterGain: GainNode | null = null;
  private timeDomainBuf: Float32Array<ArrayBuffer> | null = null;
  private activeSource: AudioBufferSourceNode | null = null;

  private activeChunk: VoiceChunkInput | null = null;
  private activeStartCtxTime = 0;
  private activeDurationSec = 0;
  private processing = false;
  private generation = 0;
  private playing = false;
  private ducked = false;
  private readonly spokenUtteranceIds: string[] = [];
  private trackedTurnUtteranceId: string | null = null;

  constructor(options: StreamingVoicePlayerOptions = {}) {
    this.options = options;
  }

  isPlaying(): boolean {
    return this.playing;
  }

  /**
   * Returns true while decoding, actively playing, or holding queued voice chunks.
   */
  hasActiveOrPendingSpeech(): boolean {
    return this.processing || this.playing || this.queueCtrl.pendingCount > 0;
  }

  getActiveUtteranceId(): string | null {
    return this.queueCtrl.currentUtteranceId;
  }

  getSpokenUtteranceIds(): string[] {
    return [...this.spokenUtteranceIds];
  }

  isDucked(): boolean {
    return this.ducked;
  }

  getCurrentGainTarget(): number {
    return this.ducked ? DUCK_GAIN_VALUE : NORMAL_GAIN_VALUE;
  }

  /**
   * Smoothly ducks or restores master speaker volume (0.22 <-> 1.0 over 60ms)
   * without affecting AnalyserNode lip-sync amplitude.
   */
  setDucking(active: boolean): void {
    const next = Boolean(active);
    if (this.ducked === next) return;
    this.ducked = next;
    if (this.masterGain && this.audioCtx) {
      const target = next ? DUCK_GAIN_VALUE : NORMAL_GAIN_VALUE;
      const now = this.audioCtx.currentTime;
      try {
        this.masterGain.gain.cancelScheduledValues(now);
        this.masterGain.gain.setValueAtTime(this.masterGain.gain.value, now);
        this.masterGain.gain.linearRampToValueAtTime(target, now + DUCK_RAMP_SECONDS);
      } catch {
        this.masterGain.gain.value = target;
      }
    }
  }

  /**
   * Records that an utterance/sentence chunk has actually started audible playback and emits telemetry.
   */
  recordSpokenUtterance(spokenId: string, activeUtteranceId?: string): void {
    if (!spokenId) return;
    if (!this.spokenUtteranceIds.includes(spokenId)) {
      this.spokenUtteranceIds.push(spokenId);
    }
    this.emitTelemetry(true, activeUtteranceId ?? spokenId);
  }

  /**
   * Returns true if this utterance currently has active playback or pending queued items.
   */
  isActiveForUtterance(utteranceId: string): boolean {
    return (
      this.queueCtrl.currentUtteranceId === utteranceId &&
      (this.processing || this.playing || this.queueCtrl.pendingCount > 0)
    );
  }

  enqueue(chunk: VoiceChunkInput): void {
    const hasAudio = Boolean(chunk.audioB64 && chunk.audioB64.trim().length > 0);
    const hasMeta =
      Boolean(chunk.textChunk && chunk.textChunk.length > 0) ||
      Boolean(chunk.expression) ||
      Boolean(chunk.motion) ||
      Boolean(chunk.isFinal);
    if (!hasAudio && !hasMeta) {
      return;
    }
    const { interrupted } = this.queueCtrl.enqueue(chunk);
    if (interrupted || this.trackedTurnUtteranceId !== chunk.utteranceId) {
      if (this.trackedTurnUtteranceId !== chunk.utteranceId) {
        this.spokenUtteranceIds.length = 0;
        this.trackedTurnUtteranceId = chunk.utteranceId;
      }
    }
    if (interrupted) {
      this.stopCurrentSourceOnly();
      this.smoother.reset();
    }
    if (!this.processing) {
      void this.drainQueue();
    }
  }

  /**
   * Immediately halts current playback, drops all queued chunks, and closes the mouth to 0.0.
   */
  interrupt(): void {
    const spokenSnapshot = [...this.spokenUtteranceIds];
    this.generation += 1;
    this.queueCtrl.clear();
    this.stopCurrentSourceOnly();
    this.smoother.reset();
    this.processing = false;
    this.setDucking(false);
    this.trackedTurnUtteranceId = null;
    this.spokenUtteranceIds.length = 0;
    this.setPlaying(false, null);
    this.options.onPlaybackTelemetry?.({
      playing: false,
      activeUtteranceId: null,
      spokenUtteranceIds: spokenSnapshot
    });
  }

  /**
   * Called once per animation frame inside KurisuModelController (after animMachine.update,
   * before model.update) to read the current smoothed ParamMouthOpenY in [0, 1].
   */
  sampleMouthOpenY(): { value: number; active: boolean } {
    if (!this.playing || !this.activeChunk) {
      if (this.smoother.value > 0) {
        const decayed = this.smoother.updateTarget(0);
        return { value: decayed, active: decayed > 0 };
      }
      return { value: 0, active: false };
    }

    let rms = 0;
    if (this.analyser && this.timeDomainBuf) {
      this.analyser.getFloatTimeDomainData(this.timeDomainBuf);
      rms = computeRmsFromTimeDomain(this.timeDomainBuf);
    }

    const envelope = this.activeChunk.mouthEnvelope;
    if (rms > 0.001) {
      return { value: this.smoother.updateFromRms(rms), active: true };
    }
    if (envelope && envelope.length > 0 && this.audioCtx && this.activeDurationSec > 0) {
      const elapsed = Math.max(0, this.audioCtx.currentTime - this.activeStartCtxTime);
      const envVal = sampleEnvelopeAtProgress(envelope, elapsed / this.activeDurationSec);
      return { value: this.smoother.updateTarget(envVal), active: true };
    }
    return { value: this.smoother.updateFromRms(0), active: true };
  }

  private ensureAudioContext(): AudioContext | null {
    if (typeof window === 'undefined') return null;
    const AudioCtxCtor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtxCtor) return null;

    if (!this.audioCtx) {
      this.audioCtx = new AudioCtxCtor();
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 1024;
      this.analyser.smoothingTimeConstant = 0.2;
      this.masterGain = this.audioCtx.createGain();
      this.masterGain.gain.value = this.ducked ? DUCK_GAIN_VALUE : NORMAL_GAIN_VALUE;
      this.analyser.connect(this.masterGain);
      this.masterGain.connect(this.audioCtx.destination);
      this.timeDomainBuf = new Float32Array(this.analyser.fftSize);
    }
    return this.audioCtx;
  }

  private stopCurrentSourceOnly(): void {
    if (this.activeSource) {
      try {
        this.activeSource.onended = null;
        this.activeSource.stop();
      } catch {
        // Ignore already-stopped source errors
      }
      try {
        this.activeSource.disconnect();
      } catch {
        // Ignore disconnect errors
      }
      this.activeSource = null;
    }
    this.activeChunk = null;
    this.activeDurationSec = 0;
  }

  private emitTelemetry(playing: boolean, activeUtteranceId: string | null): void {
    this.options.onPlaybackTelemetry?.({
      playing,
      activeUtteranceId,
      spokenUtteranceIds: [...this.spokenUtteranceIds]
    });
  }

  private setPlaying(nextPlaying: boolean, utteranceId: string | null): void {
    if (this.playing === nextPlaying && (!nextPlaying || utteranceId === this.queueCtrl.currentUtteranceId)) {
      return;
    }
    this.playing = nextPlaying;
    this.options.onPlaybackStateChange?.(nextPlaying, utteranceId);
  }

  private async drainQueue(): Promise<void> {
    if (this.processing) return;
    this.processing = true;
    const myGen = this.generation;

    try {
      while (myGen === this.generation) {
        const chunk = this.queueCtrl.shift();
        if (!chunk) break;
        await this.playSingleChunk(chunk, myGen);
      }
    } finally {
      if (myGen === this.generation) {
        this.processing = false;
        this.activeChunk = null;
        this.activeDurationSec = 0;
        this.setDucking(false);
        this.setPlaying(false, null);
        this.emitTelemetry(false, null);
        // Check if a new chunk arrived right as we finished
        if (this.queueCtrl.pendingCount > 0) {
          void this.drainQueue();
        }
      }
    }
  }

  private async playSingleChunk(chunk: VoiceChunkInput, myGen: number): Promise<void> {
    let presented = false;
    const presentOnce = () => {
      if (presented || myGen !== this.generation) return;
      presented = true;
      this.options.onChunkPresent?.(chunk);
    };

    const rawB64 = chunk.audioB64?.trim() ?? '';
    if (!rawB64) {
      // Silent FIFO step (e.g. terminal is_final frame or mid-turn bubble fallback after voiced sentence 1)
      presentOnce();
      return;
    }

    const ctx = this.ensureAudioContext();
    if (!ctx || !this.analyser) {
      // Headless / no WebAudio fallback: still present expression & subtitle in order
      presentOnce();
      return;
    }

    if (ctx.state === 'suspended') {
      try {
        await ctx.resume();
      } catch {
        // Continue; Electron allows autoplay without user gesture
      }
    }

    let decoded: AudioBuffer;
    try {
      const bytes = decodeBase64ToBytes(rawB64);
      if (bytes.byteLength < 12) {
        throw new Error('Audio payload too short');
      }
      const copy = new ArrayBuffer(bytes.byteLength);
      new Uint8Array(copy).set(bytes);
      decoded = await ctx.decodeAudioData(copy);
    } catch (err) {
      // Graceful fallback: never crash queue or drop bubble subtitle / expression
      presentOnce();
      this.options.onDecodeError?.(chunk.utteranceId, err);
      return;
    }

    if (myGen !== this.generation) return;

    await new Promise<void>((resolve) => {
      if (myGen !== this.generation || !this.analyser) {
        resolve();
        return;
      }

      const source = ctx.createBufferSource();
      source.buffer = decoded;
      source.connect(this.analyser);

      this.activeSource = source;
      this.activeChunk = chunk;
      this.activeStartCtxTime = ctx.currentTime;
      this.activeDurationSec = decoded.duration;
      this.setPlaying(true, chunk.utteranceId);
      presentOnce();

      let settled = false;
      // Watchdog fallback in case AudioBufferSourceNode.onended is dropped during audio device switch / backgrounding
      const watchdogMs = Math.max(1000, Math.ceil(decoded.duration * 1000) + 500);
      const watchdog = globalThis.setTimeout(() => {
        finish();
      }, watchdogMs);

      const finish = () => {
        if (settled) return;
        settled = true;
        globalThis.clearTimeout(watchdog);
        if (this.activeSource === source) {
          this.activeSource = null;
          this.activeChunk = null;
          this.activeDurationSec = 0;
        }
        try {
          source.disconnect();
        } catch {
          // ignore
        }
        resolve();
      };

      source.onended = finish;
      try {
        source.start(0);
        this.recordSpokenUtterance(chunk.chunkId || chunk.utteranceId, chunk.utteranceId);
      } catch (err) {
        this.options.onDecodeError?.(chunk.utteranceId, err);
        finish();
      }
    });
  }

  dispose(): void {
    this.interrupt();
    if (this.audioCtx) {
      void this.audioCtx.close().catch(() => undefined);
      this.audioCtx = null;
      this.analyser = null;
      this.masterGain = null;
      this.timeDomainBuf = null;
    }
  }
}

/**
 * Generates a short, pleasant syllable-modulated 16-bit PCM WAV (Base64 + 30Hz envelope)
 * entirely in memory for offline Mock lip-sync testing without external TTS services.
 */
export function generateMockSpeechWav(durationSec = 1.6, baseFreqHz = 320): {
  audioB64: string;
  audioMime: 'audio/wav';
  mouthEnvelope: number[];
} {
  const sampleRate = 22050;
  const numSamples = Math.max(1, Math.floor(sampleRate * durationSec));
  const dataSize = numSamples * 2;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);

  const writeStr = (offset: number, s: string) => {
    for (let i = 0; i < s.length; i += 1) {
      view.setUint8(offset + i, s.charCodeAt(i));
    }
  };

  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataSize, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, dataSize, true);

  // Create 4 distinct syllable pulses with short pauses so lip-sync clearly opens & closes
  const syllables = [
    { start: 0.04, end: 0.34, pitch: 1.0 },
    { start: 0.42, end: 0.74, pitch: 1.18 },
    { start: 0.84, end: 1.14, pitch: 0.94 },
    { start: 1.22, end: Math.max(1.3, durationSec - 0.06), pitch: 1.08 }
  ];

  let phase = 0;
  for (let i = 0; i < numSamples; i += 1) {
    const t = i / sampleRate;
    let env = 0;
    let freq = baseFreqHz;
    for (const syl of syllables) {
      if (t >= syl.start && t <= syl.end) {
        const u = (t - syl.start) / Math.max(0.01, syl.end - syl.start);
        env = Math.sin(u * Math.PI);
        freq = baseFreqHz * syl.pitch * (1 + 0.05 * Math.sin(u * Math.PI * 2));
        break;
      }
    }
    phase += (2 * Math.PI * freq) / sampleRate;
    // Soft vowel-like harmonic blend
    const wave =
      0.65 * Math.sin(phase) + 0.25 * Math.sin(phase * 2) + 0.1 * Math.sin(phase * 3);
    const sample = Math.max(-1, Math.min(1, wave * env * 0.42));
    view.setInt16(44 + i * 2, Math.round(sample * 32767), true);
  }

  // Compute 30Hz normalized envelope array matching backend convention
  const envSteps = Math.max(1, Math.round(durationSec * 30));
  const mouthEnvelope: number[] = [];
  for (let s = 0; s < envSteps; s += 1) {
    const t = s / 30;
    let env = 0;
    for (const syl of syllables) {
      if (t >= syl.start && t <= syl.end) {
        const u = (t - syl.start) / Math.max(0.01, syl.end - syl.start);
        env = Math.sin(u * Math.PI) * 0.85;
        break;
      }
    }
    mouthEnvelope.push(Number(env.toFixed(3)));
  }

  const bytes = new Uint8Array(buffer);
  let audioB64: string;
  if (typeof btoa === 'function') {
    let bin = '';
    const chunkSize = 0x8000;
    for (let i = 0; i < bytes.length; i += chunkSize) {
      bin += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
    }
    audioB64 = btoa(bin);
  } else {
    audioB64 = Buffer.from(bytes).toString('base64');
  }

  return { audioB64, audioMime: 'audio/wav', mouthEnvelope };
}
