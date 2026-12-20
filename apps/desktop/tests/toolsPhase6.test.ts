import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ConfirmBar,
  DEFAULT_REMEMBER_LABEL,
  TOOL_CONFIRM_REMEMBER_LABEL,
  isToolConfirmPromptId
} from '../src/renderer/ui/confirmBar';
import {
  parseTasksSnapshotMessage,
  type TasksSnapshotMessage
} from '../src/renderer/net/tasksWsClient';
import { TaskBadge } from '../src/renderer/ui/taskBadge';
import {
  addAllowedDir,
  normalizeAllowedDirs,
  normalizeDirectoryEntry,
  normalizeSearchProvider,
  removeAllowedDir
} from '../src/renderer/settings/toolsTab';

class FakeClassList {
  private readonly set = new Set<string>();

  constructor(initial = '') {
    for (const part of initial.split(/\s+/).filter(Boolean)) {
      this.set.add(part);
    }
  }

  add(...tokens: string[]): void {
    for (const t of tokens) this.set.add(t);
  }

  remove(...tokens: string[]): void {
    for (const t of tokens) this.set.delete(t);
  }

  contains(token: string): boolean {
    return this.set.has(token);
  }
}

class FakeElement {
  tagName: string;
  classList = new FakeClassList();
  style: Record<string, string> = {};
  textContent = '';
  type = '';
  checked = false;
  children: FakeElement[] = [];
  attrs: Record<string, string> = {};
  private listeners = new Map<string, Array<(ev: unknown) => void>>();

  constructor(tag: string) {
    this.tagName = tag.toUpperCase();
  }

  set className(val: string) {
    this.classList = new FakeClassList(val);
  }

  setAttribute(name: string, value: string): void {
    this.attrs[name] = value;
  }

  appendChild(child: FakeElement): FakeElement {
    this.children.push(child);
    return child;
  }

  append(...nodes: FakeElement[]): void {
    for (const n of nodes) this.children.push(n);
  }

  addEventListener(event: string, fn: (ev: unknown) => void): void {
    const list = this.listeners.get(event) ?? [];
    list.push(fn);
    this.listeners.set(event, list);
  }

  dispatchEvent(event: string, payload: unknown = { stopPropagation: () => undefined }): void {
    const list = this.listeners.get(event) ?? [];
    for (const fn of list) fn(payload);
  }

  remove(): void {
    // no-op in mock
  }

  getBoundingClientRect(): { left: number; right: number; top: number; bottom: number } {
    return { left: 10, right: 200, top: 10, bottom: 50 };
  }

  findByClass(cls: string): FakeElement | null {
    if (this.classList.contains(cls)) return this;
    for (const c of this.children) {
      const found = c.findByClass(cls);
      if (found) return found;
    }
    return null;
  }
}

describe('Phase 6: tasks.snapshot parser', () => {
  it('parses a complete locked tasks.snapshot frame accurately', () => {
    const raw = JSON.stringify({
      type: 'tasks.snapshot',
      active_count: 1,
      tasks: [
        {
          task_id: 'tsk_a1b2c3',
          title: '联网检索：量子退相干最新进展',
          tool_name: 'web_research',
          status: 'running',
          progress_text: '正在抓取并提炼 3 篇网页正文…',
          created_at: 1797775000.0,
          finished_at: null,
          artifact_id: null
        }
      ],
      latest_artifact: {
        artifact_id: 'art_x9y8z7',
        title: '量子退相干最新进展简报',
        kind: 'web_research',
        created_at: 1797775012.0
      }
    });

    const parsed = parseTasksSnapshotMessage(raw);
    expect(parsed).not.toBeNull();
    expect(parsed?.active_count).toBe(1);
    expect(parsed?.tasks).toHaveLength(1);
    expect(parsed?.tasks[0].task_id).toBe('tsk_a1b2c3');
    expect(parsed?.tasks[0].status).toBe('running');
    expect(parsed?.latest_artifact?.artifact_id).toBe('art_x9y8z7');
    expect(parsed?.latest_artifact?.kind).toBe('web_research');
  });

  it('rejects malformed frames and filters out invalid task entries', () => {
    expect(parseTasksSnapshotMessage('not-json')).toBeNull();
    expect(parseTasksSnapshotMessage(JSON.stringify({ type: 'other', active_count: 0, tasks: [] }))).toBeNull();

    const partial = parseTasksSnapshotMessage(
      JSON.stringify({
        type: 'tasks.snapshot',
        active_count: 1,
        tasks: [
          { task_id: 'bad', status: 'unknown_status' },
          {
            task_id: 'tsk_ok',
            title: '整理目录',
            tool_name: 'file_organize',
            status: 'awaiting_confirm',
            progress_text: '等待审批',
            created_at: 100,
            finished_at: null,
            artifact_id: null
          }
        ],
        latest_artifact: null
      })
    );
    expect(partial?.tasks).toHaveLength(1);
    expect(partial?.tasks[0].task_id).toBe('tsk_ok');
    expect(partial?.latest_artifact).toBeNull();
  });
});

describe('Phase 6: ConfirmBar tool approval mode & TaskBadge', () => {
  const origDocument = globalThis.document;
  const origWindow = globalThis.window;

  beforeEach(() => {
    vi.useFakeTimers();
    (globalThis as unknown as { document: unknown }).document = {
      createElement: (tag: string) => new FakeElement(tag)
    };
    (globalThis as unknown as { window: unknown }).window = {
      setInterval: globalThis.setInterval.bind(globalThis)
    };
  });

  afterEach(() => {
    vi.useRealTimers();
    (globalThis as unknown as { document: unknown }).document = origDocument;
    (globalThis as unknown as { window: unknown }).window = origWindow;
  });

  it('switches ConfirmBar to tool-confirm theme, multi-line text, and directory remember label for tool_confirm_*', () => {
    expect(isToolConfirmPromptId('tool_confirm_write_01')).toBe(true);
    expect(isToolConfirmPromptId('game_confirm_01')).toBe(false);

    const container = new FakeElement('div');
    const replies: Array<{ id: string; choice: string; remember: boolean }> = [];
    const shortcutEvents: Array<{ active: boolean; id?: string }> = [];

    const bar = new ConfirmBar({
      container: container as unknown as HTMLElement,
      onReply: (id, choice, remember) => replies.push({ id, choice, remember }),
      onShortcutsActiveChange: (active, id) => shortcutEvents.push({ active, id })
    });

    const multiLineText = '目标路径：D:\\Notes\\quantum.md\n拟执行：写入新实验笔记（2.4 KB）';
    bar.show({
      prompt_id: 'tool_confirm_99',
      app_name: '本地笔记写入',
      text: multiLineText,
      yes_label: '[F8] 允许写入',
      no_label: '[F9] 拒绝',
      timeout_sec: 15,
      default_choice: 'no'
    });

    const root = container.children[0];
    const textEl = root.findByClass('kurisu-confirm-text');
    const rememberWrap = root.findByClass('kurisu-confirm-remember');
    const rememberSpan = rememberWrap?.children[1];

    expect(bar.isToolConfirmMode()).toBe(true);
    expect(root.classList.contains('tool-confirm')).toBe(true);
    expect(textEl?.textContent).toBe(multiLineText);
    expect(rememberSpan?.textContent).toBe(TOOL_CONFIRM_REMEMBER_LABEL);
    expect(shortcutEvents).toEqual([{ active: true, id: 'tool_confirm_99' }]);

    bar.resolveFromShortcut('yes');
    expect(bar.isVisible()).toBe(false);
    expect(bar.isToolConfirmMode()).toBe(false);
    expect(root.classList.contains('tool-confirm')).toBe(false);
    expect(replies).toEqual([{ id: 'tool_confirm_99', choice: 'yes', remember: false }]);

    // Normal game confirm restores default checkbox copy and removes tool-confirm class
    bar.show({
      prompt_id: 'game_prompt_1',
      app_name: 'EldenRing.exe',
      text: '检测到全屏游戏，要进入陪玩模式吗？',
      yes_label: '[F8] 是',
      no_label: '[F9] 否',
      timeout_sec: 15,
      default_choice: 'no'
    });
    expect(bar.isToolConfirmMode()).toBe(false);
    expect(root.classList.contains('tool-confirm')).toBe(false);
    expect(rememberSpan?.textContent).toBe(DEFAULT_REMEMBER_LABEL);
    bar.dismiss();
  });

  it('displays running task progress and 6s clickable artifact toast in TaskBadge', () => {
    const container = new FakeElement('div');
    const clicked: string[] = [];
    const badge = new TaskBadge(container as unknown as HTMLElement, {
      onArtifactClick: (id) => clicked.push(id),
      artifactDisplayMs: 6000
    });

    const root = container.children[0];
    const textEl = root.findByClass('task-badge-text');

    const runningSnapshot: TasksSnapshotMessage = {
      type: 'tasks.snapshot',
      active_count: 1,
      tasks: [
        {
          task_id: 'tsk_1',
          title: '联网检索',
          tool_name: 'web_research',
          status: 'running',
          progress_text: '正在抓取并提炼 3 篇网页正文…',
          created_at: 1000,
          finished_at: null,
          artifact_id: null
        }
      ],
      latest_artifact: null
    };

    badge.updateSnapshot(runningSnapshot, 1001);
    expect(root.classList.contains('hidden')).toBe(false);
    expect(root.classList.contains('running')).toBe(true);
    expect(textEl?.textContent).toBe('正在抓取并提炼 3 篇网页正文…');

    const doneSnapshot: TasksSnapshotMessage = {
      type: 'tasks.snapshot',
      active_count: 0,
      tasks: [],
      latest_artifact: {
        artifact_id: 'art_x9y8z7',
        title: '量子退相干最新进展简报',
        kind: 'web_research',
        created_at: 1005
      }
    };

    badge.updateSnapshot(doneSnapshot, 1006);
    expect(root.classList.contains('artifact')).toBe(true);
    expect(root.classList.contains('clickable')).toBe(true);
    expect(textEl?.textContent).toBe('已生成简报：量子退相干最新进展简报');
    expect(badge.containsPoint(50, 25)).toBe(true);

    root.dispatchEvent('click');
    expect(clicked).toEqual(['art_x9y8z7']);

    vi.advanceTimersByTime(6000);
    expect(root.classList.contains('hidden')).toBe(true);
    expect(badge.containsPoint(50, 25)).toBe(false);
  });
});

describe('Phase 6: toolsTab pure directory & provider helpers', () => {
  it('normalizes search provider options safely', () => {
    expect(normalizeSearchProvider('duckduckgo')).toBe('duckduckgo');
    expect(normalizeSearchProvider('tavily')).toBe('tavily');
    expect(normalizeSearchProvider('bocha')).toBe('bocha');
    expect(normalizeSearchProvider('invalid')).toBe('duckduckgo');
    expect(normalizeSearchProvider(undefined)).toBe('duckduckgo');
  });

  it('normalizes, deduplicates, adds, and removes allowed organize directories', () => {
    expect(normalizeDirectoryEntry('  "D:\\Downloads\\"  ')).toBe('D:\\Downloads');
    expect(normalizeDirectoryEntry('c:\\')).toBe('C:\\');

    const normalized = normalizeAllowedDirs([
      'D:\\Downloads\\',
      'd:\\downloads',
      '  ',
      '"E:\\Notes"'
    ]);
    expect(normalized).toEqual(['D:\\Downloads', 'E:\\Notes']);

    const dup = addAllowedDir(normalized, 'd:\\downloads\\');
    expect(dup.added).toBe(false);
    expect(dup.dirs).toEqual(['D:\\Downloads', 'E:\\Notes']);

    const empty = addAllowedDir(normalized, '   ');
    expect(empty.added).toBe(false);

    const added = addAllowedDir(normalized, 'F:\\LabDocs\\');
    expect(added.added).toBe(true);
    expect(added.dirs).toEqual(['D:\\Downloads', 'E:\\Notes', 'F:\\LabDocs']);

    const removed = removeAllowedDir(added.dirs, 'e:\\notes');
    expect(removed).toEqual(['D:\\Downloads', 'F:\\LabDocs']);
  });

  it('appends background task-* and timer-* utterances behind active chat voice without chopping it', async () => {
    const { VoiceQueueController } = await import('../src/renderer/audio/voicePlayer');
    const q = new VoiceQueueController();
    expect(q.enqueue({ utteranceId: 'chat-1', textChunk: '我先去后台帮你读一下。' }).interrupted).toBe(false);
    // Background task report arrives while chat-1 is still finishing -> must NOT interrupt chat-1!
    expect(q.enqueue({ utteranceId: 'task-99', textChunk: '文档看完了，重点有三条。' }).interrupted).toBe(false);
    expect(q.pendingCount).toBe(2);
    // Real new user chat turn MUST still interrupt immediately!
    expect(q.enqueue({ utteranceId: 'chat-2', textChunk: '收到你的新问题。' }).interrupted).toBe(true);
    expect(q.pendingCount).toBe(1);
  });
});
