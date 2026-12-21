import './notebook.css';
import type {
  KurisuDesktopBridge,
  NotebookArtifactDetail,
  NotebookArtifactSummary,
  NotebookHistoryItem,
  NotebookOpenOptions,
  NotebookPomodoroView,
  NotebookTabName,
  NotebookTaskSummary,
  NotebookTodoItem
} from '../../shared/ipc';
import { TasksWsClient } from '../net/tasksWsClient';
import { applyI18nToDom, t, type SupportedLocale } from '../../shared/i18n';
import { renderMarkdownToElement } from './markdownRenderer';
import {
  filterArtifactSummaries,
  filterHistoryItems,
  formatArtifactKindBadge,
  formatHistorySourceChip,
  formatRemainingSeconds,
  formatTimestampShort,
  sortTodoItems
} from './notebookHelpers';

declare global {
  interface Window {
    kurisuDesktop?: KurisuDesktopBridge;
  }
}

const desktop = window.kurisuDesktop;

const closeBtn = document.getElementById('nb-close-btn') as HTMLButtonElement;
const feedbackEl = document.getElementById('nb-feedback') as HTMLSpanElement;

const tabButtons: Record<NotebookTabName, HTMLButtonElement> = {
  artifacts: document.getElementById('nb-tab-artifacts') as HTMLButtonElement,
  history: document.getElementById('nb-tab-history') as HTMLButtonElement,
  tasks: document.getElementById('nb-tab-tasks') as HTMLButtonElement
};

const panes: Record<NotebookTabName, HTMLElement> = {
  artifacts: document.getElementById('nb-pane-artifacts') as HTMLElement,
  history: document.getElementById('nb-pane-history') as HTMLElement,
  tasks: document.getElementById('nb-pane-tasks') as HTMLElement
};

// Artifacts elements
const artListView = document.getElementById('nb-artifacts-list-view') as HTMLDivElement;
const artDetailView = document.getElementById('nb-artifacts-detail-view') as HTMLDivElement;
const artSearchInput = document.getElementById('nb-art-search') as HTMLInputElement;
const artRefreshBtn = document.getElementById('nb-art-refresh') as HTMLButtonElement;
const artListEl = document.getElementById('nb-art-list') as HTMLDivElement;
const artBackBtn = document.getElementById('nb-art-back') as HTMLButtonElement;
const artCopyBtn = document.getElementById('nb-art-copy') as HTMLButtonElement;
const artEditBtn = document.getElementById('nb-art-edit') as HTMLButtonElement;
const artExportBtn = document.getElementById('nb-art-export') as HTMLButtonElement;
const artDeleteBtn = document.getElementById('nb-art-delete') as HTMLButtonElement;
const artDetailBadge = document.getElementById('nb-art-detail-badge') as HTMLSpanElement;
const artDetailTime = document.getElementById('nb-art-detail-time') as HTMLSpanElement;
const artOpenDirBtn = document.getElementById('nb-art-open-dir') as HTMLButtonElement;
const artReadPanel = document.getElementById('nb-art-read-panel') as HTMLDivElement;
const artDetailTitle = document.getElementById('nb-art-detail-title') as HTMLHeadingElement;
const artMarkdownEl = document.getElementById('nb-art-markdown') as HTMLDivElement;
const artEditPanel = document.getElementById('nb-art-edit-panel') as HTMLDivElement;
const artEditTitle = document.getElementById('nb-art-edit-title') as HTMLInputElement;
const artEditContent = document.getElementById('nb-art-edit-content') as HTMLTextAreaElement;
const artSaveBtn = document.getElementById('nb-art-save') as HTMLButtonElement;
const artCancelEditBtn = document.getElementById('nb-art-cancel-edit') as HTMLButtonElement;

// History elements
const histSearchInput = document.getElementById('nb-hist-search') as HTMLInputElement;
const histRefreshBtn = document.getElementById('nb-hist-refresh') as HTMLButtonElement;
const histClearBtn = document.getElementById('nb-hist-clear') as HTMLButtonElement;
const histListEl = document.getElementById('nb-hist-list') as HTMLDivElement;

// Tasks & Pomodoro elements
const pomoStatusEl = document.getElementById('nb-pomo-status') as HTMLSpanElement;
const pomoTimerEl = document.getElementById('nb-pomo-timer') as HTMLDivElement;
const pomoLabelEl = document.getElementById('nb-pomo-label') as HTMLDivElement;
const pomoStart25Btn = document.getElementById('nb-pomo-start-25') as HTMLButtonElement;
const pomoCustomMinInput = document.getElementById('nb-pomo-custom-min') as HTMLInputElement;
const pomoStartCustomBtn = document.getElementById('nb-pomo-start-custom') as HTMLButtonElement;
const pomoCancelBtn = document.getElementById('nb-pomo-cancel') as HTMLButtonElement;
const tasksRefreshBtn = document.getElementById('nb-tasks-refresh') as HTMLButtonElement;
const bgTasksListEl = document.getElementById('nb-bg-tasks-list') as HTMLDivElement;
const todoCountEl = document.getElementById('nb-todo-count') as HTMLSpanElement;
const todoInput = document.getElementById('nb-todo-input') as HTMLInputElement;
const todoAddBtn = document.getElementById('nb-todo-add') as HTMLButtonElement;
const todoListEl = document.getElementById('nb-todo-list') as HTMLDivElement;

let activeTab: NotebookTabName = 'artifacts';
let currentLocale: SupportedLocale = 'zh-CN';
let loadedArtifacts: NotebookArtifactSummary[] = [];
let activeArtifact: NotebookArtifactDetail | null = null;
let editingArtifact = false;
let lastExportedDir = '';

let loadedHistory: NotebookHistoryItem[] = [];
let loadedTodos: NotebookTodoItem[] = [];
let loadedTasks: NotebookTaskSummary[] = [];
let currentPomodoro: NotebookPomodoroView | null = null;
let pomoRemainingLocal = 0;

let deleteArmTimer: number | null = null;
let deleteArmed = false;
let clearHistArmTimer: number | null = null;
let clearHistArmed = false;

function setFeedback(msg: string, tone: 'neutral' | 'ok' | 'err' = 'neutral'): void {
  feedbackEl.textContent = msg;
  feedbackEl.className = `nb-feedback${tone === 'ok' ? ' ok' : tone === 'err' ? ' err' : ''}`;
}

function resetDeleteArm(): void {
  if (deleteArmTimer !== null) {
    clearTimeout(deleteArmTimer);
    deleteArmTimer = null;
  }
  deleteArmed = false;
  artDeleteBtn.textContent = t(currentLocale, 'nb.art.delete');
  artDeleteBtn.classList.remove('armed');
}

function resetClearHistArm(): void {
  if (clearHistArmTimer !== null) {
    clearTimeout(clearHistArmTimer);
    clearHistArmTimer = null;
  }
  clearHistArmed = false;
  histClearBtn.textContent = t(currentLocale, 'nb.hist.clear');
  histClearBtn.classList.remove('armed');
}

function applyLocale(locale: SupportedLocale): void {
  currentLocale = locale;
  document.title = t(locale, 'nb.title');
  applyI18nToDom(document, locale);
  if (!deleteArmed) artDeleteBtn.textContent = t(locale, 'nb.art.delete');
  if (!clearHistArmed) histClearBtn.textContent = t(locale, 'nb.hist.clear');
  renderArtifactList();
  if (activeArtifact) {
    artDetailBadge.textContent = formatArtifactKindBadge(activeArtifact.kind, currentLocale);
  }
  renderHistoryList();
  renderPomodoro();
  renderBackgroundTasks();
  renderTodos();
}

function switchTab(tab: NotebookTabName): void {
  activeTab = tab;
  (Object.keys(tabButtons) as NotebookTabName[]).forEach((key) => {
    tabButtons[key].classList.toggle('active', key === tab);
    panes[key].classList.toggle('hidden', key !== tab);
  });
  setFeedback('');
  if (tab === 'artifacts') {
    void loadArtifacts();
  } else if (tab === 'history') {
    void loadHistory();
  } else {
    void loadTasks();
  }
}

// ==================== Artifacts ====================

function showArtifactListView(): void {
  editingArtifact = false;
  activeArtifact = null;
  resetDeleteArm();
  artDetailView.classList.add('hidden');
  artListView.classList.remove('hidden');
}

function renderArtifactList(): void {
  while (artListEl.firstChild) artListEl.removeChild(artListEl.firstChild);
  const filtered = filterArtifactSummaries(loadedArtifacts, artSearchInput.value, currentLocale);
  if (filtered.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'nb-empty';
    empty.textContent = loadedArtifacts.length
      ? t(currentLocale, 'nb.art.emptySearch')
      : t(currentLocale, 'nb.art.empty');
    artListEl.appendChild(empty);
    return;
  }

  for (const item of filtered) {
    const card = document.createElement('div');
    card.className = 'nb-art-card';
    card.addEventListener('click', () => {
      void openArtifactDetail(item.artifact_id);
    });

    const top = document.createElement('div');
    top.className = 'nb-art-card-top';
    const badge = document.createElement('span');
    badge.className = 'nb-kind-badge';
    badge.textContent = formatArtifactKindBadge(item.kind, currentLocale);
    const time = document.createElement('span');
    time.className = 'nb-muted';
    time.textContent = formatTimestampShort(item.updated_at ?? item.created_at);
    top.append(badge, time);

    const title = document.createElement('div');
    title.className = 'nb-art-title';
    title.textContent = item.title || t(currentLocale, 'nb.art.untitled');

    card.append(top, title);
    if (item.summary) {
      const sum = document.createElement('div');
      sum.className = 'nb-art-summary';
      sum.textContent = item.summary;
      card.appendChild(sum);
    }
    artListEl.appendChild(card);
  }
}

async function loadArtifacts(): Promise<void> {
  if (!desktop) return;
  const res = await desktop.getNotebookArtifacts(artSearchInput.value.trim(), 50);
  if (!res.ok) {
    setFeedback(res.error || '读取实验笔记失败', 'err');
    return;
  }
  loadedArtifacts = res.artifacts || [];
  renderArtifactList();
}

function renderArtifactDetail(art: NotebookArtifactDetail): void {
  activeArtifact = art;
  editingArtifact = false;
  resetDeleteArm();
  artDetailBadge.textContent = formatArtifactKindBadge(art.kind);
  artDetailTime.textContent = formatTimestampShort(art.updated_at ?? art.created_at);
  artDetailTitle.textContent = art.title || '未命名笔记';
  renderMarkdownToElement(artMarkdownEl, art.content_md || '');

  artReadPanel.classList.remove('hidden');
  artEditPanel.classList.add('hidden');
  artListView.classList.add('hidden');
  artDetailView.classList.remove('hidden');
}

async function openArtifactDetail(artifactId: string): Promise<void> {
  if (!desktop || !artifactId) return;
  setFeedback('正在载入笔记正文…');
  const res = await desktop.getNotebookArtifactDetail(artifactId);
  if (!res.ok || !res.artifact) {
    setFeedback(res.error || '未能找到该篇实验笔记', 'err');
    return;
  }
  lastExportedDir = '';
  artOpenDirBtn.classList.add('hidden');
  renderArtifactDetail(res.artifact);
  setFeedback('');
}

artBackBtn.addEventListener('click', () => {
  showArtifactListView();
  void loadArtifacts();
});

artSearchInput.addEventListener('input', () => renderArtifactList());
artRefreshBtn.addEventListener('click', () => void loadArtifacts());

artCopyBtn.addEventListener('click', async () => {
  if (!activeArtifact) return;
  try {
    await navigator.clipboard.writeText(activeArtifact.content_md || '');
    setFeedback('已复制全文到剪贴板。', 'ok');
  } catch {
    setFeedback('复制失败，请重试。', 'err');
  }
});

artEditBtn.addEventListener('click', () => {
  if (!activeArtifact) return;
  editingArtifact = true;
  artEditTitle.value = activeArtifact.title || '';
  artEditContent.value = activeArtifact.content_md || '';
  artReadPanel.classList.add('hidden');
  artEditPanel.classList.remove('hidden');
  artEditContent.focus();
});

artCancelEditBtn.addEventListener('click', () => {
  editingArtifact = false;
  artEditPanel.classList.add('hidden');
  artReadPanel.classList.remove('hidden');
});

artSaveBtn.addEventListener('click', async () => {
  if (!desktop || !activeArtifact) return;
  const nextTitle = artEditTitle.value.trim() || activeArtifact.title;
  const nextMd = artEditContent.value;
  setFeedback('正在保存笔记修改…');
  const res = await desktop.mutateNotebookArtifact({
    action: 'update',
    artifact_id: activeArtifact.artifact_id,
    title: nextTitle,
    content_md: nextMd
  });
  if (!res.ok) {
    setFeedback(res.error || '保存笔记失败', 'err');
    return;
  }
  const updated: NotebookArtifactDetail = res.artifact ?? {
    ...activeArtifact,
    title: nextTitle,
    content_md: nextMd
  };
  renderArtifactDetail(updated);
  setFeedback('笔记已保存。', 'ok');
  void loadArtifacts();
});

artExportBtn.addEventListener('click', async () => {
  if (!desktop || !activeArtifact) return;
  setFeedback('正在导出 Markdown 文件…');
  const res = await desktop.mutateNotebookArtifact({
    action: 'export',
    artifact_id: activeArtifact.artifact_id
  });
  if (!res.ok) {
    setFeedback(res.error || '导出失败', 'err');
    return;
  }
  const dir = res.output_dir || 'data/notes';
  lastExportedDir = dir;
  artOpenDirBtn.classList.remove('hidden');
  setFeedback(
    res.exported_path ? `已导出至 ${res.exported_path}` : res.detail || '已导出 .md 文件。',
    'ok'
  );
});

artOpenDirBtn.addEventListener('click', async () => {
  if (!desktop) return;
  const res = await desktop.openToolsFolder(lastExportedDir || 'data/notes');
  if (!res.ok) {
    setFeedback(res.error || '打开目录失败', 'err');
  }
});

artDeleteBtn.addEventListener('click', async () => {
  if (!desktop || !activeArtifact) return;
  if (!deleteArmed) {
    deleteArmed = true;
    artDeleteBtn.textContent = '再点确认删除？';
    artDeleteBtn.classList.add('armed');
    deleteArmTimer = window.setTimeout(() => resetDeleteArm(), 3000);
    return;
  }
  const targetId = activeArtifact.artifact_id;
  resetDeleteArm();
  const res = await desktop.mutateNotebookArtifact({
    action: 'delete',
    artifact_id: targetId
  });
  if (!res.ok) {
    setFeedback(res.error || '删除失败', 'err');
    return;
  }
  showArtifactListView();
  setFeedback('已删除该篇实验笔记。', 'ok');
  await loadArtifacts();
});

// ==================== History ====================

function renderHistoryList(): void {
  while (histListEl.firstChild) histListEl.removeChild(histListEl.firstChild);
  const filtered = filterHistoryItems(loadedHistory, histSearchInput.value, currentLocale);
  if (filtered.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'nb-empty';
    empty.textContent = loadedHistory.length
      ? t(currentLocale, 'nb.hist.emptySearch')
      : t(currentLocale, 'nb.hist.empty');
    histListEl.appendChild(empty);
    return;
  }

  const userName = t(currentLocale, 'nb.hist.user');
  const assistantName = t(currentLocale, 'nb.hist.assistant');
  const colon = currentLocale === 'en' ? ': ' : '：';

  for (const item of filtered) {
    const isAssistant = item.role === 'assistant';
    const userLine = (item.user_text ?? '').trim();
    const replyLine = (item.assistant_text ?? item.content ?? '').trim();
    const isSystemTrigger = item.source === 'proactive' || item.source === 'task';
    const card = document.createElement('div');
    card.className = `nb-hist-card${isAssistant ? ' assistant' : ''}`;

    const head = document.createElement('div');
    head.className = 'nb-hist-head';

    const tags = document.createElement('div');
    tags.className = 'nb-hist-tags';

    const roleTag = document.createElement('span');
    roleTag.className = 'nb-role-tag';
    roleTag.textContent =
      userLine && !isSystemTrigger
        ? `${userName} / ${assistantName}`
        : isAssistant
          ? assistantName
          : userName;

    const src = formatHistorySourceChip(item.source, currentLocale);
    const srcChip = document.createElement('span');
    srcChip.className = 'nb-source-chip';
    srcChip.textContent = `${src.icon} ${src.label}`;

    tags.append(roleTag, srcChip);

    if (item.interrupted) {
      const intBadge = document.createElement('span');
      intBadge.className = 'nb-interrupt-badge';
      intBadge.textContent = t(currentLocale, 'nb.hist.interrupted');
      tags.appendChild(intBadge);
    }

    const copyPayload =
      userLine && !isSystemTrigger
        ? `${userName}${colon}${userLine}\n${assistantName}${colon}${replyLine}`
        : replyLine || userLine;

    const right = document.createElement('div');
    right.className = 'nb-hist-tags';
    const timeEl = document.createElement('span');
    timeEl.className = 'nb-muted';
    timeEl.textContent = formatTimestampShort(item.created_at);
    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'nb-btn';
    copyBtn.textContent = t(currentLocale, 'nb.hist.copy');
    copyBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(copyPayload);
        setFeedback(t(currentLocale, 'nb.hist.copied'), 'ok');
      } catch {
        setFeedback(t(currentLocale, 'nb.art.copyFail'), 'err');
      }
    });
    right.append(timeEl, copyBtn);

    head.append(tags, right);
    card.appendChild(head);

    if (userLine) {
      const userEl = document.createElement('div');
      userEl.className = 'nb-hist-user';
      userEl.textContent = isSystemTrigger ? userLine : `${userName}${colon}${userLine}`;
      card.appendChild(userEl);
    }

    const body = document.createElement('div');
    body.className = 'nb-hist-body';
    body.textContent = userLine && !isSystemTrigger ? `${assistantName}${colon}${replyLine}` : replyLine;

    card.appendChild(body);
    histListEl.appendChild(card);
  }
}

async function loadHistory(): Promise<void> {
  if (!desktop) return;
  const res = await desktop.getNotebookHistory(histSearchInput.value.trim(), 80);
  if (!res.ok) {
    setFeedback(res.error || '读取对话历史失败', 'err');
    return;
  }
  loadedHistory = res.items || [];
  renderHistoryList();
}

histSearchInput.addEventListener('input', () => renderHistoryList());
histRefreshBtn.addEventListener('click', () => void loadHistory());
histClearBtn.addEventListener('click', async () => {
  if (!desktop) return;
  if (!clearHistArmed) {
    clearHistArmed = true;
    histClearBtn.textContent = '确认清空？3s内再点';
    histClearBtn.classList.add('armed');
    clearHistArmTimer = window.setTimeout(() => resetClearHistArm(), 3000);
    return;
  }
  resetClearHistArm();
  const res = await desktop.clearNotebookHistory();
  if (!res.ok) {
    setFeedback(res.error || '清空对话历史失败', 'err');
    return;
  }
  loadedHistory = [];
  renderHistoryList();
  setFeedback('已清空近期对话流水。', 'ok');
});

// ==================== Tasks, Pomodoro & Todos ====================

function renderPomodoro(): void {
  if (currentPomodoro && currentPomodoro.active) {
    pomoStatusEl.textContent = t(currentLocale, 'nb.pomo.running');
    pomoTimerEl.textContent = formatRemainingSeconds(pomoRemainingLocal);
    pomoLabelEl.textContent =
      currentPomodoro.label || t(currentLocale, 'nb.pomo.runningDefault');
    pomoCancelBtn.classList.remove('hidden');
  } else {
    pomoStatusEl.textContent = t(currentLocale, 'nb.pomo.idle');
    pomoTimerEl.textContent = '25:00';
    pomoLabelEl.textContent = t(currentLocale, 'nb.pomo.ready');
    pomoCancelBtn.classList.add('hidden');
  }
}

function renderBackgroundTasks(): void {
  while (bgTasksListEl.firstChild) bgTasksListEl.removeChild(bgTasksListEl.firstChild);
  if (loadedTasks.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'nb-muted';
    empty.textContent = t(currentLocale, 'nb.tasks.bgEmpty');
    bgTasksListEl.appendChild(empty);
    return;
  }
  for (const item of loadedTasks) {
    const row = document.createElement('div');
    row.className = 'nb-task-row';

    const info = document.createElement('div');
    info.className = 'nb-task-info';
    const title = document.createElement('div');
    title.className = 'nb-task-title';
    title.textContent = item.title || item.tool_name;
    const progress = document.createElement('div');
    progress.className = 'nb-muted';
    progress.textContent = item.progress_text || item.status;
    info.append(title, progress);

    row.appendChild(info);
    if (item.artifact_id) {
      const openBtn = document.createElement('button');
      openBtn.type = 'button';
      openBtn.className = 'nb-btn accent';
      openBtn.textContent = t(currentLocale, 'nb.tasks.viewArtifact');
      openBtn.addEventListener('click', () => {
        switchTab('artifacts');
        void openArtifactDetail(item.artifact_id!);
      });
      row.appendChild(openBtn);
    }
    bgTasksListEl.appendChild(row);
  }
}

function renderTodos(): void {
  while (todoListEl.firstChild) todoListEl.removeChild(todoListEl.firstChild);
  const sorted = sortTodoItems(loadedTodos);
  const pendingCount = sorted.filter((x) => !x.done).length;
  todoCountEl.textContent = t(currentLocale, 'nb.todo.count', {
    pending: pendingCount,
    total: sorted.length
  });

  if (sorted.length === 0) {
    const empty = document.createElement('div');
    empty.className = 'nb-muted';
    empty.textContent = t(currentLocale, 'nb.todo.empty');
    todoListEl.appendChild(empty);
    return;
  }

  for (const todo of sorted) {
    const row = document.createElement('div');
    row.className = 'nb-todo-row';

    const label = document.createElement('label');
    label.className = `nb-todo-label${todo.done ? ' done' : ''}`;
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.checked = todo.done;
    cb.addEventListener('change', async () => {
      if (!desktop) return;
      const res = await desktop.mutateNotebookTodo({
        action: 'toggle',
        id: todo.id,
        done: cb.checked
      });
      applyTasksView(res);
    });
    const text = document.createElement('span');
    text.textContent = todo.title;
    label.append(cb, text);

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'nb-btn danger';
    delBtn.textContent = t(currentLocale, 'nb.art.delete');
    delBtn.addEventListener('click', async () => {
      if (!desktop) return;
      const res = await desktop.mutateNotebookTodo({ action: 'delete', id: todo.id });
      applyTasksView(res);
    });

    row.append(label, delBtn);
    todoListEl.appendChild(row);
  }
}

function applyTasksView(res: {
  ok: boolean;
  tasks: NotebookTaskSummary[];
  todos: NotebookTodoItem[];
  pomodoro: NotebookPomodoroView | null;
  error?: string;
}): void {
  if (!res.ok) {
    setFeedback(res.error || '加载日程与任务失败', 'err');
    return;
  }
  loadedTasks = res.tasks || [];
  loadedTodos = res.todos || [];
  currentPomodoro = res.pomodoro ?? null;
  if (currentPomodoro?.active) {
    if (typeof currentPomodoro.remaining_sec === 'number') {
      pomoRemainingLocal = Math.max(0, Math.floor(currentPomodoro.remaining_sec));
    } else if (typeof currentPomodoro.ends_at === 'number') {
      pomoRemainingLocal = Math.max(0, Math.floor(currentPomodoro.ends_at - Date.now() / 1000));
    }
  } else {
    pomoRemainingLocal = 0;
  }
  renderPomodoro();
  renderBackgroundTasks();
  renderTodos();
}

async function loadTasks(): Promise<void> {
  if (!desktop) return;
  const res = await desktop.getNotebookTasks();
  applyTasksView(res);
}

pomoStart25Btn.addEventListener('click', async () => {
  if (!desktop) return;
  const res = await desktop.mutateNotebookPomodoro({
    action: 'start',
    minutes: 25,
    label: '25 分钟专注实验'
  });
  applyTasksView(res);
  setFeedback('已启动 25 分钟番茄钟。', 'ok');
});

pomoStartCustomBtn.addEventListener('click', async () => {
  if (!desktop) return;
  const mins = Math.max(1, Math.min(180, Math.floor(Number(pomoCustomMinInput.value) || 15)));
  const res = await desktop.mutateNotebookPomodoro({
    action: 'start',
    minutes: mins,
    label: `${mins} 分钟专注计时`
  });
  applyTasksView(res);
  setFeedback(`已启动 ${mins} 分钟番茄钟。`, 'ok');
});

pomoCancelBtn.addEventListener('click', async () => {
  if (!desktop) return;
  const res = await desktop.mutateNotebookPomodoro({ action: 'cancel' });
  applyTasksView(res);
  setFeedback('已取消当前番茄钟。', 'ok');
});

async function handleAddTodo(): Promise<void> {
  if (!desktop) return;
  const title = todoInput.value.trim();
  if (!title) return;
  todoInput.value = '';
  const res = await desktop.mutateNotebookTodo({ action: 'add', title });
  applyTasksView(res);
}

todoAddBtn.addEventListener('click', () => void handleAddTodo());
todoInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    void handleAddTodo();
  }
});
tasksRefreshBtn.addEventListener('click', () => void loadTasks());

// Tick pomodoro countdown smoothly every second
window.setInterval(() => {
  if (currentPomodoro?.active && pomoRemainingLocal > 0) {
    pomoRemainingLocal -= 1;
    pomoTimerEl.textContent = formatRemainingSeconds(pomoRemainingLocal);
  }
}, 1000);

// Live background task push updates
const tasksWs = new TasksWsClient({
  onSnapshot: (snap) => {
    loadedTasks = snap.tasks;
    if (activeTab === 'tasks') {
      renderBackgroundTasks();
    }
  }
});

// Tab switching & navigation
(Object.keys(tabButtons) as NotebookTabName[]).forEach((key) => {
  tabButtons[key].addEventListener('click', () => switchTab(key));
});

function handleNavigate(opts: NotebookOpenOptions): void {
  const targetTab: NotebookTabName =
    opts.tab === 'history' || opts.tab === 'tasks' ? opts.tab : 'artifacts';
  switchTab(targetTab);
  if (targetTab === 'artifacts' && opts.artifactId) {
    void openArtifactDetail(opts.artifactId);
  } else if (targetTab === 'artifacts') {
    showArtifactListView();
  }
}

closeBtn.addEventListener('click', () => desktop?.closeNotebookWindow());
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (editingArtifact) {
      editingArtifact = false;
      artEditPanel.classList.add('hidden');
      artReadPanel.classList.remove('hidden');
      return;
    }
    desktop?.closeNotebookWindow();
  }
});

function init(): void {
  const params = new URLSearchParams(window.location.search);
  const initialTab = params.get('tab');
  const initialArtifactId = params.get('artifactId') || undefined;

  if (desktop) {
    desktop.onNotebookNavigate((opts) => handleNavigate(opts));
    void desktop.getLocaleSettings().then((v) => applyLocale(v.locale));
    desktop.onLocaleChanged((v) => applyLocale(v.locale));
    void desktop
      .getState()
      .then((snap) => {
        tasksWs.setAuthToken(snap.gatewayToken);
      })
      .finally(() => {
        tasksWs.connect();
      });
  } else {
    tasksWs.connect();
  }
  handleNavigate({
    tab:
      initialTab === 'history' || initialTab === 'tasks' || initialTab === 'artifacts'
        ? initialTab
        : 'artifacts',
    artifactId: initialArtifactId
  });
}

init();
