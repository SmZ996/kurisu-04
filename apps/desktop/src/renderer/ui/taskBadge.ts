import type { TaskArtifactKind, TasksSnapshotMessage } from '../net/tasksWsClient';

const ARTIFACT_KIND_LABELS: Record<TaskArtifactKind, string> = {
  web_research: '简报',
  doc_summary: '摘要',
  clipboard_note: '笔记',
  file_organize: '整理记录',
  system_report: '报告'
};

export interface TaskBadgeOptions {
  onArtifactClick?: (artifactId: string) => void;
  artifactDisplayMs?: number;
}

export class TaskBadge {
  private readonly root: HTMLDivElement;
  private readonly iconEl: HTMLSpanElement;
  private readonly textEl: HTMLSpanElement;
  private readonly onArtifactClick?: (artifactId: string) => void;
  private readonly artifactDisplayMs: number;

  private initialized = false;
  private lastArtifactId: string | null = null;
  private activeArtifactId: string | null = null;
  private artifactHideTimer: ReturnType<typeof setTimeout> | null = null;
  private mode: 'hidden' | 'running' | 'artifact' = 'hidden';

  constructor(parent: HTMLElement, options: TaskBadgeOptions = {}) {
    this.onArtifactClick = options.onArtifactClick;
    this.artifactDisplayMs = options.artifactDisplayMs ?? 6000;

    this.root = document.createElement('div');
    this.root.className = 'kurisu-task-badge hidden';
    this.root.setAttribute('role', 'status');

    this.iconEl = document.createElement('span');
    this.iconEl.className = 'task-badge-icon';
    this.iconEl.textContent = '⚙️';

    this.textEl = document.createElement('span');
    this.textEl.className = 'task-badge-text';

    this.root.append(this.iconEl, this.textEl);

    this.root.addEventListener('click', (e) => {
      e.stopPropagation();
      if (this.mode === 'artifact' && this.activeArtifactId && this.onArtifactClick) {
        this.onArtifactClick(this.activeArtifactId);
      }
    });

    parent.appendChild(this.root);
  }

  updateSnapshot(snapshot: TasksSnapshotMessage, nowSec = Date.now() / 1000): void {
    const firstSnapshot = !this.initialized;
    this.initialized = true;

    if (snapshot.active_count > 0) {
      this.clearArtifactTimer();
      this.activeArtifactId = null;
      const activeTask =
        snapshot.tasks.find((t) => t.status === 'running' || t.status === 'awaiting_confirm') ??
        snapshot.tasks[0];
      const baseText = activeTask
        ? (activeTask.progress_text || activeTask.title || '正在执行后台任务…').trim()
        : '正在执行后台任务…';
      const suffix = snapshot.active_count > 1 ? `（共 ${snapshot.active_count} 项）` : '';

      this.mode = 'running';
      this.iconEl.textContent = '⚙️';
      this.textEl.textContent = `${baseText}${suffix}`;
      this.root.classList.remove('hidden', 'artifact', 'clickable');
      this.root.classList.add('running');
      if (snapshot.latest_artifact) {
        this.lastArtifactId = snapshot.latest_artifact.artifact_id;
      }
      return;
    }

    const artifact = snapshot.latest_artifact;
    if (artifact && artifact.artifact_id !== this.lastArtifactId) {
      this.lastArtifactId = artifact.artifact_id;
      // Avoid popping a stale historical artifact right on initial WS connect
      const ageSec = artifact.created_at > 0 ? Math.abs(nowSec - artifact.created_at) : 0;
      if (!firstSnapshot || ageSec <= 15) {
        const kindLabel = ARTIFACT_KIND_LABELS[artifact.kind] ?? '产物';
        const title = artifact.title.trim() || '未命名产物';
        this.mode = 'artifact';
        this.activeArtifactId = artifact.artifact_id;
        this.iconEl.textContent = '📄';
        this.textEl.textContent = `已生成${kindLabel}：${title}`;
        this.root.classList.remove('hidden', 'running');
        this.root.classList.add('artifact');
        if (this.onArtifactClick) {
          this.root.classList.add('clickable');
        }
        this.clearArtifactTimer();
        this.artifactHideTimer = setTimeout(() => {
          this.artifactHideTimer = null;
          this.hide();
        }, this.artifactDisplayMs);
        return;
      }
    }

    if (this.mode === 'running') {
      this.hide();
    }
  }

  hide(): void {
    this.clearArtifactTimer();
    this.mode = 'hidden';
    this.activeArtifactId = null;
    this.root.classList.remove('running', 'artifact', 'clickable');
    this.root.classList.add('hidden');
  }

  isClickableArtifactVisible(): boolean {
    return this.mode === 'artifact' && Boolean(this.activeArtifactId) && Boolean(this.onArtifactClick);
  }

  containsPoint(x: number, y: number): boolean {
    if (!this.isClickableArtifactVisible()) return false;
    const rect = this.root.getBoundingClientRect();
    return x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom;
  }

  private clearArtifactTimer(): void {
    if (this.artifactHideTimer !== null) {
      clearTimeout(this.artifactHideTimer);
      this.artifactHideTimer = null;
    }
  }
}
