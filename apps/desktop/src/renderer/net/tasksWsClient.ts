export type BackgroundTaskStatus =
  | 'running'
  | 'awaiting_confirm'
  | 'completed'
  | 'cancelled'
  | 'failed';

export type TaskArtifactKind =
  | 'web_research'
  | 'doc_summary'
  | 'clipboard_note'
  | 'file_organize'
  | 'system_report'
  | 'mcp_result';

export interface BackgroundTaskItem {
  task_id: string;
  title: string;
  tool_name: string;
  status: BackgroundTaskStatus;
  progress_text: string;
  created_at: number;
  finished_at: number | null;
  artifact_id: string | null;
}

export interface TaskArtifactPreview {
  artifact_id: string;
  title: string;
  kind: TaskArtifactKind;
  created_at: number;
}

export interface TasksSnapshotMessage {
  type: 'tasks.snapshot';
  active_count: number;
  tasks: BackgroundTaskItem[];
  latest_artifact: TaskArtifactPreview | null;
}

const VALID_TASK_STATUSES = new Set<string>([
  'running',
  'awaiting_confirm',
  'completed',
  'cancelled',
  'failed'
]);

const VALID_ARTIFACT_KINDS = new Set<string>([
  'web_research',
  'doc_summary',
  'clipboard_note',
  'file_organize',
  'system_report',
  'mcp_result'
]);

function parseTaskItem(raw: unknown): BackgroundTaskItem | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  if (
    typeof obj.task_id !== 'string' ||
    typeof obj.title !== 'string' ||
    typeof obj.tool_name !== 'string' ||
    typeof obj.status !== 'string' ||
    !VALID_TASK_STATUSES.has(obj.status)
  ) {
    return null;
  }
  return {
    task_id: obj.task_id,
    title: obj.title,
    tool_name: obj.tool_name,
    status: obj.status as BackgroundTaskStatus,
    progress_text: typeof obj.progress_text === 'string' ? obj.progress_text : '',
    created_at: typeof obj.created_at === 'number' && Number.isFinite(obj.created_at) ? obj.created_at : 0,
    finished_at:
      typeof obj.finished_at === 'number' && Number.isFinite(obj.finished_at)
        ? obj.finished_at
        : null,
    artifact_id: typeof obj.artifact_id === 'string' ? obj.artifact_id : null
  };
}

function parseArtifactPreview(raw: unknown): TaskArtifactPreview | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  if (
    typeof obj.artifact_id !== 'string' ||
    !obj.artifact_id.trim() ||
    typeof obj.title !== 'string' ||
    typeof obj.kind !== 'string' ||
    !VALID_ARTIFACT_KINDS.has(obj.kind)
  ) {
    return null;
  }
  return {
    artifact_id: obj.artifact_id,
    title: obj.title,
    kind: obj.kind as TaskArtifactKind,
    created_at: typeof obj.created_at === 'number' && Number.isFinite(obj.created_at) ? obj.created_at : 0
  };
}

export function parseTasksSnapshotMessage(raw: string): TasksSnapshotMessage | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== 'object') return null;
  const obj = parsed as Record<string, unknown>;
  if (obj.type !== 'tasks.snapshot') return null;
  if (typeof obj.active_count !== 'number' || !Number.isFinite(obj.active_count)) return null;
  if (!Array.isArray(obj.tasks)) return null;

  const tasks: BackgroundTaskItem[] = [];
  for (const item of obj.tasks) {
    const parsedItem = parseTaskItem(item);
    if (parsedItem) {
      tasks.push(parsedItem);
    }
  }

  const latestArtifact =
    obj.latest_artifact === null || obj.latest_artifact === undefined
      ? null
      : parseArtifactPreview(obj.latest_artifact);

  return {
    type: 'tasks.snapshot',
    active_count: Math.max(0, Math.floor(obj.active_count)),
    tasks,
    latest_artifact: latestArtifact
  };
}

export interface TasksWsClientCallbacks {
  onSnapshot: (snapshot: TasksSnapshotMessage) => void;
  onConnectionChange?: (connected: boolean) => void;
}

export class TasksWsClient {
  private readonly url: string;
  private authToken: string;
  private readonly callbacks: TasksWsClientCallbacks;
  private ws: WebSocket | null = null;
  private connected = false;
  private shouldReconnect = true;
  private reconnectDelayMs = 1500;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    callbacks: TasksWsClientCallbacks,
    url = 'ws://127.0.0.1:18765/ws/tasks',
    authToken = ''
  ) {
    this.callbacks = callbacks;
    this.url = url;
    this.authToken = authToken.trim();
  }

  setAuthToken(token?: string): void {
    this.authToken = (token ?? '').trim();
  }

  private buildAuthenticatedUrl(): string {
    if (!this.authToken) return this.url;
    const sep = this.url.includes('?') ? '&' : '?';
    return `${this.url}${sep}token=${encodeURIComponent(this.authToken)}`;
  }

  connect(): void {
    this.shouldReconnect = true;
    this.clearReconnect();
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    try {
      const ws = new WebSocket(this.buildAuthenticatedUrl());
      this.ws = ws;

      ws.addEventListener('open', () => {
        this.connected = true;
        this.reconnectDelayMs = 1500;
        this.callbacks.onConnectionChange?.(true);
      });

      ws.addEventListener('message', (event) => {
        if (typeof event.data !== 'string') return;
        const snapshot = parseTasksSnapshotMessage(event.data);
        if (snapshot) {
          this.callbacks.onSnapshot(snapshot);
        }
      });

      ws.addEventListener('close', () => {
        const wasConnected = this.connected;
        this.connected = false;
        this.ws = null;
        if (wasConnected) {
          this.callbacks.onConnectionChange?.(false);
        }
        if (this.shouldReconnect) {
          this.scheduleReconnect();
        }
      });

      ws.addEventListener('error', () => {
        // 'close' event will handle retry
      });
    } catch {
      this.scheduleReconnect();
    }
  }

  disconnect(): void {
    this.shouldReconnect = false;
    this.clearReconnect();
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // ignore close errors
      }
      this.ws = null;
    }
    if (this.connected) {
      this.connected = false;
      this.callbacks.onConnectionChange?.(false);
    }
  }

  isConnected(): boolean {
    return this.connected;
  }

  injectSnapshot(snapshot: TasksSnapshotMessage): void {
    this.callbacks.onSnapshot(snapshot);
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null) return;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.reconnectDelayMs = Math.min(10000, Math.round(this.reconnectDelayMs * 1.6));
      this.connect();
    }, this.reconnectDelayMs);
  }

  private clearReconnect(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }
}
