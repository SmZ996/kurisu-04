/**
 * Dedicated real-time audio & interruption WebSocket client (`ws://127.0.0.1:18765/ws/audio`).
 *
 * Strictly aligned with Phase 5 locked contract:
 * - Client -> Server:
 *     Binary ArrayBuffer: 16000Hz 16-bit signed little-endian mono PCM (3200 bytes = 100ms)
 *     JSON text frames:
 *       {"type": "audio.session_start", "mode": "auto" | "ptt", "sample_rate": 16000}
 *       {"type": "audio.ptt_end"}
 *       {"type": "audio.session_stop"}
 *       {"type": "audio.playback_state", "playing": boolean, "active_utterance_id": string | null, "spoken_utterance_ids": string[]}
 * - Server -> Client:
 *     {"type": "stt.status", "state": ..., "provider": ..., "mode": ..., "detail": string}
 *     {"type": "stt.transcript", "text": string, "is_final": boolean}
 *     {"type": "stt.interrupt", "turn_epoch": number, "action": "duck" | "restore" | "abort", "reason": "ptt" | "speech_word" | "user_chat"}
 */

import type { SttMode, SttProviderName } from '../../shared/ipc';

export const AUDIO_WS_URL = 'ws://127.0.0.1:18765/ws/audio';

export type AudioWsConnectionStatus = 'connecting' | 'connected' | 'disconnected';

export type SttRuntimeState = 'disabled' | 'idle' | 'listening' | 'recognizing' | 'error';

export interface SttStatusMessage {
  type: 'stt.status';
  state: SttRuntimeState;
  provider: SttProviderName;
  mode: SttMode;
  detail: string;
}

export interface SttTranscriptMessage {
  type: 'stt.transcript';
  text: string;
  is_final: boolean;
}

export interface SttInterruptMessage {
  type: 'stt.interrupt';
  turn_epoch: number;
  action: 'duck' | 'restore' | 'abort';
  reason: 'ptt' | 'speech_word' | 'user_chat';
}

export type AudioServerMessage = SttStatusMessage | SttTranscriptMessage | SttInterruptMessage;

export interface AudioPlaybackStatePayload {
  playing: boolean;
  active_utterance_id: string | null;
  spoken_utterance_ids: string[];
}

export interface AudioWsClientOptions {
  url?: string;
  authToken?: string;
  onStatus?: (msg: SttStatusMessage) => void;
  onTranscript?: (msg: SttTranscriptMessage) => void;
  onInterrupt?: (msg: SttInterruptMessage) => void;
  onConnectionChange?: (status: AudioWsConnectionStatus) => void;
}

/**
 * Pure parser for `/ws/audio` server JSON frames (exported for unit testing).
 */
export function parseAudioServerMessage(raw: string): AudioServerMessage | null {
  try {
    const obj = JSON.parse(raw) as Record<string, unknown>;
    if (!obj || typeof obj !== 'object' || typeof obj.type !== 'string') return null;

    if (obj.type === 'stt.status' && typeof obj.state === 'string') {
      return {
        type: 'stt.status',
        state: obj.state as SttRuntimeState,
        provider: (typeof obj.provider === 'string' ? obj.provider : 'disabled') as SttProviderName,
        mode: (obj.mode === 'ptt' ? 'ptt' : 'auto') as SttMode,
        detail: typeof obj.detail === 'string' ? obj.detail : ''
      };
    }

    if (obj.type === 'stt.transcript' && typeof obj.text === 'string') {
      return {
        type: 'stt.transcript',
        text: obj.text,
        is_final: Boolean(obj.is_final)
      };
    }

    if (
      obj.type === 'stt.interrupt' &&
      typeof obj.turn_epoch === 'number' &&
      (obj.action === 'duck' || obj.action === 'restore' || obj.action === 'abort')
    ) {
      return {
        type: 'stt.interrupt',
        turn_epoch: obj.turn_epoch,
        action: obj.action,
        reason:
          obj.reason === 'ptt' || obj.reason === 'speech_word' || obj.reason === 'user_chat'
            ? obj.reason
            : 'speech_word'
      };
    }
    return null;
  } catch {
    return null;
  }
}

export class AudioWsClient {
  private readonly url: string;
  private authToken: string;
  private readonly options: AudioWsClientOptions;

  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private reconnectAttempt = 0;
  private disposed = false;
  private status: AudioWsConnectionStatus = 'disconnected';
  private activeSessionMode: SttMode | null = null;

  constructor(options: AudioWsClientOptions = {}) {
    this.url = options.url ?? AUDIO_WS_URL;
    this.authToken = (options.authToken ?? '').trim();
    this.options = options;
  }

  setAuthToken(token?: string): void {
    this.authToken = (token ?? '').trim();
  }

  private buildAuthenticatedUrl(): string {
    if (!this.authToken) return this.url;
    const sep = this.url.includes('?') ? '&' : '?';
    return `${this.url}${sep}token=${encodeURIComponent(this.authToken)}`;
  }

  getStatus(): AudioWsConnectionStatus {
    return this.status;
  }

  connect(): void {
    if (this.disposed) return;
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.setStatus('connecting');
    try {
      const ws = new WebSocket(this.buildAuthenticatedUrl());
      ws.binaryType = 'arraybuffer';
      this.ws = ws;

      ws.addEventListener('open', () => {
        this.reconnectAttempt = 0;
        this.setStatus('connected');
        // Re-announce active session after reconnect so backend restarts resume seamlessly
        if (this.activeSessionMode) {
          this.sendJson({
            type: 'audio.session_start',
            mode: this.activeSessionMode,
            sample_rate: 16000
          });
        }
      });

      ws.addEventListener('message', (ev) => {
        if (typeof ev.data !== 'string') return;
        const msg = parseAudioServerMessage(ev.data);
        if (!msg) return;
        if (msg.type === 'stt.status') {
          this.options.onStatus?.(msg);
        } else if (msg.type === 'stt.transcript') {
          this.options.onTranscript?.(msg);
        } else if (msg.type === 'stt.interrupt') {
          this.options.onInterrupt?.(msg);
        }
      });

      ws.addEventListener('close', () => {
        this.ws = null;
        this.setStatus('disconnected');
        this.scheduleReconnect();
      });

      ws.addEventListener('error', () => {
        // close event handles reconnect cleanly
      });
    } catch {
      this.setStatus('disconnected');
      this.scheduleReconnect();
    }
  }

  sendSessionStart(mode: SttMode): boolean {
    this.activeSessionMode = mode;
    return this.sendJson({
      type: 'audio.session_start',
      mode,
      sample_rate: 16000
    });
  }

  sendPttEnd(): boolean {
    return this.sendJson({ type: 'audio.ptt_end' });
  }

  sendSessionStop(): boolean {
    this.activeSessionMode = null;
    return this.sendJson({ type: 'audio.session_stop' });
  }

  sendPlaybackState(payload: AudioPlaybackStatePayload): boolean {
    return this.sendJson({
      type: 'audio.playback_state',
      playing: payload.playing,
      active_utterance_id: payload.active_utterance_id,
      spoken_utterance_ids: payload.spoken_utterance_ids
    });
  }

  sendPcmChunk(buffer: ArrayBuffer): boolean {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(buffer);
      return true;
    }
    return false;
  }

  private sendJson(obj: Record<string, unknown>): boolean {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj));
      return true;
    }
    return false;
  }

  private setStatus(next: AudioWsConnectionStatus): void {
    if (this.status === next) return;
    this.status = next;
    this.options.onConnectionChange?.(next);
  }

  private scheduleReconnect(): void {
    if (this.disposed || this.reconnectTimer !== null) return;
    const delayMs = Math.min(8000, 800 * Math.pow(1.6, Math.min(this.reconnectAttempt, 6)));
    this.reconnectAttempt += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delayMs);
  }

  dispose(): void {
    this.disposed = true;
    this.activeSessionMode = null;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }
}
