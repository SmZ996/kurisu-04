import type {
  KurisuDesktopBridge,
  SearchProviderOption,
  ToolsSettingsData,
  ToolsSettingsView
} from '../../shared/ipc';

export function normalizeSearchProvider(raw: unknown): SearchProviderOption {
  if (raw === 'tavily' || raw === 'bocha' || raw === 'duckduckgo') {
    return raw;
  }
  return 'duckduckgo';
}

export function normalizeDirectoryEntry(raw: string): string {
  const trimmed = raw.trim().replace(/^["']+|["']+$/g, '').trim();
  if (!trimmed) return '';
  // Preserve drive roots like C:\ or /, strip redundant trailing slashes elsewhere
  if (/^[a-zA-Z]:[\\/]?$/.test(trimmed)) {
    return `${trimmed[0].toUpperCase()}:\\`;
  }
  if (trimmed === '/') return '/';
  return trimmed.replace(/[\\/]+$/, '');
}

export function normalizeAllowedDirs(dirs: readonly string[]): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const item of dirs) {
    if (typeof item !== 'string') continue;
    const normalized = normalizeDirectoryEntry(item);
    if (!normalized) continue;
    const key = normalized.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(normalized);
  }
  return result;
}

export function addAllowedDir(dirs: readonly string[], candidate: string): {
  dirs: string[];
  added: boolean;
  reason?: string;
} {
  const normalized = normalizeDirectoryEntry(candidate);
  if (!normalized) {
    return { dirs: normalizeAllowedDirs(dirs), added: false, reason: '请输入有效的目录路径' };
  }
  const existing = normalizeAllowedDirs(dirs);
  const key = normalized.toLowerCase();
  if (existing.some((d) => d.toLowerCase() === key)) {
    return { dirs: existing, added: false, reason: '该目录已在白名单中' };
  }
  return { dirs: [...existing, normalized], added: true };
}

export function removeAllowedDir(dirs: readonly string[], target: string): string[] {
  const normalizedTarget = normalizeDirectoryEntry(target).toLowerCase();
  return normalizeAllowedDirs(dirs).filter((d) => d.toLowerCase() !== normalizedTarget);
}

export interface ToolsTabOptions {
  desktop?: KurisuDesktopBridge;
  setFeedback: (msg: string, tone?: 'neutral' | 'ok' | 'err') => void;
}

export class ToolsTabController {
  private readonly desktop?: KurisuDesktopBridge;
  private readonly setFeedback: ToolsTabOptions['setFeedback'];

  private readonly statusBadge: HTMLDivElement;
  private readonly statusText: HTMLSpanElement;

  private readonly webSearchEnabled: HTMLInputElement;
  private readonly searchProvider: HTMLSelectElement;
  private readonly tavilyPanel: HTMLDivElement;
  private readonly tavilyKeyHint: HTMLSpanElement;
  private readonly tavilyKeyInput: HTMLInputElement;
  private readonly btnToggleTavilyKey: HTMLButtonElement;
  private readonly btnClearTavilyKey: HTMLButtonElement;

  private readonly bochaPanel: HTMLDivElement;
  private readonly bochaKeyHint: HTMLSpanElement;
  private readonly bochaKeyInput: HTMLInputElement;
  private readonly btnToggleBochaKey: HTMLButtonElement;
  private readonly btnClearBochaKey: HTMLButtonElement;

  private readonly proxyUrlInput: HTMLInputElement;

  private readonly requireConfirmWrites: HTMLInputElement;
  private readonly notesOutputDirInput: HTMLInputElement;
  private readonly btnOpenNotesDir: HTMLButtonElement | null;
  private readonly dirInput: HTMLInputElement;
  private readonly btnAddDir: HTMLButtonElement;
  private readonly dirListEl: HTMLDivElement;

  private allowedDirs: string[] = [];
  private tavilyKeyConfigured = false;
  private bochaKeyConfigured = false;
  private clearTavilyKey = false;
  private clearBochaKey = false;

  constructor(options: ToolsTabOptions) {
    this.desktop = options.desktop;
    this.setFeedback = options.setFeedback;

    this.statusBadge = document.getElementById('tools-status-badge') as HTMLDivElement;
    this.statusText = document.getElementById('tools-status-text') as HTMLSpanElement;

    this.webSearchEnabled = document.getElementById('tools-web-search-enabled') as HTMLInputElement;
    this.searchProvider = document.getElementById('tools-search-provider') as HTMLSelectElement;

    this.tavilyPanel = document.getElementById('tools-tavily-panel') as HTMLDivElement;
    this.tavilyKeyHint = document.getElementById('tools-tavily-key-hint') as HTMLSpanElement;
    this.tavilyKeyInput = document.getElementById('tools-tavily-key') as HTMLInputElement;
    this.btnToggleTavilyKey = document.getElementById(
      'btn-tools-toggle-tavily-key'
    ) as HTMLButtonElement;
    this.btnClearTavilyKey = document.getElementById(
      'btn-tools-clear-tavily-key'
    ) as HTMLButtonElement;

    this.bochaPanel = document.getElementById('tools-bocha-panel') as HTMLDivElement;
    this.bochaKeyHint = document.getElementById('tools-bocha-key-hint') as HTMLSpanElement;
    this.bochaKeyInput = document.getElementById('tools-bocha-key') as HTMLInputElement;
    this.btnToggleBochaKey = document.getElementById(
      'btn-tools-toggle-bocha-key'
    ) as HTMLButtonElement;
    this.btnClearBochaKey = document.getElementById(
      'btn-tools-clear-bocha-key'
    ) as HTMLButtonElement;

    this.proxyUrlInput = document.getElementById('tools-proxy-url') as HTMLInputElement;

    this.requireConfirmWrites = document.getElementById(
      'tools-require-confirm-writes'
    ) as HTMLInputElement;
    this.notesOutputDirInput = document.getElementById('tools-notes-output-dir') as HTMLInputElement;
    this.btnOpenNotesDir = document.getElementById(
      'btn-tools-open-notes-dir'
    ) as HTMLButtonElement | null;
    this.dirInput = document.getElementById('tools-new-dir-input') as HTMLInputElement;
    this.btnAddDir = document.getElementById('btn-tools-add-dir') as HTMLButtonElement;
    this.dirListEl = document.getElementById('tools-allowed-dirs-list') as HTMLDivElement;

    this.bindEvents();
    this.syncProviderPanels();
    this.renderAllowedDirs();
  }

  private bindEvents(): void {
    this.webSearchEnabled.addEventListener('change', () => {
      this.syncStatusBanner();
    });

    this.searchProvider.addEventListener('change', () => {
      this.syncProviderPanels();
      this.syncStatusBanner();
    });

    this.requireConfirmWrites.addEventListener('change', () => {
      this.syncStatusBanner();
    });

    this.btnToggleTavilyKey.addEventListener('click', () => {
      const nextType = this.tavilyKeyInput.type === 'password' ? 'text' : 'password';
      this.tavilyKeyInput.type = nextType;
      this.btnToggleTavilyKey.textContent = nextType === 'text' ? '隐藏' : '显示';
    });

    this.btnClearTavilyKey.addEventListener('click', () => {
      this.tavilyKeyInput.value = '';
      this.clearTavilyKey = true;
      this.tavilyKeyConfigured = false;
      this.syncKeyHints();
      this.setFeedback('已标记清空 Tavily API Key，点击底部保存后生效。');
    });

    this.tavilyKeyInput.addEventListener('input', () => {
      if (this.tavilyKeyInput.value.trim()) {
        this.clearTavilyKey = false;
      }
      this.syncKeyHints();
    });

    this.btnToggleBochaKey.addEventListener('click', () => {
      const nextType = this.bochaKeyInput.type === 'password' ? 'text' : 'password';
      this.bochaKeyInput.type = nextType;
      this.btnToggleBochaKey.textContent = nextType === 'text' ? '隐藏' : '显示';
    });

    this.btnClearBochaKey.addEventListener('click', () => {
      this.bochaKeyInput.value = '';
      this.clearBochaKey = true;
      this.bochaKeyConfigured = false;
      this.syncKeyHints();
      this.setFeedback('已标记清空博查 API Key，点击底部保存后生效。');
    });

    this.bochaKeyInput.addEventListener('input', () => {
      if (this.bochaKeyInput.value.trim()) {
        this.clearBochaKey = false;
      }
      this.syncKeyHints();
    });

    const handleAddDir = (): void => {
      const res = addAllowedDir(this.allowedDirs, this.dirInput.value);
      if (!res.added) {
        this.setFeedback(res.reason || '目录路径无效', 'err');
        return;
      }
      this.allowedDirs = res.dirs;
      this.dirInput.value = '';
      this.renderAllowedDirs();
      this.syncStatusBanner();
      this.setFeedback('已加入允许整理白名单，点击底部保存后生效。', 'ok');
    };

    this.btnAddDir.addEventListener('click', handleAddDir);
    this.dirInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        handleAddDir();
      }
    });

    this.btnOpenNotesDir?.addEventListener('click', () => {
      void this.openDirectoryInExplorer(this.notesOutputDirInput.value.trim() || 'data/notes');
    });
  }

  private async openDirectoryInExplorer(targetDir: string): Promise<void> {
    if (!this.desktop?.openToolsFolder) {
      this.setFeedback('当前运行环境不支持直接打开资源管理器', 'err');
      return;
    }
    const res = await this.desktop.openToolsFolder(targetDir);
    if (res.ok) {
      this.setFeedback(`已在资源管理器打开：${res.path || targetDir}`, 'ok');
    } else {
      this.setFeedback(res.error || '打开文件夹失败', 'err');
    }
  }

  async refresh(silent = false): Promise<void> {
    if (!this.desktop) return;
    const view = await this.desktop.getToolsSettings();
    this.renderView(view, silent);
  }

  renderView(view: ToolsSettingsView, silent = false): void {
    if (!view) return;
    if (view.ok === false && view.error && !silent) {
      this.setFeedback(view.error, 'err');
    }

    this.webSearchEnabled.checked = view.web_search_enabled !== false;
    this.searchProvider.value = normalizeSearchProvider(view.search_provider);

    this.tavilyKeyConfigured = Boolean(view.tavily_api_key_configured);
    this.bochaKeyConfigured = Boolean(view.bocha_api_key_configured);
    this.clearTavilyKey = false;
    this.clearBochaKey = false;
    this.tavilyKeyInput.value = '';
    this.bochaKeyInput.value = '';

    this.proxyUrlInput.value = view.proxy_url || '';
    this.notesOutputDirInput.value = view.notes_output_dir || 'data/notes';
    this.requireConfirmWrites.checked = view.require_confirm_for_writes !== false;
    this.allowedDirs = normalizeAllowedDirs(view.allowed_organize_dirs || []);

    this.syncProviderPanels();
    this.syncKeyHints();
    this.renderAllowedDirs();
    this.syncStatusBanner();
  }

  collectPayload(): Partial<ToolsSettingsData> {
    const provider = normalizeSearchProvider(this.searchProvider.value);
    const tavilyKey = this.tavilyKeyInput.value.trim();
    const bochaKey = this.bochaKeyInput.value.trim();
    const notesDir = this.notesOutputDirInput.value.trim() || 'data/notes';

    return {
      web_search_enabled: this.webSearchEnabled.checked,
      search_provider: provider,
      tavily_api_key: tavilyKey,
      clear_tavily_api_key: this.clearTavilyKey && !tavilyKey,
      bocha_api_key: bochaKey,
      clear_bocha_api_key: this.clearBochaKey && !bochaKey,
      proxy_url: this.proxyUrlInput.value.trim(),
      notes_output_dir: notesDir,
      allowed_organize_dirs: normalizeAllowedDirs(this.allowedDirs),
      require_confirm_for_writes: this.requireConfirmWrites.checked
    };
  }

  private syncProviderPanels(): void {
    const provider = normalizeSearchProvider(this.searchProvider.value);
    this.tavilyPanel.classList.toggle('hidden', provider !== 'tavily');
    this.bochaPanel.classList.toggle('hidden', provider !== 'bocha');
  }

  private syncKeyHints(): void {
    if (this.tavilyKeyInput.value.trim()) {
      this.tavilyKeyHint.textContent = '待保存新密钥';
    } else if (this.clearTavilyKey) {
      this.tavilyKeyHint.textContent = '保存后将清空';
    } else {
      this.tavilyKeyHint.textContent = this.tavilyKeyConfigured ? '已保存（脱敏保护）' : '未配置';
    }

    if (this.bochaKeyInput.value.trim()) {
      this.bochaKeyHint.textContent = '待保存新密钥';
    } else if (this.clearBochaKey) {
      this.bochaKeyHint.textContent = '保存后将清空';
    } else {
      this.bochaKeyHint.textContent = this.bochaKeyConfigured ? '已保存（脱敏保护）' : '未配置';
    }
  }

  private syncStatusBanner(): void {
    const provider = normalizeSearchProvider(this.searchProvider.value);
    const providerName =
      provider === 'tavily'
        ? 'Tavily AI 搜索'
        : provider === 'bocha'
          ? '博查 Bocha 中文搜索'
          : 'DuckDuckGo 免密钥直连';
    const searchDesc = this.webSearchEnabled.checked
      ? `联网搜索已开启（${providerName}）`
      : '联网搜索已关闭';
    const guardDesc = this.requireConfirmWrites.checked
      ? '写文件前弹出 [F8/F9] 审批'
      : '写文件免确认（注意安全）';
    const dirDesc =
      this.allowedDirs.length > 0
        ? `仅限白名单 ${this.allowedDirs.length} 个目录可整理`
        : '未限定整理白名单（禁区外文件夹可经审批整理）';

    this.statusText.textContent = `${searchDesc} · ${guardDesc} · ${dirDesc}`;
    this.statusBadge.classList.toggle(
      'ready',
      this.webSearchEnabled.checked && this.requireConfirmWrites.checked
    );
  }

  private renderAllowedDirs(): void {
    while (this.dirListEl.firstChild) {
      this.dirListEl.removeChild(this.dirListEl.firstChild);
    }

    if (this.allowedDirs.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'tools-dir-empty';
      empty.textContent =
        '当前未限定目录白名单（默认允许整理系统保护区与本工程以外的普通文件夹，且每次移动前必经 [F8/F9] 批准；添加目录后将仅限白名单内操作）。';
      this.dirListEl.appendChild(empty);
      return;
    }

    for (const dir of this.allowedDirs) {
      const row = document.createElement('div');
      row.className = 'tools-dir-row';

      const pathEl = document.createElement('span');
      pathEl.className = 'tools-dir-path';
      pathEl.textContent = dir;
      pathEl.title = dir;

      const actionsWrap = document.createElement('div');
      actionsWrap.style.display = 'inline-flex';
      actionsWrap.style.gap = '6px';

      const openBtn = document.createElement('button');
      openBtn.type = 'button';
      openBtn.className = 'mem-act-btn';
      openBtn.textContent = '打开';
      openBtn.addEventListener('click', () => {
        void this.openDirectoryInExplorer(dir);
      });

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'mem-act-btn danger';
      delBtn.textContent = '移除';
      delBtn.addEventListener('click', () => {
        this.allowedDirs = removeAllowedDir(this.allowedDirs, dir);
        this.renderAllowedDirs();
        this.syncStatusBanner();
        this.setFeedback('已从白名单移除该目录，点击底部保存后生效。');
      });

      actionsWrap.append(openBtn, delBtn);
      row.append(pathEl, actionsWrap);
      this.dirListEl.appendChild(row);
    }
  }
}
