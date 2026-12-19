/**
 * Tab 4 (记忆与印象) controller & pure formatting/filtering helpers.
 * Zero usage of window.prompt / window.confirm / window.alert (strict Electron safety).
 */

import type {
  FactTopic,
  KurisuDesktopBridge,
  MemoryEpisodeItem,
  MemoryFactItem,
  MemoryListView,
  MemoryMutatePayload,
  MemoryProfileItem
} from '../../shared/ipc';

export type MemoryFilterCategory = 'all' | 'facts' | 'episodes' | 'profile';

export const FACT_TOPIC_LABELS: Readonly<Record<FactTopic, string>> = {
  project: '项目进展',
  preference: '个人偏好',
  habit: '日常习惯',
  general: '常规事实'
};

export function formatRetentionPercent(retention: number): number {
  if (!Number.isFinite(retention) || retention <= 0) return 0;
  return Math.min(100, Math.round(retention * 100));
}

export function shouldShowWakeButton(frozen: boolean, retention: number): boolean {
  return frozen || formatRetentionPercent(retention) < 80;
}

export function formatUnixTimestamp(tsSeconds: number): string {
  if (!Number.isFinite(tsSeconds) || tsSeconds <= 0) return '未知时间';
  const d = new Date(tsSeconds * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function filterMemoryView(
  view: Pick<MemoryListView, 'facts' | 'episodes' | 'profile'>,
  query: string
): {
  facts: MemoryFactItem[];
  episodes: MemoryEpisodeItem[];
  profile: MemoryProfileItem[];
} {
  const q = query.trim().toLowerCase();
  if (!q) {
    return {
      facts: view.facts,
      episodes: view.episodes,
      profile: view.profile
    };
  }
  return {
    facts: view.facts.filter(
      (f) =>
        f.content.toLowerCase().includes(q) ||
        f.topic.toLowerCase().includes(q) ||
        (FACT_TOPIC_LABELS[f.topic] ?? '').toLowerCase().includes(q)
    ),
    episodes: view.episodes.filter((ep) => ep.summary.toLowerCase().includes(q)),
    profile: view.profile.filter(
      (p) =>
        p.key.toLowerCase().includes(q) ||
        p.value.toLowerCase().includes(q) ||
        p.evidence.toLowerCase().includes(q)
    )
  };
}

export function formatDraftStatusText(
  bufferedTurns: number,
  batchTriggerTurns = 12,
  idleTriggerSeconds = 180
): string {
  const mins = Math.max(1, Math.round(idleTriggerSeconds / 60));
  return `当前对话草稿：${bufferedTurns} 轮待归档（满 ${batchTriggerTurns} 轮或静默 ${mins} 分钟自动入库）`;
}

export interface MemoryTabControllerOptions {
  desktop: KurisuDesktopBridge | undefined;
  setFeedback: (msg: string, tone?: 'neutral' | 'ok' | 'err') => void;
}

export class MemoryTabController {
  private readonly desktop: KurisuDesktopBridge | undefined;
  private readonly setFeedback: MemoryTabControllerOptions['setFeedback'];

  // Overview & Toolbar elements
  private readonly vectorBadge = document.getElementById('mem-vector-badge') as HTMLDivElement;
  private readonly vectorBadgeText = document.getElementById(
    'mem-vector-badge-text'
  ) as HTMLSpanElement;
  private readonly totalSummary = document.getElementById('mem-total-summary') as HTMLSpanElement;
  private readonly draftText = document.getElementById('mem-draft-text') as HTMLSpanElement;
  private readonly btnArchiveNow = document.getElementById(
    'btn-mem-archive-now'
  ) as HTMLButtonElement;
  private readonly searchInput = document.getElementById('mem-search-input') as HTMLInputElement;
  private readonly btnExport = document.getElementById('btn-mem-export') as HTMLButtonElement;
  private readonly btnImport = document.getElementById('btn-mem-import') as HTMLButtonElement;
  private readonly btnClearAll = document.getElementById('btn-mem-clear-all') as HTMLButtonElement;
  private readonly fileImport = document.getElementById('file-import-memory') as HTMLInputElement;
  private readonly filterButtons = Array.from(
    document.querySelectorAll<HTMLButtonElement>('.mem-filter-btn')
  );

  // Sections & Lists
  private readonly secProfile = document.getElementById('mem-sec-profile') as HTMLElement;
  private readonly secFacts = document.getElementById('mem-sec-facts') as HTMLElement;
  private readonly secEpisodes = document.getElementById('mem-sec-episodes') as HTMLElement;
  private readonly profileList = document.getElementById('mem-profile-list') as HTMLDivElement;
  private readonly factsList = document.getElementById('mem-facts-list') as HTMLDivElement;
  private readonly episodesList = document.getElementById('mem-episodes-list') as HTMLDivElement;

  // Add inline forms
  private readonly btnAddProfile = document.getElementById(
    'btn-mem-add-profile'
  ) as HTMLButtonElement;
  private readonly addProfileForm = document.getElementById(
    'mem-add-profile-form'
  ) as HTMLDivElement;
  private readonly newProfileKey = document.getElementById(
    'mem-new-profile-key'
  ) as HTMLInputElement;
  private readonly newProfileVal = document.getElementById(
    'mem-new-profile-val'
  ) as HTMLInputElement;
  private readonly newProfileEv = document.getElementById(
    'mem-new-profile-ev'
  ) as HTMLInputElement;
  private readonly btnSaveNewProfile = document.getElementById(
    'btn-mem-save-new-profile'
  ) as HTMLButtonElement;
  private readonly btnCancelNewProfile = document.getElementById(
    'btn-mem-cancel-new-profile'
  ) as HTMLButtonElement;

  private readonly btnAddFact = document.getElementById('btn-mem-add-fact') as HTMLButtonElement;
  private readonly addFactForm = document.getElementById('mem-add-fact-form') as HTMLDivElement;
  private readonly newFactContent = document.getElementById(
    'mem-new-fact-content'
  ) as HTMLTextAreaElement;
  private readonly newFactTopic = document.getElementById(
    'mem-new-fact-topic'
  ) as HTMLSelectElement;
  private readonly btnSaveNewFact = document.getElementById(
    'btn-mem-save-new-fact'
  ) as HTMLButtonElement;
  private readonly btnCancelNewFact = document.getElementById(
    'btn-mem-cancel-new-fact'
  ) as HTMLButtonElement;

  private readonly btnAddEpisode = document.getElementById(
    'btn-mem-add-episode'
  ) as HTMLButtonElement;
  private readonly addEpisodeForm = document.getElementById(
    'mem-add-episode-form'
  ) as HTMLDivElement;
  private readonly newEpisodeSummary = document.getElementById(
    'mem-new-episode-summary'
  ) as HTMLTextAreaElement;
  private readonly newEpisodeImp = document.getElementById(
    'mem-new-episode-imp'
  ) as HTMLInputElement;
  private readonly newEpisodeImpVal = document.getElementById(
    'mem-new-episode-imp-val'
  ) as HTMLSpanElement;
  private readonly btnSaveNewEpisode = document.getElementById(
    'btn-mem-save-new-episode'
  ) as HTMLButtonElement;
  private readonly btnCancelNewEpisode = document.getElementById(
    'btn-mem-cancel-new-episode'
  ) as HTMLButtonElement;

  // State
  private currentView: MemoryListView = { ok: true, facts: [], episodes: [], profile: [] };
  private activeFilter: MemoryFilterCategory = 'all';
  private editingFactId: number | null = null;
  private editingEpisodeId: number | null = null;
  private editingProfileKey: string | null = null;
  private clearAllArmed = false;
  private clearAllResetTimer: number | null = null;
  private searchDebounceTimer: number | null = null;
  private busy = false;

  constructor(options: MemoryTabControllerOptions) {
    this.desktop = options.desktop;
    this.setFeedback = options.setFeedback;
    this.bindEvents();
  }

  private bindEvents(): void {
    // Filter pills
    for (const btn of this.filterButtons) {
      btn.addEventListener('click', () => {
        const next = (btn.dataset.filter || 'all') as MemoryFilterCategory;
        this.activeFilter = next;
        for (const b of this.filterButtons) {
          b.classList.toggle('active', b === btn);
        }
        this.applySectionVisibility();
      });
    }

    // Live search (instant client filter + debounced backend refresh)
    this.searchInput.addEventListener('input', () => {
      this.renderLists();
      if (this.searchDebounceTimer !== null) {
        clearTimeout(this.searchDebounceTimer);
      }
      this.searchDebounceTimer = window.setTimeout(() => {
        this.searchDebounceTimer = null;
        void this.refresh(true);
      }, 280);
    });

    // Archive now
    this.btnArchiveNow.addEventListener('click', async () => {
      if (!this.desktop || this.busy) return;
      this.btnArchiveNow.disabled = true;
      this.btnArchiveNow.textContent = '正在整理入库…';
      try {
        await this.runMutation({ action: 'archive_now' }, '已触发对话草稿整理入库');
      } finally {
        this.btnArchiveNow.disabled = false;
        this.btnArchiveNow.textContent = '立即整理入库';
      }
    });

    // Export JSON backup
    this.btnExport.addEventListener('click', async () => {
      if (!this.desktop) return;
      this.btnExport.disabled = true;
      try {
        const res = await this.desktop.exportMemories();
        if (!res || !res.ok) {
          this.setFeedback(res?.error || '导出记忆备份失败', 'err');
          return;
        }
        const payload = res.bundle ?? res;
        const blob = new Blob([JSON.stringify(payload, null, 2)], {
          type: 'application/json;charset=utf-8'
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        const dateTag = new Date().toISOString().slice(0, 10);
        a.href = url;
        a.download = `kurisu04-memory-backup-${dateTag}.json`;
        a.click();
        URL.revokeObjectURL(url);
        this.setFeedback('已导出记忆备份 JSON 文件。', 'ok');
      } finally {
        this.btnExport.disabled = false;
      }
    });

    // Import JSON backup
    this.btnImport.addEventListener('click', () => {
      this.fileImport.value = '';
      this.fileImport.click();
    });

    this.fileImport.addEventListener('change', async () => {
      const file = this.fileImport.files?.[0];
      if (!file || !this.desktop) return;
      try {
        const text = await file.text();
        const parsed = JSON.parse(text) as Record<string, unknown>;
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          this.setFeedback('导入失败：JSON 格式无效。', 'err');
          return;
        }
        const bundle =
          parsed.bundle && typeof parsed.bundle === 'object' && !Array.isArray(parsed.bundle)
            ? (parsed.bundle as Record<string, unknown>)
            : parsed;
        await this.runMutation(
          { action: 'import_bundle', bundle, merge: true },
          '已合并导入记忆备份并更新向量索引'
        );
      } catch (err) {
        this.setFeedback(
          `导入失败：${err instanceof Error ? err.message : String(err)}`,
          'err'
        );
      }
    });

    // Two-step inline clear all (no window.confirm!)
    this.btnClearAll.addEventListener('click', async () => {
      if (!this.desktop || this.busy) return;
      if (!this.clearAllArmed) {
        this.clearAllArmed = true;
        this.btnClearAll.textContent = '确认彻底清空？3秒内再点一次';
        this.btnClearAll.classList.add('danger-armed');
        if (this.clearAllResetTimer !== null) clearTimeout(this.clearAllResetTimer);
        this.clearAllResetTimer = window.setTimeout(() => {
          this.disarmClearAll();
        }, 3000);
        return;
      }
      this.disarmClearAll();
      await this.runMutation({ action: 'clear_all' }, '已清空全部长期记忆');
    });

    // Add Profile inline form
    this.btnAddProfile.addEventListener('click', () => {
      this.addProfileForm.classList.toggle('hidden');
      if (!this.addProfileForm.classList.contains('hidden')) {
        this.newProfileKey.focus();
      }
    });
    this.btnCancelNewProfile.addEventListener('click', () => {
      this.addProfileForm.classList.add('hidden');
    });
    this.btnSaveNewProfile.addEventListener('click', async () => {
      const key = this.newProfileKey.value.trim();
      const value = this.newProfileVal.value.trim();
      const evidence = this.newProfileEv.value.trim() || '用户手动设定';
      if (!key || !value) {
        this.setFeedback('请填写画像标签名和印象内容。', 'err');
        return;
      }
      const ok = await this.runMutation(
        { action: 'upsert_profile', key, value, evidence },
        `已保存用户画像「${key}」`
      );
      if (ok) {
        this.newProfileKey.value = '';
        this.newProfileVal.value = '';
        this.newProfileEv.value = '';
        this.addProfileForm.classList.add('hidden');
      }
    });

    // Add Fact inline form
    this.btnAddFact.addEventListener('click', () => {
      this.addFactForm.classList.toggle('hidden');
      if (!this.addFactForm.classList.contains('hidden')) {
        this.newFactContent.focus();
      }
    });
    this.btnCancelNewFact.addEventListener('click', () => {
      this.addFactForm.classList.add('hidden');
    });
    this.btnSaveNewFact.addEventListener('click', async () => {
      const content = this.newFactContent.value.trim();
      const topic = (this.newFactTopic.value || 'general') as FactTopic;
      if (!content) {
        this.setFeedback('请输入客观事实内容。', 'err');
        return;
      }
      const ok = await this.runMutation(
        { action: 'add_fact', content, topic },
        '已新增客观事实并建立索引'
      );
      if (ok) {
        this.newFactContent.value = '';
        this.addFactForm.classList.add('hidden');
      }
    });

    // Add Episode inline form
    this.btnAddEpisode.addEventListener('click', () => {
      this.addEpisodeForm.classList.toggle('hidden');
      if (!this.addEpisodeForm.classList.contains('hidden')) {
        this.newEpisodeSummary.focus();
      }
    });
    this.btnCancelNewEpisode.addEventListener('click', () => {
      this.addEpisodeForm.classList.add('hidden');
    });
    this.newEpisodeImp.addEventListener('input', () => {
      this.newEpisodeImpVal.textContent = Number(this.newEpisodeImp.value).toFixed(1);
    });
    this.btnSaveNewEpisode.addEventListener('click', async () => {
      const summary = this.newEpisodeSummary.value.trim();
      const importance = Number(this.newEpisodeImp.value) || 0.6;
      if (!summary) {
        this.setFeedback('请输入情景经历摘要。', 'err');
        return;
      }
      const ok = await this.runMutation(
        { action: 'add_episode', summary, importance },
        '已新增情景经历并建立索引'
      );
      if (ok) {
        this.newEpisodeSummary.value = '';
        this.addEpisodeForm.classList.add('hidden');
      }
    });
  }

  private disarmClearAll(): void {
    this.clearAllArmed = false;
    if (this.clearAllResetTimer !== null) {
      clearTimeout(this.clearAllResetTimer);
      this.clearAllResetTimer = null;
    }
    this.btnClearAll.textContent = '清空全部';
    this.btnClearAll.classList.remove('danger-armed');
  }

  async refresh(silent = false): Promise<void> {
    if (!this.desktop) return;
    const q = this.searchInput.value.trim();
    const view = await this.desktop.getMemories(q || undefined);
    this.renderView(view);
    if (!silent) {
      if (view.ok) {
        this.setFeedback(view.action_detail || '记忆列表已刷新。', 'ok');
      } else {
        this.setFeedback(view.error || '读取记忆库失败', 'err');
      }
    }
  }

  private async runMutation(
    payload: MemoryMutatePayload,
    fallbackSuccessMsg: string
  ): Promise<boolean> {
    if (!this.desktop || this.busy) return false;
    this.busy = true;
    try {
      const view = await this.desktop.mutateMemory(payload);
      if (view && view.ok) {
        this.editingFactId = null;
        this.editingEpisodeId = null;
        this.editingProfileKey = null;
        this.renderView(view);
        this.setFeedback(view.action_detail || fallbackSuccessMsg, 'ok');
        return true;
      }
      this.setFeedback(view?.error || '操作失败，请确认本地核心服务在线。', 'err');
      return false;
    } finally {
      this.busy = false;
    }
  }

  renderView(view: MemoryListView): void {
    if (!view) return;
    if (!view.ok) {
      this.vectorBadge.className = 'memory-badge warn';
      this.vectorBadgeText.textContent = view.error || '暂时无法读取记忆库';
      return;
    }

    this.currentView = {
      ...view,
      facts: Array.isArray(view.facts) ? view.facts : [],
      episodes: Array.isArray(view.episodes) ? view.episodes : [],
      profile: Array.isArray(view.profile) ? view.profile : []
    };

    const stats = this.currentView.stats;
    if (stats) {
      if (stats.memory_active && stats.bge_m3_detected) {
        this.vectorBadge.className = 'memory-badge ok';
        this.vectorBadgeText.textContent = `本地 bge-m3 向量已启用（${stats.embedding_device}）`;
      } else if (stats.memory_active) {
        this.vectorBadge.className = 'memory-badge warn';
        this.vectorBadgeText.textContent = '长期记忆已启用（纯文本 FTS5 检索模式）';
      } else {
        this.vectorBadge.className = 'memory-badge warn';
        this.vectorBadgeText.textContent = '未检测到本机 bge-m3，长期记忆暂为只读/基础模式';
      }
      this.totalSummary.textContent = `事实 ${stats.facts_count} 条 · 情景 ${stats.episodes_count} 条 · 画像 ${stats.profile_count} 条`;
      this.draftText.textContent = formatDraftStatusText(
        stats.buffered_turns,
        stats.batch_trigger_turns,
        stats.idle_trigger_seconds
      );
    } else {
      this.totalSummary.textContent = `事实 ${this.currentView.facts.length} 条 · 情景 ${this.currentView.episodes.length} 条 · 画像 ${this.currentView.profile.length} 条`;
    }

    this.applySectionVisibility();
    this.renderLists();
  }

  private applySectionVisibility(): void {
    this.secProfile.classList.toggle(
      'hidden',
      this.activeFilter !== 'all' && this.activeFilter !== 'profile'
    );
    this.secFacts.classList.toggle(
      'hidden',
      this.activeFilter !== 'all' && this.activeFilter !== 'facts'
    );
    this.secEpisodes.classList.toggle(
      'hidden',
      this.activeFilter !== 'all' && this.activeFilter !== 'episodes'
    );
  }

  private renderLists(): void {
    const filtered = filterMemoryView(this.currentView, this.searchInput.value);
    this.renderProfileList(filtered.profile);
    this.renderFactsList(filtered.facts);
    this.renderEpisodesList(filtered.episodes);
  }

  private renderProfileList(items: MemoryProfileItem[]): void {
    this.profileList.innerHTML = '';
    if (items.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'mem-empty-hint';
      empty.textContent = this.searchInput.value.trim()
        ? '没有匹配的用户画像条目'
        : '暂无核心用户画像，点击右上角「+ 新增画像」可手动设定。';
      this.profileList.appendChild(empty);
      return;
    }

    for (const item of items) {
      const card = document.createElement('div');
      card.className = 'mem-item-card';

      if (this.editingProfileKey === item.key) {
        const keyInput = document.createElement('input');
        keyInput.type = 'text';
        keyInput.className = 'field-input-sm w-170';
        keyInput.value = item.key;
        keyInput.spellcheck = false;

        const valInput = document.createElement('input');
        valInput.type = 'text';
        valInput.className = 'field-input-sm flex-1';
        valInput.value = item.value;
        valInput.spellcheck = false;

        const evInput = document.createElement('input');
        evInput.type = 'text';
        evInput.className = 'field-input-sm flex-1';
        evInput.value = item.evidence;
        evInput.placeholder = '依据（留空默认“用户手动设定”）';
        evInput.spellcheck = false;

        const row1 = document.createElement('div');
        row1.className = 'mem-form-row';
        row1.append(keyInput, valInput);

        const row2 = document.createElement('div');
        row2.className = 'mem-form-row';
        const saveEditBtn = document.createElement('button');
        saveEditBtn.type = 'button';
        saveEditBtn.className = 'mini-action-btn';
        saveEditBtn.textContent = '保存画像';
        saveEditBtn.addEventListener('click', async () => {
          const nextKey = keyInput.value.trim();
          const nextVal = valInput.value.trim();
          if (!nextKey || !nextVal) {
            this.setFeedback('画像标签名和内容不能为空。', 'err');
            return;
          }
          await this.runMutation(
            {
              action: 'upsert_profile',
              key: nextKey,
              value: nextVal,
              evidence: evInput.value.trim() || '用户手动设定',
              old_key: item.key
            },
            `已更新用户画像「${nextKey}」`
          );
        });

        const cancelEditBtn = document.createElement('button');
        cancelEditBtn.type = 'button';
        cancelEditBtn.className = 'ghost-btn-sm';
        cancelEditBtn.textContent = '取消';
        cancelEditBtn.addEventListener('click', () => {
          this.editingProfileKey = null;
          this.renderLists();
        });

        row2.append(evInput, saveEditBtn, cancelEditBtn);
        card.append(row1, row2);
      } else {
        const top = document.createElement('div');
        top.className = 'mem-item-top';

        const main = document.createElement('div');
        main.className = 'mem-item-main';

        const badges = document.createElement('div');
        badges.className = 'mem-item-badges';
        const keyBadge = document.createElement('span');
        keyBadge.className = 'mem-profile-key';
        keyBadge.textContent = item.key;
        badges.appendChild(keyBadge);

        const body = document.createElement('div');
        body.className = 'mem-item-body';
        body.textContent = item.value;

        const meta = document.createElement('div');
        meta.className = 'mem-item-meta';
        meta.textContent = `依据：${item.evidence || '用户手动设定'} · 更新于 ${formatUnixTimestamp(item.updated_ts)}`;

        main.append(badges, body, meta);

        const actions = document.createElement('div');
        actions.className = 'mem-item-actions';

        const editBtn = document.createElement('button');
        editBtn.type = 'button';
        editBtn.className = 'mem-act-btn';
        editBtn.textContent = '编辑';
        editBtn.addEventListener('click', () => {
          this.editingProfileKey = item.key;
          this.renderLists();
        });

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'mem-act-btn danger';
        delBtn.textContent = '删除';
        delBtn.addEventListener('click', async () => {
          await this.runMutation(
            { action: 'delete_profile', key: item.key },
            `已删除用户画像「${item.key}」`
          );
        });

        actions.append(editBtn, delBtn);
        top.append(main, actions);
        card.appendChild(top);
      }

      this.profileList.appendChild(card);
    }
  }

  private renderFactsList(items: MemoryFactItem[]): void {
    this.factsList.innerHTML = '';
    if (items.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'mem-empty-hint';
      empty.textContent = this.searchInput.value.trim()
        ? '没有匹配的客观事实记忆'
        : '暂无客观事实记忆，聊天归档或点击右上角「+ 手动新增事实」后会显示在这里。';
      this.factsList.appendChild(empty);
      return;
    }

    for (const item of items) {
      const card = document.createElement('div');
      card.className = `mem-item-card${item.frozen ? ' frozen' : ''}`;

      if (this.editingFactId === item.id) {
        const textarea = document.createElement('textarea');
        textarea.className = 'field-textarea';
        textarea.rows = 2;
        textarea.value = item.content;
        textarea.spellcheck = false;

        const topicSelect = document.createElement('select');
        topicSelect.className = 'field-select mem-topic-select';
        const topics: FactTopic[] = ['project', 'preference', 'habit', 'general'];
        for (const t of topics) {
          const opt = document.createElement('option');
          opt.value = t;
          opt.textContent = `${FACT_TOPIC_LABELS[t]} (${t})`;
          if (t === item.topic) opt.selected = true;
          topicSelect.appendChild(opt);
        }

        const saveEditBtn = document.createElement('button');
        saveEditBtn.type = 'button';
        saveEditBtn.className = 'mini-action-btn';
        saveEditBtn.textContent = '保存并重算向量';
        saveEditBtn.addEventListener('click', async () => {
          const nextContent = textarea.value.trim();
          if (!nextContent) {
            this.setFeedback('事实内容不能为空。', 'err');
            return;
          }
          await this.runMutation(
            {
              action: 'update_fact',
              id: item.id,
              content: nextContent,
              topic: (topicSelect.value || 'general') as FactTopic
            },
            '已修正客观事实并重算向量索引'
          );
        });

        const cancelEditBtn = document.createElement('button');
        cancelEditBtn.type = 'button';
        cancelEditBtn.className = 'ghost-btn-sm';
        cancelEditBtn.textContent = '取消';
        cancelEditBtn.addEventListener('click', () => {
          this.editingFactId = null;
          this.renderLists();
        });

        const row = document.createElement('div');
        row.className = 'mem-form-row';
        const spacer = document.createElement('span');
        spacer.className = 'flex-1';
        row.append(topicSelect, spacer, saveEditBtn, cancelEditBtn);
        card.append(textarea, row);
      } else {
        const top = document.createElement('div');
        top.className = 'mem-item-top';

        const main = document.createElement('div');
        main.className = 'mem-item-main';

        const badges = document.createElement('div');
        badges.className = 'mem-item-badges';

        const topicPill = document.createElement('span');
        topicPill.className = `mem-topic-pill topic-${item.topic}`;
        topicPill.textContent = FACT_TOPIC_LABELS[item.topic] || item.topic;
        badges.appendChild(topicPill);

        if (item.frozen) {
          const frozenPill = document.createElement('span');
          frozenPill.className = 'mem-frozen-pill';
          frozenPill.textContent = '冬眠中';
          badges.appendChild(frozenPill);
        }

        const body = document.createElement('div');
        body.className = 'mem-item-body';
        body.textContent = item.content;

        const retPct = formatRetentionPercent(item.retention);
        const vecLabel = item.has_vector ? '1024维向量已就绪' : '纯文本';
        const meta = document.createElement('div');
        meta.className = 'mem-item-meta';
        meta.textContent = `记忆保留度 ${retPct}% · 强化 ${item.reinforce_count} 次 · ${vecLabel} · ${formatUnixTimestamp(item.last_reinforced_ts || item.created_ts)}`;

        main.append(badges, body, meta);

        const actions = document.createElement('div');
        actions.className = 'mem-item-actions';

        const editBtn = document.createElement('button');
        editBtn.type = 'button';
        editBtn.className = 'mem-act-btn';
        editBtn.textContent = '编辑';
        editBtn.addEventListener('click', () => {
          this.editingFactId = item.id;
          this.renderLists();
        });
        actions.appendChild(editBtn);

        if (shouldShowWakeButton(item.frozen, item.retention)) {
          const wakeBtn = document.createElement('button');
          wakeBtn.type = 'button';
          wakeBtn.className = 'mem-act-btn wake';
          wakeBtn.textContent = '唤醒加固';
          wakeBtn.addEventListener('click', async () => {
            await this.runMutation(
              { action: 'wake_fact', id: item.id },
              '已唤醒并加固该条事实记忆'
            );
          });
          actions.appendChild(wakeBtn);
        }

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'mem-act-btn danger';
        delBtn.textContent = '删除';
        delBtn.addEventListener('click', async () => {
          await this.runMutation(
            { action: 'delete_fact', id: item.id },
            '已删除该条客观事实记忆'
          );
        });
        actions.appendChild(delBtn);

        top.append(main, actions);
        card.appendChild(top);
      }

      this.factsList.appendChild(card);
    }
  }

  private renderEpisodesList(items: MemoryEpisodeItem[]): void {
    this.episodesList.innerHTML = '';
    if (items.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'mem-empty-hint';
      empty.textContent = this.searchInput.value.trim()
        ? '没有匹配的情景经历记忆'
        : '暂无近期情景经历，对话自动归档或手动新增后会显示在这里。';
      this.episodesList.appendChild(empty);
      return;
    }

    for (const item of items) {
      const card = document.createElement('div');
      card.className = `mem-item-card${item.frozen ? ' frozen' : ''}`;

      if (this.editingEpisodeId === item.id) {
        const textarea = document.createElement('textarea');
        textarea.className = 'field-textarea';
        textarea.rows = 2;
        textarea.value = item.summary;
        textarea.spellcheck = false;

        const impWrap = document.createElement('label');
        impWrap.className = 'mem-importance-wrap';
        const impText = document.createElement('span');
        impText.textContent = '重要度';
        const impRange = document.createElement('input');
        impRange.type = 'range';
        impRange.min = '0.1';
        impRange.max = '1.0';
        impRange.step = '0.1';
        impRange.value = String(Math.max(0.1, Math.min(1.0, Number(item.importance.toFixed(1)))));
        const impVal = document.createElement('span');
        impVal.className = 'mem-imp-val';
        impVal.textContent = Number(impRange.value).toFixed(1);
        impRange.addEventListener('input', () => {
          impVal.textContent = Number(impRange.value).toFixed(1);
        });
        impWrap.append(impText, impRange, impVal);

        const saveEditBtn = document.createElement('button');
        saveEditBtn.type = 'button';
        saveEditBtn.className = 'mini-action-btn';
        saveEditBtn.textContent = '保存并重算向量';
        saveEditBtn.addEventListener('click', async () => {
          const nextSummary = textarea.value.trim();
          if (!nextSummary) {
            this.setFeedback('经历摘要不能为空。', 'err');
            return;
          }
          await this.runMutation(
            {
              action: 'update_episode',
              id: item.id,
              summary: nextSummary,
              importance: Number(impRange.value) || 0.6
            },
            '已更新情景经历并重算向量索引'
          );
        });

        const cancelEditBtn = document.createElement('button');
        cancelEditBtn.type = 'button';
        cancelEditBtn.className = 'ghost-btn-sm';
        cancelEditBtn.textContent = '取消';
        cancelEditBtn.addEventListener('click', () => {
          this.editingEpisodeId = null;
          this.renderLists();
        });

        const row = document.createElement('div');
        row.className = 'mem-form-row';
        const spacer = document.createElement('span');
        spacer.className = 'flex-1';
        row.append(impWrap, spacer, saveEditBtn, cancelEditBtn);
        card.append(textarea, row);
      } else {
        const top = document.createElement('div');
        top.className = 'mem-item-top';

        const main = document.createElement('div');
        main.className = 'mem-item-main';

        if (item.frozen) {
          const badges = document.createElement('div');
          badges.className = 'mem-item-badges';
          const frozenPill = document.createElement('span');
          frozenPill.className = 'mem-frozen-pill';
          frozenPill.textContent = '冬眠中';
          badges.appendChild(frozenPill);
          main.appendChild(badges);
        }

        const body = document.createElement('div');
        body.className = 'mem-item-body';
        body.textContent = item.summary;

        const retPct = formatRetentionPercent(item.retention);
        const vecLabel = item.has_vector ? '1024维向量已就绪' : '纯文本';
        const meta = document.createElement('div');
        meta.className = 'mem-item-meta';
        meta.textContent = `重要度 ${item.importance.toFixed(1)} · 记忆保留度 ${retPct}% · ${vecLabel} · ${formatUnixTimestamp(item.last_reinforced_ts || item.created_ts)}`;

        main.append(body, meta);

        const actions = document.createElement('div');
        actions.className = 'mem-item-actions';

        const editBtn = document.createElement('button');
        editBtn.type = 'button';
        editBtn.className = 'mem-act-btn';
        editBtn.textContent = '编辑';
        editBtn.addEventListener('click', () => {
          this.editingEpisodeId = item.id;
          this.renderLists();
        });
        actions.appendChild(editBtn);

        if (shouldShowWakeButton(item.frozen, item.retention)) {
          const wakeBtn = document.createElement('button');
          wakeBtn.type = 'button';
          wakeBtn.className = 'mem-act-btn wake';
          wakeBtn.textContent = '唤醒加固';
          wakeBtn.addEventListener('click', async () => {
            await this.runMutation(
              { action: 'wake_episode', id: item.id },
              '已唤醒并加固该条情景经历'
            );
          });
          actions.appendChild(wakeBtn);
        }

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'mem-act-btn danger';
        delBtn.textContent = '删除';
        delBtn.addEventListener('click', async () => {
          await this.runMutation(
            { action: 'delete_episode', id: item.id },
            '已删除该条情景经历'
          );
        });
        actions.appendChild(delBtn);

        top.append(main, actions);
        card.appendChild(top);
      }

      this.episodesList.appendChild(card);
    }
  }
}
