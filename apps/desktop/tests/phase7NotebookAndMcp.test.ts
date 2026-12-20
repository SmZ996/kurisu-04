import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  isSafeLinkUrl,
  renderMarkdownToElement
} from '../src/renderer/notebook/markdownRenderer';
import {
  filterArtifactSummaries,
  filterHistoryItems,
  formatArtifactKindBadge,
  formatHistorySourceChip,
  formatRemainingSeconds,
  sortTodoItems
} from '../src/renderer/notebook/notebookHelpers';
import {
  parseMcpServersJson,
  splitArgsString
} from '../src/renderer/settings/mcpPanel';
import {
  adaptBackendArtifactDetail,
  adaptBackendArtifactMutateResult,
  adaptBackendArtifactsList,
  adaptBackendHistoryList,
  adaptBackendTasksView,
  toBackendArtifactMutateBody,
  unwrapMcpProbePayload
} from '../src/shared/ipc';
import { parseTasksSnapshotMessage } from '../src/renderer/net/tasksWsClient';
import { TaskBadge } from '../src/renderer/ui/taskBadge';

class MiniClassList {
  private readonly set = new Set<string>();
  constructor(initial = '') {
    for (const part of initial.split(/\s+/).filter(Boolean)) this.set.add(part);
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

class MiniNode {
  tagName: string;
  textContent = '';
  classList = new MiniClassList();
  attrs: Record<string, string> = {};
  children: MiniNode[] = [];
  private listeners = new Map<string, Array<(ev: unknown) => void>>();

  constructor(tag: string, text = '') {
    this.tagName = tag.toUpperCase();
    this.textContent = text;
  }

  set className(val: string) {
    this.classList = new MiniClassList(val);
  }

  get firstChild(): MiniNode | null {
    return this.children[0] ?? null;
  }

  setAttribute(name: string, value: string): void {
    this.attrs[name] = value;
  }

  appendChild(child: MiniNode): MiniNode {
    this.children.push(child);
    return child;
  }

  append(...nodes: MiniNode[]): void {
    for (const n of nodes) this.children.push(n);
  }

  removeChild(child: MiniNode): MiniNode {
    const idx = this.children.indexOf(child);
    if (idx >= 0) this.children.splice(idx, 1);
    return child;
  }

  addEventListener(event: string, fn: (ev: unknown) => void): void {
    const list = this.listeners.get(event) ?? [];
    list.push(fn);
    this.listeners.set(event, list);
  }

  getBoundingClientRect(): { left: number; right: number; top: number; bottom: number } {
    return { left: 0, right: 200, top: 0, bottom: 40 };
  }

  collectTags(out: string[] = []): string[] {
    if (this.tagName !== '#TEXT') out.push(this.tagName);
    for (const c of this.children) c.collectTags(out);
    return out;
  }

  collectText(): string {
    if (this.children.length === 0) return this.textContent;
    return this.children.map((c) => c.collectText()).join('');
  }

  findByClass(cls: string): MiniNode | null {
    if (this.classList.contains(cls)) return this;
    for (const c of this.children) {
      const found = c.findByClass(cls);
      if (found) return found;
    }
    return null;
  }
}

function makeFakeDoc(): Document {
  return {
    createElement: (tag: string) => new MiniNode(tag),
    createTextNode: (text: string) => new MiniNode('#TEXT', text)
  } as unknown as Document;
}

describe('Phase 7: Pure DOM Markdown renderer & XSS defense', () => {
  it('renders headings, bold, code blocks, lists, tables, and safe links without innerHTML', () => {
    const fakeDoc = makeFakeDoc();
    const root = new MiniNode('div');
    const md = [
      '# 实验记录',
      '',
      '包含 **重点** 与 `inline_code` 以及 [安全链接](https://example.com/doc)。',
      '',
      '- 条目一',
      '- 条目二',
      '',
      '| 项目 | 结果 |',
      '| --- | --- |',
      '| 延迟 | 12ms |',
      '',
      '```ts',
      'const x = 42;',
      '```'
    ].join('\n');

    renderMarkdownToElement(root as unknown as HTMLElement, md, fakeDoc);
    const tags = root.collectTags();
    expect(tags).toContain('H1');
    expect(tags).toContain('STRONG');
    expect(tags).toContain('CODE');
    expect(tags).toContain('A');
    expect(tags).toContain('UL');
    expect(tags).toContain('TABLE');
    expect(tags).toContain('PRE');
    expect(root.collectText()).toContain('const x = 42;');
  });

  it('neutralizes script/img HTML tags and javascript: links completely', () => {
    expect(isSafeLinkUrl('https://steinsgate.example')).toBe(true);
    expect(isSafeLinkUrl('javascript:alert(1)')).toBe(false);
    expect(isSafeLinkUrl('data:text/html,<script>alert(1)</script>')).toBe(false);

    const fakeDoc = makeFakeDoc();
    const root = new MiniNode('div');
    const malicious =
      '<script>alert(1)</script> <img src=x onerror=alert(2)> [点我](javascript:alert(3))';

    renderMarkdownToElement(root as unknown as HTMLElement, malicious, fakeDoc);
    const tags = root.collectTags();
    expect(tags).not.toContain('SCRIPT');
    expect(tags).not.toContain('IMG');
    expect(tags).not.toContain('A');
    expect(root.collectText()).toContain('<script>alert(1)</script>');
    expect(root.collectText()).toContain('javascript:alert(3)');
  });
});

describe('Phase 7: mcpServers JSON one-click import parser', () => {
  it('parses stdio and http servers from standard mcpServers JSON', () => {
    const raw = JSON.stringify({
      mcpServers: {
        obsidian: {
          command: 'npx',
          args: ['-y', 'mcp-obsidian', 'D:\\My Vault'],
          env: { OBSIDIAN_API_KEY: 'secret-123' }
        },
        'Lab Remote': {
          url: 'http://127.0.0.1:8080/mcp',
          headers: { Authorization: 'Bearer abc' },
          require_confirm: false
        }
      }
    });

    const res = parseMcpServersJson(raw);
    expect(res.ok).toBe(true);
    expect(res.servers).toHaveLength(2);

    const obsidian = res.servers[0];
    expect(obsidian.id).toBe('obsidian');
    expect(obsidian.transport).toBe('stdio');
    expect(obsidian.command).toBe('npx');
    expect(obsidian.args).toEqual(['-y', 'mcp-obsidian', 'D:\\My Vault']);
    expect(obsidian.pendingEnv).toEqual({ OBSIDIAN_API_KEY: 'secret-123' });
    expect(obsidian.requireConfirm).toBe(true);

    const remote = res.servers[1];
    expect(remote.id).toBe('lab_remote');
    expect(remote.transport).toBe('http');
    expect(remote.url).toBe('http://127.0.0.1:8080/mcp');
    expect(remote.pendingHeaders).toEqual({ Authorization: 'Bearer abc' });
    expect(remote.requireConfirm).toBe(false);
  });

  it('handles malformed JSON, invalid entries, and quoted args gracefully', () => {
    expect(parseMcpServersJson('').ok).toBe(false);
    expect(parseMcpServersJson('{broken').ok).toBe(false);
    expect(parseMcpServersJson('[]').ok).toBe(false);

    const mixed = parseMcpServersJson(
      JSON.stringify({
        mcpServers: {
          empty_bad: {},
          valid_one: { command: 'uvx', args: 'mcp-server-git --repo "E:\\My Repo"' }
        }
      })
    );
    expect(mixed.ok).toBe(true);
    expect(mixed.servers).toHaveLength(1);
    expect(mixed.warnings.length).toBe(1);
    expect(mixed.servers[0].args).toEqual(['mcp-server-git', '--repo', 'E:\\My Repo']);
    expect(splitArgsString('-y "my arg" --flag')).toEqual(['-y', 'my arg', '--flag']);
  });
});

describe('Phase 7: TaskBadge mcp_result & Notebook pure helpers', () => {
  const origDocument = globalThis.document;

  beforeEach(() => {
    vi.useFakeTimers();
    (globalThis as unknown as { document: unknown }).document = makeFakeDoc();
  });

  afterEach(() => {
    vi.useRealTimers();
    (globalThis as unknown as { document: unknown }).document = origDocument;
  });

  it('accepts mcp_result artifact kind in tasks.snapshot and TaskBadge', () => {
    const raw = JSON.stringify({
      type: 'tasks.snapshot',
      active_count: 0,
      tasks: [],
      latest_artifact: {
        artifact_id: 'art_mcp_01',
        title: 'Obsidian 每日笔记检索',
        kind: 'mcp_result',
        created_at: 2000
      }
    });
    const parsed = parseTasksSnapshotMessage(raw);
    expect(parsed?.latest_artifact?.kind).toBe('mcp_result');

    const container = new MiniNode('div');
    const badge = new TaskBadge(container as unknown as HTMLElement);
    badge.updateSnapshot(parsed!, 2002);

    const textEl = container.children[0].findByClass('task-badge-text');
    expect(textEl?.textContent).toBe('已生成MCP 报告：Obsidian 每日笔记检索');
    expect(formatArtifactKindBadge('mcp_result')).toBe('MCP 报告');
  });

  it('filters artifacts/history and sorts todos with pending items first', () => {
    const artifacts = filterArtifactSummaries(
      [
        { artifact_id: '1', title: '量子退相干', kind: 'web_research', created_at: 10 },
        { artifact_id: '2', title: 'Obsidian 同步', kind: 'mcp_result', created_at: 20 }
      ],
      'mcp'
    );
    expect(artifacts).toHaveLength(1);
    expect(artifacts[0].artifact_id).toBe('2');

    const history = filterHistoryItems(
      [
        { id: 1, role: 'user', content: '帮我查论文', source: 'voice', created_at: 10 },
        {
          id: 2,
          role: 'assistant',
          content: '收到，我去检索一下。',
          source: 'bg_task',
          interrupted: true,
          created_at: 11
        }
      ],
      '后台回报'
    );
    expect(history).toHaveLength(1);
    expect(history[0].id).toBe(2);
    expect(formatHistorySourceChip('voice')).toEqual({ icon: '🎙️', label: '语音' });

    const sortedTodos = sortTodoItems([
      { id: 'done1', title: '已完成', done: true, created_at: 300 },
      { id: 'todo1', title: '较早待办', done: false, created_at: 100 },
      { id: 'todo2', title: '较新待办', done: false, created_at: 200 }
    ]);
    expect(sortedTodos.map((t) => t.id)).toEqual(['todo2', 'todo1', 'done1']);
    expect(formatRemainingSeconds(125)).toBe('02:05');
  });

  it('bridges exact backend /api/notebook/* and /api/settings/mcp/probe wire JSON cleanly', () => {
    const listView = adaptBackendArtifactsList({
      ok: true,
      items: [
        {
          artifact_id: 'art_1',
          title: '文档速读：README.md',
          kind: 'doc_summary',
          source_ref: 'E:\\Makise Kurisu\\README.md',
          preview: '双进程架构核心摘要',
          created_at: 100,
          updated_at: 105
        }
      ]
    });
    expect(listView.artifacts).toHaveLength(1);
    expect(listView.artifacts[0].summary).toBe('双进程架构核心摘要');
    expect(listView.artifacts[0].source).toBe('E:\\Makise Kurisu\\README.md');

    const detailView = adaptBackendArtifactDetail({
      ok: true,
      artifact: {
        artifact_id: 'art_1',
        title: '文档速读：README.md',
        kind: 'doc_summary',
        markdown_content: '# 标题\n完整正文',
        source_ref: 'E:\\Makise Kurisu\\README.md',
        created_at: 100,
        updated_at: 105
      }
    });
    expect(detailView.artifact?.content_md).toBe('# 标题\n完整正文');

    expect(
      toBackendArtifactMutateBody({
        action: 'update',
        artifact_id: 'art_1',
        title: '新标题',
        content_md: '# 更新'
      })
    ).toEqual({
      action: 'update',
      artifact_id: 'art_1',
      title: '新标题',
      markdown_content: '# 更新'
    });

    expect(toBackendArtifactMutateBody({ action: 'export', artifact_id: 'art_1' })).toEqual({
      action: 'export_md',
      artifact_id: 'art_1'
    });

    const expRes = adaptBackendArtifactMutateResult({
      ok: true,
      path: 'E:\\Makise Kurisu\\services\\core\\data\\notes\\readme.md',
      filename: 'readme.md'
    });
    expect(expRes.exported_path).toBe('E:\\Makise Kurisu\\services\\core\\data\\notes\\readme.md');
    expect(expRes.output_dir).toBe('E:\\Makise Kurisu\\services\\core\\data\\notes');

    const histView = adaptBackendHistoryList({
      ok: true,
      items: [
        {
          turn_id: 'trn_1',
          source: 'proactive',
          user_text: '（主动观察画面 6 帧）',
          assistant_text: '还在熬夜调世界线参数？',
          interrupted: false,
          created_at: 500
        },
        {
          turn_id: 'trn_2',
          source: 'task',
          user_text: '[后台任务结果：速读]',
          assistant_text: '文档重点我已经记进实验笔记了。',
          interrupted: false,
          created_at: 510
        }
      ]
    });
    expect(histView.items).toHaveLength(2);
    expect(histView.items[0].content).toBe('还在熬夜调世界线参数？');
    expect(formatHistorySourceChip(histView.items[0].source)).toEqual({
      icon: '👁️',
      label: '看屏陪伴'
    });
    expect(formatHistorySourceChip(histView.items[1].source)).toEqual({
      icon: '📑',
      label: '后台回报'
    });
    expect(filterHistoryItems(histView.items, '世界线')).toHaveLength(1);

    const tasksView = adaptBackendTasksView({
      ok: true,
      active_count: 1,
      background_tasks: [
        {
          task_id: 'tsk_9',
          title: 'MCP：obsidian/search',
          tool_name: 'mcp__obsidian__search',
          status: 'running',
          progress_text: '检索中…',
          created_at: 600,
          finished_at: null,
          artifact_id: null
        }
      ],
      pomodoro: { active: true, label: '实验专注', remaining_sec: 900 },
      todos: [{ id: 'td_1', title: '封板 v2.0', done: false }]
    });
    expect(tasksView.tasks).toHaveLength(1);
    expect(tasksView.tasks[0].task_id).toBe('tsk_9');

    const unwrapped = unwrapMcpProbePayload({
      server: {
        id: 'obsidian',
        name: 'Obsidian',
        enabled: true,
        transport: 'stdio',
        command: 'npx',
        args: ['-y', 'mcp-obsidian'],
        url: '',
        require_confirm: true,
        timeout_sec: 15
      }
    });
    expect(unwrapped.command).toBe('npx');
    expect(unwrapped.id).toBe('obsidian');
  });
});
