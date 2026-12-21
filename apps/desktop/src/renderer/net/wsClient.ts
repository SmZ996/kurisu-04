import {
  WS_ENDPOINT_URL,
  type ClientToServerMessage,
  type ServerToClientMessage
} from '../../shared/protocol';

export type WsConnectionStatus = 'connecting' | 'connected' | 'disconnected';

export interface KurisuWsClientOptions {
  url?: string;
  authToken?: string;
  onMessage: (msg: ServerToClientMessage) => void;
  onStatusChange?: (status: WsConnectionStatus) => void;
  onOutbound?: (msg: ClientToServerMessage, delivered: boolean) => void;
}

const VALID_INBOUND_TYPES = new Set([
  'assistant.state',
  'assistant.perform',
  'assistant.confirm_prompt',
  'window.control'
]);

export class KurisuWsClient {
  private readonly url: string;
  private authToken: string;
  private readonly onMessage: (msg: ServerToClientMessage) => void;
  private readonly onStatusChange?: (status: WsConnectionStatus) => void;
  private readonly onOutbound?: (msg: ClientToServerMessage, delivered: boolean) => void;

  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private reconnectAttempt = 0;
  private disposed = false;
  private status: WsConnectionStatus = 'disconnected';

  constructor(options: KurisuWsClientOptions) {
    this.url = options.url ?? WS_ENDPOINT_URL;
    this.authToken = (options.authToken ?? '').trim();
    this.onMessage = options.onMessage;
    this.onStatusChange = options.onStatusChange;
    this.onOutbound = options.onOutbound;
  }

  setAuthToken(token?: string): void {
    this.authToken = (token ?? '').trim();
  }

  private buildAuthenticatedUrl(): string {
    if (!this.authToken) return this.url;
    const sep = this.url.includes('?') ? '&' : '?';
    return `${this.url}${sep}token=${encodeURIComponent(this.authToken)}`;
  }

  getStatus(): WsConnectionStatus {
    return this.status;
  }

  connect(): void {
    if (this.disposed) return;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.setStatus('connecting');
    try {
      const ws = new WebSocket(this.buildAuthenticatedUrl());
      this.ws = ws;

      ws.addEventListener('open', () => {
        this.reconnectAttempt = 0;
        this.setStatus('connected');
      });

      ws.addEventListener('message', (event) => {
        if (typeof event.data !== 'string') return;
        try {
          const parsed = JSON.parse(event.data) as Partial<ServerToClientMessage>;
          if (parsed && typeof parsed.type === 'string' && VALID_INBOUND_TYPES.has(parsed.type) && parsed.payload) {
            this.onMessage(parsed as ServerToClientMessage);
          }
        } catch {
          // Ignore malformed non-JSON frames without crashing renderer
        }
      });

      ws.addEventListener('close', () => {
        this.ws = null;
        this.setStatus('disconnected');
        this.scheduleReconnect();
      });

      ws.addEventListener('error', () => {
        // Close handler triggers reconnect cleanly
      });
    } catch {
      this.setStatus('disconnected');
      this.scheduleReconnect();
    }
  }

  send(msg: ClientToServerMessage): boolean {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(msg));
      this.onOutbound?.(msg, true);
      return true;
    }
    this.onOutbound?.(msg, false);
    return false;
  }

  /**
   * Injects a local Mock server message directly into the same handler path as live WS frames.
   */
  injectMockMessage(msg: ServerToClientMessage): void {
    this.onMessage(msg);
  }

  private setStatus(next: WsConnectionStatus): void {
    if (this.status === next) return;
    this.status = next;
    this.onStatusChange?.(next);
  }

  private scheduleReconnect(): void {
    if (this.disposed || this.reconnectTimer !== null) return;
    const delayMs = Math.min(10_000, 1000 * Math.pow(1.6, Math.min(this.reconnectAttempt, 6)));
    this.reconnectAttempt += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delayMs);
  }

  dispose(): void {
    this.disposed = true;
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
