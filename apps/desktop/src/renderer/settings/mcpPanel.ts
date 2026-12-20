import type {
  KurisuDesktopBridge,
  McpServerSaveItem,
  McpServerView,
  McpSettingsSavePayload,
  McpSettingsView,
  McpToolInfo,
  McpTransport
} from '../../shared/ipc';

export interface McpServerDraft {
  id: string;
  name: string;
  enabled: boolean;
  transport: McpTransport;
  command: string;
  args: string[];
  envKeys: string[];
  pendingEnv: Record<string, string>;
  clearEnvKeys: string[];
  url: string;
  headerKeys: string[];
  pendingHeaders: Record<string, string>;
  clearHeaderKeys: string[];
  requireConfirm: boolean;
  timeoutSec: number;
  status: 'connected' | 'disconnected' | 'error';
  lastError: string;
  tools: McpToolInfo[];
}

export interface McpJsonImportResult {
  ok: boolean;
  servers: McpServerDraft[];
  warnings: string[];
  error?: string;
}

export function sanitizeMcpServerId(raw: string, fallbackIndex = 1): string {
  const cleaned = raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '');
  return cleaned || `mcp_server_${fallbackIndex}`;
}

export function splitArgsString(raw: string): string[] {
  const trimmed = raw.trim();
  if (!trimmed) return [];
  const result: string[] = [];
  let current = '';
  let quote: '"' | "'" | null = null;
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i];
    if (quote) {
      if (ch === quote) {
        quote = null;
      } else {
        current += ch;
      }
    } else if (ch === '"' || ch === "'") {
      quote = ch;
    } else if (/\s/.test(ch)) {
      if (current) {
        result.push(current);
        current = '';
      }
    } else {
      current += ch;
    }
  }
  if (current) result.push(current);
  return result;
}

export function formatArgsString(args: readonly string[]): string {
  return args
    .map((a) => (/\s/.test(a) ? `"${a.replace(/"/g, '\\"')}"` : a))
    .join(' ');
}

function toStringRecord(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out;
  for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
    const key = k.trim();
    if (!key) continue;
    if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') {
      out[key] = String(v);
    }
  }
  return out;
}

/**
 * Parses standard Claude Desktop / Cursor `{"mcpServers": {...}}` JSON
 * (or bare map / array format) into editable McpServerDraft cards.
 */
export function parseMcpServersJson(rawJson: string): McpJsonImportResult {
  const trimmed = (rawJson || '').trim();
  if (!trimmed) {
    return { ok: false, servers: [], warnings: [], error: '请先粘贴 mcpServers JSON 内容。' };
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch (err) {
    return {
      ok: false,
      servers: [],
      warnings: [],
      error: `JSON 格式解析失败：${err instanceof Error ? err.message : String(err)}`
    };
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return {
      ok: false,
      servers: [],
      warnings: [],
      error: '顶层必须是 JSON 对象（例如 {"mcpServers": { ... }}）。'
    };
  }

  const root = parsed as Record<string, unknown>;
  const mapSource: Record<string, unknown> =
    root.mcpServers && typeof root.mcpServers === 'object' && !Array.isArray(root.mcpServers)
      ? (root.mcpServers as Record<string, unknown>)
      : root;

  const servers: McpServerDraft[] = [];
  const warnings: string[] = [];
  let idx = 1;

  for (const [rawName, rawCfg] of Object.entries(mapSource)) {
    if (!rawCfg || typeof rawCfg !== 'object' || Array.isArray(rawCfg)) {
      warnings.push(`已跳过无效条目「${rawName}」`);
      continue;
    }
    const cfg = rawCfg as Record<string, unknown>;
    const urlCandidate =
      typeof cfg.url === 'string'
        ? cfg.url.trim()
        : typeof cfg.serverUrl === 'string'
          ? cfg.serverUrl.trim()
          : typeof cfg.httpUrl === 'string'
            ? cfg.httpUrl.trim()
            : '';
    const commandCandidate = typeof cfg.command === 'string' ? cfg.command.trim() : '';
    const transport: McpTransport =
      cfg.transport === 'http' || (!commandCandidate && Boolean(urlCandidate)) ? 'http' : 'stdio';

    if (transport === 'stdio' && !commandCandidate) {
      warnings.push(`条目「${rawName}」缺少 command 或 url，已跳过`);
      continue;
    }
    if (transport === 'http' && !urlCandidate) {
      warnings.push(`条目「${rawName}」缺少有效 url，已跳过`);
      continue;
    }

    const args = Array.isArray(cfg.args)
      ? cfg.args.map((x) => String(x)).filter((x) => x.length > 0)
      : typeof cfg.args === 'string'
        ? splitArgsString(cfg.args)
        : [];
    const env = toStringRecord(cfg.env);
    const headers = toStringRecord(cfg.headers);
    const timeoutRaw = Number(cfg.timeout_sec ?? cfg.timeout);
    const timeoutSec =
      Number.isFinite(timeoutRaw) && timeoutRaw >= 3 && timeoutRaw <= 300
        ? Math.floor(timeoutRaw)
        : 30;

    servers.push({
      id: sanitizeMcpServerId(rawName, idx),
      name: typeof cfg.name === 'string' && cfg.name.trim() ? cfg.name.trim() : rawName.trim(),
      enabled: cfg.disabled === true ? false : cfg.enabled !== false,
      transport,
      command: transport === 'stdio' ? commandCandidate : '',
      args: transport === 'stdio' ? args : [],
      envKeys: [],
      pendingEnv: env,
      clearEnvKeys: [],
      url: transport === 'http' ? urlCandidate : '',
      headerKeys: [],
      pendingHeaders: headers,
      clearHeaderKeys: [],
      requireConfirm: cfg.require_confirm !== false,
      timeoutSec,
      status: 'disconnected',
      lastError: '',
      tools: []
    });
    idx += 1;
  }

  if (servers.length === 0) {
    return {
      ok: false,
      servers: [],
      warnings,
      error: warnings[0] || '未识别到有效的 MCP 服务定义（需包含 command 或 url）。'
    };
  }

  return { ok: true, servers, warnings };
}

function viewToDraft(view: McpServerView): McpServerDraft {
  return {
    id: view.id,
    name: view.name || view.id,
    enabled: Boolean(view.enabled),
    transport: view.transport === 'http' ? 'http' : 'stdio',
    command: view.command || '',
    args: Array.isArray(view.args) ? [...view.args] : [],
    envKeys: Array.isArray(view.env_keys) ? [...view.env_keys] : [],
    pendingEnv: {},
    clearEnvKeys: [],
    url: view.url || '',
    headerKeys: Array.isArray(view.header_keys) ? [...view.header_keys] : [],
    pendingHeaders: {},
    clearHeaderKeys: [],
    requireConfirm: view.require_confirm !== false,
    timeoutSec: Number.isFinite(view.timeout_sec) ? view.timeout_sec : 30,
    status: view.status || 'disconnected',
    lastError: view.last_error || '',
    tools: Array.isArray(view.tools) ? [...view.tools] : []
  };
}

function draftToSaveItem(draft: McpServerDraft, index: number): McpServerSaveItem {
  const item: McpServerSaveItem = {
    id: sanitizeMcpServerId(draft.id || draft.name, index + 1),
    name: draft.name.trim() || draft.id.trim() || `MCP 服务 ${index + 1}`,
    enabled: draft.enabled,
    transport: draft.transport,
    command: draft.transport === 'stdio' ? draft.command.trim() : '',
    args: draft.transport === 'stdio' ? draft.args : [],
    url: draft.transport === 'http' ? draft.url.trim() : '',
    require_confirm: draft.requireConfirm,
    timeout_sec: Math.max(3, Math.min(300, Math.floor(draft.timeoutSec || 30)))
  };
  if (Object.keys(draft.pendingEnv).length > 0) {
    item.env = { ...draft.pendingEnv };
  }
  if (draft.clearEnvKeys.length > 0) {
    item.clear_env_keys = [...draft.clearEnvKeys];
  }
  if (Object.keys(draft.pendingHeaders).length > 0) {
    item.headers = { ...draft.pendingHeaders };
  }
  if (draft.clearHeaderKeys.length > 0) {
    item.clear_header_keys = [...draft.clearHeaderKeys];
  }
  return item;
}

export interface McpPanelOptions {
  desktop?: KurisuDesktopBridge;
  setFeedback: (msg: string, tone?: 'neutral' | 'ok' | 'err') => void;
}

export class McpPanelController {
  private readonly desktop?: KurisuDesktopBridge;
  private readonly setFeedback: McpPanelOptions['setFeedback'];

  private readonly enabledInput: HTMLInputElement;
  private readonly summaryBadge: HTMLSpanElement;
  private readonly importTextarea: HTMLTextAreaElement;
  private readonly btnImportJson: HTMLButtonElement;
  private readonly btnAddServer: HTMLButtonElement;
  private readonly serverListEl: HTMLDivElement;

  private servers: McpServerDraft[] = [];

  constructor(options: McpPanelOptions) {
    this.desktop = options.desktop;
    this.setFeedback = options.setFeedback;

    this.enabledInput = document.getElementById('mcp-enabled') as HTMLInputElement;
    this.summaryBadge = document.getElementById('mcp-summary-badge') as HTMLSpanElement;
    this.importTextarea = document.getElementById('mcp-import-json') as HTMLTextAreaElement;
    this.btnImportJson = document.getElementById('btn-mcp-import-json') as HTMLButtonElement;
    this.btnAddServer = document.getElementById('btn-mcp-add-server') as HTMLButtonElement;
    this.serverListEl = document.getElementById('mcp-servers-list') as HTMLDivElement;

    this.bindEvents();
    this.renderServers();
  }

  private bindEvents(): void {
    this.enabledInput.addEventListener('change', () => {
      this.syncSummary();
    });

    this.btnImportJson.addEventListener('click', () => {
      const parsed = parseMcpServersJson(this.importTextarea.value);
      if (!parsed.ok) {
        this.setFeedback(parsed.error || '导入 JSON 失败', 'err');
        return;
      }
      for (const incoming of parsed.servers) {
        const existingIdx = this.servers.findIndex((s) => s.id === incoming.id);
        if (existingIdx >= 0) {
          this.servers[existingIdx] = incoming;
        } else {
          this.servers.push(incoming);
        }
      }
      this.enabledInput.checked = true;
      this.importTextarea.value = '';
      this.renderServers();
      const warnText = parsed.warnings.length ? `（${parsed.warnings.join('；')}）` : '';
      this.setFeedback(
        `已导入 ${parsed.servers.length} 个 MCP 服务卡片${warnText}，点击底部保存后生效。`,
        'ok'
      );
    });

    this.btnAddServer.addEventListener('click', () => {
      const idx = this.servers.length + 1;
      this.servers.push({
        id: `mcp_${idx}`,
        name: `自定义 MCP 服务 ${idx}`,
        enabled: true,
        transport: 'stdio',
        command: 'npx',
        args: [],
        envKeys: [],
        pendingEnv: {},
        clearEnvKeys: [],
        url: '',
        headerKeys: [],
        pendingHeaders: {},
        clearHeaderKeys: [],
        requireConfirm: true,
        timeoutSec: 30,
        status: 'disconnected',
        lastError: '',
        tools: []
      });
      this.renderServers();
      this.setFeedback('已新增 MCP 服务卡片，填写完成后可点击测试连接或保存。');
    });
  }

  async refresh(silent = false): Promise<void> {
    if (!this.desktop) return;
    const view = await this.desktop.getMcpSettings();
    this.renderView(view, silent);
  }

  renderView(view: McpSettingsView, silent = false): void {
    if (!view) return;
    if (view.ok === false && view.error && !silent) {
      this.setFeedback(view.error, 'err');
    }
    this.enabledInput.checked = Boolean(view.enabled);
    this.servers = Array.isArray(view.servers) ? view.servers.map(viewToDraft) : [];
    this.renderServers();
  }

  collectPayload(): McpSettingsSavePayload {
    return {
      enabled: this.enabledInput.checked,
      servers: this.servers.map((s, i) => draftToSaveItem(s, i))
    };
  }

  private syncSummary(): void {
    const connectedCount = this.servers.filter((s) => s.status === 'connected').length;
    const totalTools = this.servers.reduce((acc, s) => acc + s.tools.length, 0);
    if (!this.enabledInput.checked) {
      this.summaryBadge.textContent = `已关闭（0 后台开销 · 已配置 ${this.servers.length} 个服务）`;
    } else {
      this.summaryBadge.textContent = `已开启 · 已连接 ${connectedCount}/${this.servers.length} 个服务 · 已挂载 ${totalTools} 个工具`;
    }
  }

  private renderServers(): void {
    this.syncSummary();
    while (this.serverListEl.firstChild) {
      this.serverListEl.removeChild(this.serverListEl.firstChild);
    }

    if (this.servers.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'tools-dir-empty';
      empty.textContent =
        '尚未挂载任何外部 MCP 服务。可展开上方「粘贴 mcpServers JSON 一键导入」，或点击「+ 手动添加 MCP 服务」。';
      this.serverListEl.appendChild(empty);
      return;
    }

    this.servers.forEach((srv, idx) => {
      const card = document.createElement('div');
      card.className = 'mcp-server-card';

      // Header row: status dot + name + enabled toggle + probe + remove
      const head = document.createElement('div');
      head.className = 'mcp-card-head';

      const left = document.createElement('div');
      left.className = 'mcp-card-title-group';
      const dot = document.createElement('span');
      dot.className = `mcp-status-dot ${srv.status}`;
      const titleText = document.createElement('span');
      titleText.className = 'mcp-card-name';
      titleText.textContent = srv.name || srv.id;
      const statusHint = document.createElement('span');
      statusHint.className = 'key-saved-hint';
      statusHint.textContent =
        srv.status === 'connected'
          ? `已连接（${srv.tools.length} 工具）`
          : srv.status === 'error'
            ? '连接异常'
            : '未连接';
      left.append(dot, titleText, statusHint);

      const actions = document.createElement('div');
      actions.className = 'mcp-card-actions';

      const enableLabel = document.createElement('label');
      enableLabel.className = 'checkbox-line compact';
      const enableCb = document.createElement('input');
      enableCb.type = 'checkbox';
      enableCb.checked = srv.enabled;
      enableCb.addEventListener('change', () => {
        srv.enabled = enableCb.checked;
      });
      const enableSpan = document.createElement('span');
      enableSpan.textContent = '启用';
      enableLabel.append(enableCb, enableSpan);

      const probeBtn = document.createElement('button');
      probeBtn.type = 'button';
      probeBtn.className = 'mini-action-btn';
      probeBtn.textContent = '测试连接 / 刷新工具';

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'mem-act-btn danger';
      removeBtn.textContent = '移除';
      removeBtn.addEventListener('click', () => {
        this.servers.splice(idx, 1);
        this.renderServers();
        this.setFeedback(`已移除 MCP 服务「${srv.name || srv.id}」，点击底部保存后生效。`);
      });

      actions.append(enableLabel, probeBtn, removeBtn);
      head.append(left, actions);
      card.appendChild(head);

      // Basic fields row: id, name, transport, timeout
      const row1 = document.createElement('div');
      row1.className = 'mcp-grid-3';

      const idField = this.makeInputField('服务标识 (ID)', srv.id, '例如 obsidian', (v) => {
        srv.id = v;
      });
      const nameField = this.makeInputField('显示名称', srv.name, '例如 Obsidian 笔记', (v) => {
        srv.name = v;
        titleText.textContent = v || srv.id;
      });

      const transportField = document.createElement('label');
      transportField.className = 'field';
      const tLbl = document.createElement('span');
      tLbl.className = 'field-label';
      tLbl.textContent = '连接方式';
      const tSel = document.createElement('select');
      tSel.className = 'field-select';
      const optStdio = document.createElement('option');
      optStdio.value = 'stdio';
      optStdio.textContent = 'stdio 本地命令';
      const optHttp = document.createElement('option');
      optHttp.value = 'http';
      optHttp.textContent = 'http 远端地址';
      tSel.append(optStdio, optHttp);
      tSel.value = srv.transport;
      tSel.addEventListener('change', () => {
        srv.transport = tSel.value === 'http' ? 'http' : 'stdio';
        this.renderServers();
      });
      transportField.append(tLbl, tSel);

      row1.append(idField, nameField, transportField);
      card.appendChild(row1);

      // Transport-specific fields
      if (srv.transport === 'stdio') {
        const stdioRow = document.createElement('div');
        stdioRow.className = 'two-col';
        const cmdField = this.makeInputField('启动命令', srv.command, '例如 npx / uvx / python', (v) => {
          srv.command = v;
        });
        const argsField = this.makeInputField(
          '命令参数（空格分隔）',
          formatArgsString(srv.args),
          '例如 -y @modelcontextprotocol/server-filesystem D:\\Notes',
          (v) => {
            srv.args = splitArgsString(v);
          }
        );
        stdioRow.append(cmdField, argsField);
        card.appendChild(stdioRow);

        card.appendChild(
          this.makeSecretKvEditor(
            '环境变量 (env · 脱敏保护)',
            srv.envKeys,
            srv.pendingEnv,
            srv.clearEnvKeys,
            '变量名如 API_TOKEN',
            '变量值'
          )
        );
      } else {
        const httpRow = this.makeInputField(
          '远端 MCP 地址 (URL)',
          srv.url,
          '例如 http://127.0.0.1:8080/mcp',
          (v) => {
            srv.url = v;
          }
        );
        card.appendChild(httpRow);

        card.appendChild(
          this.makeSecretKvEditor(
            '请求头 (headers · 脱敏保护)',
            srv.headerKeys,
            srv.pendingHeaders,
            srv.clearHeaderKeys,
            'Header 名如 Authorization',
            'Header 值'
          )
        );
      }

      // Security confirmation toggle
      const secRow = document.createElement('div');
      secRow.className = 'mcp-sec-row';
      const confirmLabel = document.createElement('label');
      confirmLabel.className = 'checkbox-line';
      const confirmCb = document.createElement('input');
      confirmCb.type = 'checkbox';
      confirmCb.checked = srv.requireConfirm;
      confirmCb.addEventListener('change', () => {
        srv.requireConfirm = confirmCb.checked;
      });
      const confirmSpan = document.createElement('span');
      confirmSpan.textContent = '调用该服务工具前必须弹出 [F8/F9] 安全审批条（推荐默认开启）';
      confirmLabel.append(confirmCb, confirmSpan);
      secRow.appendChild(confirmLabel);
      card.appendChild(secRow);

      // Probe feedback & discovered tools chips
      const probeResultEl = document.createElement('div');
      probeResultEl.className = 'mcp-probe-result';
      if (srv.lastError) {
        probeResultEl.classList.add('err');
        probeResultEl.textContent = srv.lastError;
      }
      card.appendChild(probeResultEl);

      const toolsWrap = document.createElement('div');
      toolsWrap.className = 'mcp-tools-chips';
      this.renderToolChips(toolsWrap, srv.tools);
      card.appendChild(toolsWrap);

      probeBtn.addEventListener('click', async () => {
        if (!this.desktop) return;
        probeBtn.disabled = true;
        probeBtn.textContent = '握手中…';
        probeResultEl.className = 'mcp-probe-result';
        probeResultEl.textContent = '正在执行 MCP JSON-RPC 握手并获取工具清单…';
        try {
          const res = await this.desktop.probeMcpServer({
            server: draftToSaveItem(srv, idx)
          });
          if (res.ok) {
            srv.status = 'connected';
            srv.lastError = '';
            srv.tools = (res.tools || []).map((t) => ({
              name: t.name,
              description: t.description || ''
            }));
            dot.className = 'mcp-status-dot connected';
            statusHint.textContent = `已连接（${srv.tools.length} 工具）`;
            probeResultEl.className = 'mcp-probe-result ok';
            probeResultEl.textContent = `${res.detail || '握手成功'} · 延迟 ${res.latency_ms}ms · 发现 ${srv.tools.length} 个工具`;
            this.renderToolChips(toolsWrap, srv.tools);
            this.syncSummary();
          } else {
            srv.status = 'error';
            srv.lastError = res.detail || res.error || '连接失败';
            dot.className = 'mcp-status-dot error';
            statusHint.textContent = '连接异常';
            probeResultEl.className = 'mcp-probe-result err';
            probeResultEl.textContent = srv.lastError;
            this.syncSummary();
          }
        } finally {
          probeBtn.disabled = false;
          probeBtn.textContent = '测试连接 / 刷新工具';
        }
      });

      this.serverListEl.appendChild(card);
    });
  }

  private renderToolChips(container: HTMLDivElement, tools: readonly McpToolInfo[]): void {
    while (container.firstChild) container.removeChild(container.firstChild);
    for (const tool of tools) {
      const chip = document.createElement('span');
      chip.className = 'mcp-tool-chip';
      chip.textContent = tool.name;
      if (tool.description) {
        chip.title = tool.description;
      }
      container.appendChild(chip);
    }
  }

  private makeInputField(
    label: string,
    value: string,
    placeholder: string,
    onChange: (val: string) => void
  ): HTMLLabelElement {
    const wrap = document.createElement('label');
    wrap.className = 'field';
    const lbl = document.createElement('span');
    lbl.className = 'field-label';
    lbl.textContent = label;
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'field-input';
    input.value = value;
    input.placeholder = placeholder;
    input.spellcheck = false;
    input.addEventListener('input', () => onChange(input.value));
    wrap.append(lbl, input);
    return wrap;
  }

  private makeSecretKvEditor(
    title: string,
    savedKeys: string[],
    pendingMap: Record<string, string>,
    clearKeys: string[],
    keyPlaceholder: string,
    valPlaceholder: string
  ): HTMLDivElement {
    const wrap = document.createElement('div');
    wrap.className = 'mcp-kv-box';

    const lbl = document.createElement('span');
    lbl.className = 'field-label';
    lbl.textContent = title;

    const tagsEl = document.createElement('div');
    tagsEl.className = 'mcp-kv-tags';

    const renderTags = (): void => {
      while (tagsEl.firstChild) tagsEl.removeChild(tagsEl.firstChild);
      for (const k of savedKeys) {
        if (clearKeys.includes(k)) continue;
        const tag = document.createElement('span');
        tag.className = 'mcp-kv-tag';
        const txt = document.createElement('span');
        txt.textContent = `${k} (已存)`;
        const rm = document.createElement('button');
        rm.type = 'button';
        rm.className = 'mcp-kv-rm';
        rm.textContent = '×';
        rm.title = `移除 ${k}`;
        rm.addEventListener('click', () => {
          if (!clearKeys.includes(k)) clearKeys.push(k);
          renderTags();
        });
        tag.append(txt, rm);
        tagsEl.appendChild(tag);
      }
      for (const k of Object.keys(pendingMap)) {
        const tag = document.createElement('span');
        tag.className = 'mcp-kv-tag pending';
        const txt = document.createElement('span');
        txt.textContent = `${k} (待保存)`;
        const rm = document.createElement('button');
        rm.type = 'button';
        rm.className = 'mcp-kv-rm';
        rm.textContent = '×';
        rm.addEventListener('click', () => {
          delete pendingMap[k];
          renderTags();
        });
        tag.append(txt, rm);
        tagsEl.appendChild(tag);
      }
    };

    const addRow = document.createElement('div');
    addRow.className = 'mcp-kv-add-row';
    const kInput = document.createElement('input');
    kInput.type = 'text';
    kInput.className = 'field-input';
    kInput.placeholder = keyPlaceholder;
    kInput.spellcheck = false;
    const vInput = document.createElement('input');
    vInput.type = 'password';
    vInput.className = 'field-input';
    vInput.placeholder = valPlaceholder;
    vInput.spellcheck = false;
    const addBtn = document.createElement('button');
    addBtn.type = 'button';
    addBtn.className = 'ghost-btn';
    addBtn.textContent = '+ 写入';
    addBtn.addEventListener('click', () => {
      const k = kInput.value.trim();
      const v = vInput.value.trim();
      if (!k || !v) return;
      pendingMap[k] = v;
      const clearIdx = clearKeys.indexOf(k);
      if (clearIdx >= 0) clearKeys.splice(clearIdx, 1);
      kInput.value = '';
      vInput.value = '';
      renderTags();
    });
    addRow.append(kInput, vInput, addBtn);

    renderTags();
    wrap.append(lbl, tagsEl, addRow);
    return wrap;
  }
}
