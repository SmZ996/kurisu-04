import type {
  AttachmentPayload,
  ConfirmChoice,
  FpsOption,
  TtsMode,
  WindowAction
} from './protocol';
import type { PendingAttachment } from './attachments';
import type { LocalePreference, SupportedLocale } from './i18n';

export interface CursorBroadcastPayload {
  /** Global cursor screen coordinates */
  screenX: number;
  screenY: number;
  /** Window bounds in screen coordinates */
  winX: number;
  winY: number;
  winWidth: number;
  winHeight: number;
  /** Cursor relative to window top-left */
  localX: number;
  localY: number;
  /** Normalized gaze target in [-1, 1] relative to character center */
  normX: number;
  normY: number;
  insideWindow: boolean;
}

export type StateChangeOrigin = 'init' | 'user' | 'server';

export type BackendStatus = 'starting' | 'managed' | 'external' | 'disconnected' | 'disabled';

export type BanterFrequency = 'high' | 'normal' | 'quiet';

export type SttMode = 'auto' | 'ptt';
export type SttProviderName = 'bailian' | 'soniox' | 'local_offline' | 'disabled';
export type SttQuickMode = 'off' | 'auto' | 'ptt';

export interface TrayPersonaSummary {
  id: string;
  name: string;
  builtin: boolean;
  locale?: string;
  worldline_code?: string;
}

export interface DesktopStateSnapshot {
  locale: SupportedLocale;
  localePreference: LocalePreference;
  activePresetId?: string;
  personaPresets?: TrayPersonaSummary[];
  fps: FpsOption;
  lockedClickThrough: boolean;
  companionClickThrough: boolean;
  companionMode: boolean;
  proactiveScreen: boolean;
  banterFrequency: BanterFrequency;
  bubbleOnlyMute: boolean;
  ttsMode: TtsMode;
  showBubbleWithVoice: boolean;
  sttEnabled: boolean;
  sttMode: SttMode;
  sttProvider: SttProviderName;
  sttPttHotkey: string;
  sttMicDeviceId: string;
  sttPauseInCompanionGame: boolean;
  mockPanelVisible: boolean;
  inputVisible: boolean;
  hibernated: boolean;
  backendStatus: BackendStatus;
  lastChangeOrigin: StateChangeOrigin;
  /** Per-session local gateway token for authenticated WS connections */
  gatewayToken?: string;
  /** True when OS-level Win32MouseBridge owns all physical mouse DOWN/UP tracking on mainWindow */
  win32PhysicalMouseActive?: boolean;
}

export interface RendererHoverReport {
  ignore: boolean;
  overCharacterOrBubble: boolean;
  overOverlayControl: boolean;
  localX: number;
  localY: number;
}

export interface PhysicalDragEndedInfo {
  mode: 'window' | 'camera' | 'middle_reset';
  maxMovePx: number;
  localX?: number;
  localY?: number;
}

export interface ChatSubmissionPayload {
  text: string;
  attachments: AttachmentPayload[];
}

export interface ClipboardReadResult {
  ok: boolean;
  attachment?: PendingAttachment;
  error?: string;
}

export interface LocalFilesReadResult {
  attachments: PendingAttachment[];
  warnings: string[];
}

export interface SnipInitPayload {
  /** Data URL of the captured primary screen for overlay preview only */
  previewDataUrl: string;
  screenWidth: number;
  screenHeight: number;
  scaleFactor: number;
}

export interface SnipCropRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export type ProviderKindOption = 'openai_compatible' | 'gemini';
export type SlotSourceOption = 'primary' | 'secondary';
export type LlmSlotName =
  | 'persona_replyer'
  | 'visual_mind'
  | 'fast_gate'
  | 'tool_planner'
  | 'memory_archivist';

export interface LlmSettingsView {
  ok: boolean;
  error?: string;
  llm_configured?: boolean;
  primary: {
    kind: ProviderKindOption;
    base_url: string;
    model: string;
    has_api_key: boolean;
    api_key_masked: string;
  };
  secondary: {
    enabled: boolean;
    kind: ProviderKindOption;
    base_url: string;
    has_api_key: boolean;
    api_key_masked: string;
  };
  slot_overrides: Record<LlmSlotName, { source: SlotSourceOption; model: string }>;
  memory: {
    memory_active: boolean;
    bge_m3_detected: boolean;
    embedding_device: string;
    embedding_detail: string | null;
    episodes: number;
    facts: number;
    profile: number;
  };
}

export interface LlmSettingsSavePayload {
  primary: {
    kind: ProviderKindOption;
    base_url: string;
    model: string;
    api_key?: string;
    clear_api_key?: boolean;
  };
  secondary: {
    enabled: boolean;
    kind: ProviderKindOption;
    base_url: string;
    api_key?: string;
    clear_api_key?: boolean;
  };
  slot_overrides: Record<LlmSlotName, { source: SlotSourceOption; model: string }>;
}

export interface LlmProbePayload {
  source?: SlotSourceOption;
  kind: ProviderKindOption;
  base_url: string;
  model: string;
  api_key?: string;
}

export interface LlmModelsListResult {
  ok: boolean;
  latency_ms?: number;
  models: string[];
  error?: string;
}

export interface LlmProbeResult {
  ok: boolean;
  latency_ms?: number;
  model?: string;
  reply_preview?: string;
  error?: string;
}

export type SettingsTabName = 'persona' | 'api' | 'audio' | 'memory' | 'tools';

export type SearchProviderOption = 'duckduckgo' | 'tavily' | 'bocha';

export interface ToolsSettingsData {
  web_search_enabled: boolean;
  search_provider: SearchProviderOption;
  tavily_api_key_configured: boolean;
  tavily_api_key: string;
  clear_tavily_api_key: boolean;
  bocha_api_key_configured: boolean;
  bocha_api_key: string;
  clear_bocha_api_key: boolean;
  proxy_url: string;
  notes_output_dir: string;
  allowed_organize_dirs: string[];
  require_confirm_for_writes: boolean;
}

export interface ToolsSettingsView extends ToolsSettingsData {
  ok?: boolean;
  error?: string;
}

export interface LocaleSettingsView {
  ok: boolean;
  preference: LocalePreference;
  locale: SupportedLocale;
  active_preset_id?: string;
  error?: string;
}

export interface OpenToolsFolderResult {
  ok: boolean;
  path?: string;
  error?: string;
}

export type NotebookTabName = 'artifacts' | 'history' | 'tasks';

export interface NotebookOpenOptions {
  tab?: NotebookTabName;
  artifactId?: string;
}

export type NotebookArtifactKind =
  | 'web_research'
  | 'doc_summary'
  | 'clipboard_note'
  | 'file_organize'
  | 'system_report'
  | 'mcp_result';

export interface NotebookArtifactSummary {
  artifact_id: string;
  title: string;
  kind: NotebookArtifactKind | string;
  summary?: string;
  source?: string;
  tags?: string[];
  created_at: number;
  updated_at?: number;
}

export interface NotebookArtifactDetail extends NotebookArtifactSummary {
  content_md: string;
  metadata?: Record<string, unknown>;
}

export interface NotebookArtifactsListView {
  ok: boolean;
  artifacts: NotebookArtifactSummary[];
  total?: number;
  error?: string;
}

export interface NotebookArtifactDetailView {
  ok: boolean;
  artifact?: NotebookArtifactDetail | null;
  error?: string;
}

export type NotebookArtifactMutatePayload =
  | { action: 'update'; artifact_id: string; title?: string; content_md: string }
  | { action: 'delete'; artifact_id: string }
  | { action: 'export'; artifact_id: string; output_dir?: string; filename?: string };

export interface NotebookArtifactMutateResult {
  ok: boolean;
  artifact?: NotebookArtifactDetail | null;
  exported_path?: string;
  output_dir?: string;
  detail?: string;
  error?: string;
}

export interface NotebookHistoryItem {
  id: number | string;
  role: 'user' | 'assistant' | 'system' | string;
  content: string;
  user_text?: string;
  assistant_text?: string;
  source?: 'voice' | 'text' | 'proactive' | 'task' | 'screen' | 'bg_task' | string;
  interrupted?: boolean;
  created_at: number;
}

export interface NotebookHistoryView {
  ok: boolean;
  items: NotebookHistoryItem[];
  total?: number;
  error?: string;
}

export interface NotebookTodoItem {
  id: string;
  title: string;
  done: boolean;
  created_at?: number;
  updated_at?: number;
}

export interface NotebookPomodoroView {
  active: boolean;
  label?: string;
  duration_min?: number;
  remaining_sec?: number;
  ends_at?: number | null;
}

export interface NotebookTaskSummary {
  task_id: string;
  title: string;
  tool_name: string;
  status: string;
  progress_text: string;
  created_at: number;
  finished_at: number | null;
  artifact_id: string | null;
}

export interface NotebookTasksView {
  ok: boolean;
  active_count?: number;
  tasks: NotebookTaskSummary[];
  todos: NotebookTodoItem[];
  pomodoro: NotebookPomodoroView | null;
  error?: string;
}

export type NotebookTodoMutatePayload =
  | { action: 'add'; title: string }
  | { action: 'toggle'; id: string; done?: boolean }
  | { action: 'delete'; id: string };

export type NotebookPomodoroMutatePayload =
  | { action: 'start'; minutes: number; label?: string }
  | { action: 'cancel' };

export type McpTransport = 'stdio' | 'http';

export interface McpToolInfo {
  name: string;
  registered_name?: string;
  description: string;
}

export interface McpServerView {
  id: string;
  name: string;
  enabled: boolean;
  transport: McpTransport;
  command: string;
  args: string[];
  env_keys: string[];
  url: string;
  header_keys: string[];
  require_confirm: boolean;
  timeout_sec: number;
  status: 'connected' | 'disconnected' | 'error';
  last_error: string;
  tools: McpToolInfo[];
}

export interface McpSettingsView {
  ok: boolean;
  enabled: boolean;
  total_tools: number;
  servers: McpServerView[];
  error?: string;
}

export interface McpServerSaveItem {
  id: string;
  name: string;
  enabled: boolean;
  transport: McpTransport;
  command: string;
  args: string[];
  env?: Record<string, string>;
  clear_env_keys?: string[];
  url: string;
  headers?: Record<string, string>;
  clear_header_keys?: string[];
  require_confirm: boolean;
  timeout_sec: number;
}

export interface McpSettingsSavePayload {
  enabled: boolean;
  servers: McpServerSaveItem[];
}

export interface McpProbePayload {
  server: McpServerSaveItem;
}

export interface McpProbeResult {
  ok: boolean;
  latency_ms: number;
  tools: Array<{ name: string; description: string }>;
  detail: string;
  error?: string;
}

// ==================== Backend <-> Renderer Wire Contract Adapters ====================

function normalizeArtifactSummaryObj(raw: Record<string, unknown>): NotebookArtifactSummary {
  return {
    artifact_id: String(raw.artifact_id ?? ''),
    title: String(raw.title ?? ''),
    kind: String(raw.kind ?? 'web_research'),
    summary:
      typeof raw.preview === 'string'
        ? raw.preview
        : typeof raw.summary === 'string'
          ? raw.summary
          : '',
    source:
      typeof raw.source_ref === 'string'
        ? raw.source_ref
        : typeof raw.source === 'string'
          ? raw.source
          : '',
    tags: Array.isArray(raw.tags) ? raw.tags.map((t) => String(t)) : undefined,
    created_at: typeof raw.created_at === 'number' ? raw.created_at : 0,
    updated_at: typeof raw.updated_at === 'number' ? raw.updated_at : undefined
  };
}

function normalizeArtifactDetailObj(raw: Record<string, unknown>): NotebookArtifactDetail {
  return {
    ...normalizeArtifactSummaryObj(raw),
    content_md:
      typeof raw.markdown_content === 'string'
        ? raw.markdown_content
        : typeof raw.content_md === 'string'
          ? raw.content_md
          : ''
  };
}

export function adaptBackendArtifactsList(raw: Record<string, unknown>): NotebookArtifactsListView {
  const listRaw = Array.isArray(raw.items)
    ? raw.items
    : Array.isArray(raw.artifacts)
      ? raw.artifacts
      : [];
  const artifacts = listRaw
    .filter((x): x is Record<string, unknown> => Boolean(x && typeof x === 'object'))
    .map(normalizeArtifactSummaryObj);
  return {
    ok: raw.ok !== false,
    artifacts,
    total: typeof raw.total === 'number' ? raw.total : artifacts.length,
    error: typeof raw.error === 'string' ? raw.error : undefined
  };
}

export function adaptBackendArtifactDetail(
  raw: Record<string, unknown>
): NotebookArtifactDetailView {
  const artObj =
    raw.artifact && typeof raw.artifact === 'object'
      ? normalizeArtifactDetailObj(raw.artifact as Record<string, unknown>)
      : null;
  return {
    ok: raw.ok !== false && artObj !== null,
    artifact: artObj,
    error: typeof raw.error === 'string' ? raw.error : undefined
  };
}

export function toBackendArtifactMutateBody(
  payload: NotebookArtifactMutatePayload | Record<string, unknown>
): Record<string, unknown> {
  const p = payload as Record<string, unknown>;
  const act = String(p.action ?? '');
  if (act === 'update') {
    return {
      action: 'update',
      artifact_id: p.artifact_id,
      ...(typeof p.title === 'string' ? { title: p.title } : {}),
      markdown_content:
        typeof p.markdown_content === 'string'
          ? p.markdown_content
          : typeof p.content_md === 'string'
            ? p.content_md
            : ''
    };
  }
  if (act === 'export' || act === 'export_md') {
    return {
      action: 'export_md',
      artifact_id: p.artifact_id,
      ...(typeof p.filename === 'string' && p.filename.trim()
        ? { filename: p.filename.trim() }
        : {})
    };
  }
  return { ...p };
}

export function adaptBackendArtifactMutateResult(
  raw: Record<string, unknown>
): NotebookArtifactMutateResult {
  const exportedPath =
    typeof raw.path === 'string'
      ? raw.path
      : typeof raw.exported_path === 'string'
        ? raw.exported_path
        : undefined;
  let outputDir = typeof raw.output_dir === 'string' ? raw.output_dir : undefined;
  if (!outputDir && exportedPath) {
    const slashIdx = Math.max(exportedPath.lastIndexOf('\\'), exportedPath.lastIndexOf('/'));
    if (slashIdx > 0) {
      outputDir = exportedPath.slice(0, slashIdx);
    }
  }
  return {
    ok: raw.ok !== false,
    artifact:
      raw.artifact && typeof raw.artifact === 'object'
        ? normalizeArtifactDetailObj(raw.artifact as Record<string, unknown>)
        : null,
    exported_path: exportedPath,
    output_dir: outputDir,
    detail: typeof raw.detail === 'string' ? raw.detail : undefined,
    error: typeof raw.error === 'string' ? raw.error : undefined
  };
}

export function adaptBackendHistoryList(raw: Record<string, unknown>): NotebookHistoryView {
  const rawItems = Array.isArray(raw.items) ? raw.items : [];
  const items: NotebookHistoryItem[] = [];
  for (const entry of rawItems) {
    if (!entry || typeof entry !== 'object') continue;
    const obj = entry as Record<string, unknown>;
    const userText = typeof obj.user_text === 'string' ? obj.user_text : '';
    const assistantText =
      typeof obj.assistant_text === 'string'
        ? obj.assistant_text
        : typeof obj.content === 'string'
          ? obj.content
          : '';
    items.push({
      id:
        typeof obj.turn_id === 'string' || typeof obj.turn_id === 'number'
          ? obj.turn_id
          : typeof obj.id === 'string' || typeof obj.id === 'number'
            ? obj.id
            : String(items.length + 1),
      role: typeof obj.role === 'string' ? obj.role : 'assistant',
      content: assistantText,
      user_text: userText,
      assistant_text: assistantText,
      source: typeof obj.source === 'string' ? obj.source : 'text',
      interrupted: Boolean(obj.interrupted),
      created_at: typeof obj.created_at === 'number' ? obj.created_at : 0
    });
  }
  return {
    ok: raw.ok !== false,
    items,
    total: items.length,
    error: typeof raw.error === 'string' ? raw.error : undefined
  };
}

export function adaptBackendTasksView(raw: Record<string, unknown>): NotebookTasksView {
  const bg = Array.isArray(raw.background_tasks)
    ? (raw.background_tasks as NotebookTaskSummary[])
    : Array.isArray(raw.tasks)
      ? (raw.tasks as NotebookTaskSummary[])
      : [];
  const todos = Array.isArray(raw.todos) ? (raw.todos as NotebookTodoItem[]) : [];
  const pomo =
    raw.pomodoro && typeof raw.pomodoro === 'object'
      ? (raw.pomodoro as NotebookPomodoroView)
      : null;
  return {
    ok: raw.ok !== false,
    active_count: typeof raw.active_count === 'number' ? raw.active_count : 0,
    tasks: bg,
    todos,
    pomodoro: pomo,
    error: typeof raw.error === 'string' ? raw.error : undefined
  };
}

export function unwrapMcpProbePayload(
  payload: McpProbePayload | Record<string, unknown>
): Record<string, unknown> {
  const p = payload as Record<string, unknown>;
  if (p && p.server && typeof p.server === 'object' && !Array.isArray(p.server)) {
    return p.server as Record<string, unknown>;
  }
  return p || {};
}

export type FactTopic = 'project' | 'preference' | 'habit' | 'general';

export interface MemoryFactItem {
  id: number;
  content: string;
  topic: FactTopic;
  strength: number;
  retention: number;
  frozen: boolean;
  reinforce_count: number;
  created_ts: number;
  last_reinforced_ts: number;
  has_vector: boolean;
}

export interface MemoryEpisodeItem {
  id: number;
  summary: string;
  importance: number;
  strength: number;
  retention: number;
  frozen: boolean;
  reinforce_count: number;
  created_ts: number;
  last_reinforced_ts: number;
  has_vector: boolean;
}

export interface MemoryProfileItem {
  key: string;
  value: string;
  evidence: string;
  source_episode_id: number | null;
  updated_ts: number;
}

export interface MemoryStatsView {
  memory_active: boolean;
  bge_m3_detected: boolean;
  embedding_device: string;
  embedding_detail: string | null;
  buffered_turns: number;
  batch_trigger_turns: number;
  idle_trigger_seconds: number;
  episodes_count: number;
  facts_count: number;
  profile_count: number;
}

export interface MemoryListView {
  ok: boolean;
  error?: string;
  action_detail?: string;
  stats?: MemoryStatsView;
  facts: MemoryFactItem[];
  episodes: MemoryEpisodeItem[];
  profile: MemoryProfileItem[];
}

export type MemoryMutatePayload =
  | { action: 'archive_now' }
  | { action: 'add_fact'; content: string; topic: FactTopic }
  | { action: 'update_fact'; id: number; content: string; topic: FactTopic }
  | { action: 'wake_fact'; id: number }
  | { action: 'delete_fact'; id: number }
  | { action: 'add_episode'; summary: string; importance?: number }
  | { action: 'update_episode'; id: number; summary: string; importance?: number }
  | { action: 'wake_episode'; id: number }
  | { action: 'delete_episode'; id: number }
  | {
      action: 'upsert_profile';
      key: string;
      value: string;
      evidence?: string;
      old_key?: string;
    }
  | { action: 'delete_profile'; key: string }
  | { action: 'import_bundle'; bundle: Record<string, unknown>; merge?: boolean }
  | { action: 'clear_all' };

export interface MemoryExportResult {
  ok: boolean;
  error?: string;
  bundle?: Record<string, unknown>;
  [key: string]: unknown;
}

export type SttProviderOption = 'disabled' | 'bailian' | 'soniox' | 'local_offline' | 'openai_compatible';

export interface SttSettingsData {
  enabled: boolean;
  mode: SttMode;
  ptt_hotkey: string;
  mic_device_id: string;
  pause_in_companion_game: boolean;
  provider: Exclude<SttProviderName, 'disabled'>;
  bailian: {
    api_key_configured: boolean;
    api_key: string;
    clear_api_key: boolean;
    region: string;
    detected_region: string;
    model: string;
    hotwords_enabled: boolean;
  };
  soniox: {
    api_key_configured: boolean;
    api_key: string;
    clear_api_key: boolean;
    model: string;
    proxy_url: string;
  };
  local_offline: {
    base_url: string;
    endpoint: string;
    model: string;
    language: string;
  };
}

export interface SttSettingsView extends SttSettingsData {
  ok?: boolean;
  error?: string;
}

export interface SttTestResult {
  ok: boolean;
  provider: string;
  detected_region: string;
  latency_ms: number;
  detail: string;
  error?: string;
}

export type SttPttCommand = 'start' | 'stop' | 'toggle';

export interface AudioSettingsView {
  ok: boolean;
  error?: string;
  tts: {
    enabled: boolean;
    mode: TtsMode;
    preferred_engine: 'fish_audio' | 'gpt_sovits';
    voice_language: 'ja' | 'zh';
    show_bubble_with_voice: boolean;
    first_chunk_timeout_sec: number;
    fish_audio: {
      base_url: string;
      model: string;
      available_models: string[];
      reference_id: string;
      format: string;
      latency: string;
      proxy_url: string;
      has_api_key: boolean;
      api_key_from_env?: boolean;
      api_key_masked: string;
    };
    gpt_sovits: {
      base_url: string;
      endpoint: string;
      default_ref_audio_path: string;
      default_prompt_text: string;
      prompt_lang: string;
      text_lang: string;
      media_type: string;
      gpt_weights_path: string;
      sovits_weights_path: string;
    };
  };
  stt: {
    enabled: boolean;
    provider: string;
    runtime_active: boolean;
    reserved_notice: string;
  };
}

export interface AudioSettingsSavePayload {
  tts?: {
    enabled: boolean;
    preferred_engine: 'fish_audio' | 'gpt_sovits';
    voice_language?: 'ja' | 'zh';
    show_bubble_with_voice?: boolean;
    first_chunk_timeout_sec?: number;
    fish_audio?: {
      base_url?: string;
      model?: string;
      reference_id?: string;
      format?: string;
      latency?: string;
      proxy_url?: string;
      api_key?: string;
      clear_api_key?: boolean;
    };
    gpt_sovits?: {
      base_url?: string;
      endpoint?: string;
      default_ref_audio_path?: string;
      default_prompt_text?: string;
      prompt_lang?: string;
      text_lang?: string;
      media_type?: string;
      gpt_weights_path?: string;
      sovits_weights_path?: string;
    };
  };
  stt?: {
    enabled: boolean;
    provider?: string;
  };
}

export interface AudioTestPayload {
  engine: 'demo' | 'fish_audio' | 'gpt_sovits';
  voice_language?: 'ja' | 'zh';
  text?: string;
  broadcast_to_pet?: boolean;
  fish_audio?: {
    base_url?: string;
    api_key?: string;
    model?: string;
    reference_id?: string;
    format?: string;
    proxy_url?: string;
  };
  gpt_sovits?: {
    base_url?: string;
    endpoint?: string;
    default_ref_audio_path?: string;
    default_prompt_text?: string;
    prompt_lang?: string;
    text_lang?: string;
    media_type?: string;
  };
}

export interface AudioTestResult {
  ok: boolean;
  engine?: string;
  latency_ms?: number;
  detail?: string;
  delivered_clients?: number;
  error?: string;
}

export interface PersonaPreset {
  id: string;
  name: string;
  builtin: boolean;
  locale?: string;
  worldline_code?: string;
  character_name: string;
  user_address: string;
  identity_setting: string;
  behavior_style: string;
  expression_style: string;
  reference_examples: string;
  scene_daily_chat: string;
  scene_visual_inspect: string;
  scene_game_companion: string;
  confirm_prompt_template: string;
  missing_key_reply: string;
  upstream_error_reply: string;
  greeting_text?: string;
  greeting_ja?: string;
  greeting_expression?: string;
  greeting_motion?: string;
}

export interface PersonaSettingsView {
  ok: boolean;
  error?: string;
  active_preset_id: string;
  presets: PersonaPreset[];
  default_preset: PersonaPreset;
  live2d_protocol_preview: string;
  worldline_switched?: boolean;
  short_term_cleared?: number;
}

export interface PersonaSavePayload {
  action: 'save_preset' | 'select_preset' | 'delete_preset' | 'import_preset';
  preset_id?: string;
  preset?: Partial<PersonaPreset>;
  announce?: boolean;
}

export function filterPresetsForTray(
  presets: readonly TrayPersonaSummary[] | undefined,
  locale: SupportedLocale,
  activePresetId?: string
): { builtinForLocale: TrayPersonaSummary[]; customPresets: TrayPersonaSummary[] } {
  const list = Array.isArray(presets) ? presets : [];
  const builtinForLocale: TrayPersonaSummary[] = [];
  const customPresets: TrayPersonaSummary[] = [];
  for (const p of list) {
    if (!p || !p.id) continue;
    if (p.builtin) {
      const pLoc = p.locale || 'zh-CN';
      if (pLoc === locale || p.id === activePresetId) {
        builtinForLocale.push(p);
      }
    } else {
      customPresets.push(p);
    }
  }
  return { builtinForLocale, customPresets };
}

export function formatShortPersonaLabel(name: string | undefined): string {
  const raw = String(name || '').trim();
  if (!raw) return 'Amadeus';
  const stripped = raw
    .replace(/^牧濑红莉栖\s*[·・]\s*/u, '')
    .replace(/^牧瀬紅莉栖\s*[·・]\s*/u, '')
    .replace(/^Makise Kurisu\s*[·・]\s*/iu, '')
    .trim();
  const base = stripped || raw;
  return base.length > 22 ? `${base.slice(0, 21)}…` : base;
}

export interface KurisuDesktopBridge {
  /** Request initial desktop state snapshot */
  getState: () => Promise<DesktopStateSnapshot>;
  /** Set mouse passthrough state (ignored when lockedClickThrough is active) */
  setIgnoreMouseEvents: (ignore: boolean) => void;
  /** Report 60Hz renderer alpha/UI hit-test result for OS-level Win32MouseBridge button-down routing */
  reportHoverHitTest: (report: RendererHoverReport) => void;
  /** Drag window by screen delta */
  moveWindowBy: (dx: number, dy: number) => void;
  /** Start OS-cursor-anchored window drag or camera pan; resolves true when physical Win32 button tracking is active */
  startWindowDrag: () => Promise<boolean>;
  startCameraPan: () => Promise<boolean>;
  endWindowDrag: () => void;
  /** Subscribe to physical right-drag camera pan deltas from Main Process */
  onPhysicalCameraPanDelta: (cb: (delta: { dx: number; dy: number }) => void) => () => void;
  /** Subscribe to physical Win32 mouse button release concluding a window drag, camera pan, tap, or middle reset */
  onPhysicalDragEnded: (cb: (info: PhysicalDragEndedInfo) => void) => () => void;
  /** Scale entire pet window proportionally (Ctrl + Wheel) */
  scaleWindow: (factor: number) => void;
  /** Reset pet window dimensions back to default 440x640 */
  resetWindowSize: () => void;
  /** Apply window control action from WS or Mock */
  applyWindowControl: (action: WindowAction, fps?: FpsOption) => void;
  /** Set FPS from renderer (e.g. Mock panel) */
  setFps: (fps: FpsOption) => void;
  /** Toggle locked full click-through */
  setLockedClickThrough: (locked: boolean) => void;
  /** Toggle temporary companion-mode click-through (cleared automatically on idle/restore) */
  setCompanionClickThrough: (active: boolean) => void;
  /** Sync server-driven companion_game mode state */
  setCompanionMode: (active: boolean) => void;
  /** Toggle proactive screen watching (in-memory diff, zero disk writes) */
  setProactiveScreen: (enabled: boolean) => void;
  /** Request manual wake from hibernation (syncs backend /api/perception/action + local restore) */
  wakeFromHibernate: () => void;
  /** Request manual exit from game companion mode (syncs backend /api/perception/action + local restore) */
  exitCompanionMode: () => void;
  /** Toggle bubble-only mute */
  setBubbleOnlyMute: (muted: boolean) => void;
  /** Switch TTS mode directly among bubble_only / fish_audio / gpt_sovits */
  setTtsMode: (mode: TtsMode) => void;
  /** Activate or deactivate temporary global F8/F9 shortcuts for a confirm prompt */
  setConfirmShortcutsActive: (active: boolean, promptId?: string) => void;
  /** Subscribe to global cursor updates */
  onCursorUpdate: (cb: (payload: CursorBroadcastPayload) => void) => () => void;
  /** Subscribe to desktop state changes (from Tray or Window Control) */
  onStateChange: (cb: (state: DesktopStateSnapshot) => void) => () => void;
  /** Subscribe to global F8/F9 confirm shortcut trigger */
  onConfirmShortcutTriggered: (cb: (choice: ConfirmChoice) => void) => () => void;
  /** Subscribe to camera/view reset command from System Tray */
  onResetView: (cb: () => void) => () => void;
  /** Subscribe on mainWindow for CSS render cloak during screenshot capture (zero HWND mutation) */
  onRenderCloak: (cb: (cloaked: boolean) => void) => () => void;
  /** Toggle or hide the independent chat input window */
  toggleInputWindow: () => void;
  hideInputWindow: () => void;
  /** Notify main process whether inputWindow currently holds unsent text or attachments (prevents accidental blur auto-close) */
  setInputDraftActive: (hasDraft: boolean) => void;
  /** Submit a chat message + attachments from inputWindow to mainWindow WS */
  submitChat: (payload: ChatSubmissionPayload) => void;
  /** Subscribe on mainWindow for chat submissions forwarded from inputWindow */
  onChatSubmitted: (cb: (payload: ChatSubmissionPayload) => void) => () => void;
  /** Read current clipboard image or text as a PendingAttachment */
  readClipboardAttachment: () => Promise<ClipboardReadResult>;
  /** Read local files by absolute paths into PendingAttachments */
  readLocalFiles: (filePaths: string[]) => Promise<LocalFilesReadResult>;
  /** Resolve native file path from a dropped DOM File via Electron webUtils */
  getPathForFile: (file: File) => string;
  /** Open inputWindow and pre-attach files dropped onto Kurisu's mainWindow */
  openInputWithFiles: (filePaths: string[]) => Promise<void>;
  /** Subscribe on inputWindow for incoming attachments pushed from main process (drops / screenshots) */
  onInputAttachmentsAdded: (
    cb: (payload: { attachments: PendingAttachment[]; warnings?: string[] }) => void
  ) => () => void;
  /** Subscribe on inputWindow when shown to focus the textarea */
  onInputFocus: (cb: () => void) => () => void;
  /** Start interactive full-screen / region screenshot capture */
  startScreenshotCapture: () => Promise<void>;
  /** Subscribe on snipWindow for initial screen frame */
  onSnipInit: (cb: (payload: SnipInitPayload) => void) => () => void;
  /** Complete or cancel screenshot selection from snipWindow */
  completeSnipSelection: (rect: SnipCropRect | null) => void;
  /** Open or close the Dual-Tab Persona & API Console window */
  openSettingsWindow: (tab?: SettingsTabName) => void;
  closeSettingsWindow: () => void;
  /** Subscribe inside settingsWindow when user clicks a specific tab from Tray */
  onSettingsSwitchTab: (cb: (tab: SettingsTabName) => void) => () => void;
  /** Fetch, save, list callable models, or test LLM API & slot settings via local core backend */
  getLlmSettings: () => Promise<LlmSettingsView>;
  saveLlmSettings: (payload: LlmSettingsSavePayload) => Promise<LlmSettingsView>;
  listLlmModels: (payload: Omit<LlmProbePayload, 'model'> & { model?: string }) => Promise<LlmModelsListResult>;
  testLlmSettings: (payload: LlmProbePayload) => Promise<LlmProbeResult>;
  /** Fetch, save/switch/import, or factory-reset Persona presets via local core backend */
  getPersonaSettings: () => Promise<PersonaSettingsView>;
  savePersonaSettings: (payload: PersonaSavePayload) => Promise<PersonaSettingsView>;
  resetPersonaSettings: () => Promise<PersonaSettingsView>;
  onPersonaChanged?: (cb: (view: PersonaSettingsView) => void) => () => void;
  /** Fetch, save, or live-test visual TTS & STT player settings via local core backend */
  getAudioSettings: () => Promise<AudioSettingsView>;
  saveAudioSettings: (payload: AudioSettingsSavePayload) => Promise<AudioSettingsView>;
  testAudioSettings: (payload: AudioTestPayload) => Promise<AudioTestResult>;
  /** Fetch, save, or probe Phase 5 STT settings via /api/settings/stt* */
  getSttSettings: () => Promise<SttSettingsView>;
  saveSttSettings: (payload: Partial<SttSettingsData>) => Promise<SttSettingsView>;
  testSttSettings: (payload?: Partial<SttSettingsData>) => Promise<SttTestResult>;
  /** Trigger PTT start/stop/toggle from inputWindow mic button or hotkey */
  sendSttPttCommand: (command: SttPttCommand) => void;
  /** Subscribe on mainWindow for PTT commands dispatched from global hotkey or inputWindow */
  onSttPttCommand: (cb: (command: SttPttCommand) => void) => () => void;
  /** Quick switch STT mode (off / auto / ptt) */
  setSttQuickMode: (mode: SttQuickMode) => void;
  /** Fetch, mutate, or export long-term memories (Facts / Episodes / Profile) via local core backend */
  getMemories: (query?: string) => Promise<MemoryListView>;
  mutateMemory: (payload: MemoryMutatePayload) => Promise<MemoryListView>;
  exportMemories: () => Promise<MemoryExportResult>;
  /** Fetch or save Phase 6 practical tools & security guardrails via /api/settings/tools */
  getToolsSettings: () => Promise<ToolsSettingsView>;
  saveToolsSettings: (payload: Partial<ToolsSettingsData>) => Promise<ToolsSettingsView>;
  /** Open the configured notes output directory (or allowed whitelist folder) in OS File Explorer */
  openToolsFolder: (dirPath: string) => Promise<OpenToolsFolderResult>;
  /** Open, toggle, or close the Amadeus Experiment Notebook frosted drawer window */
  openNotebookWindow: (opts?: NotebookOpenOptions) => void;
  toggleNotebookWindow: (opts?: NotebookOpenOptions) => void;
  closeNotebookWindow: () => void;
  onNotebookNavigate: (cb: (opts: NotebookOpenOptions) => void) => () => void;
  /** Notebook REST APIs (/api/notebook/*) */
  getNotebookArtifacts: (query?: string, limit?: number) => Promise<NotebookArtifactsListView>;
  getNotebookArtifactDetail: (artifactId: string) => Promise<NotebookArtifactDetailView>;
  mutateNotebookArtifact: (
    payload: NotebookArtifactMutatePayload
  ) => Promise<NotebookArtifactMutateResult>;
  getNotebookHistory: (query?: string, limit?: number) => Promise<NotebookHistoryView>;
  clearNotebookHistory: () => Promise<{ ok: boolean; error?: string }>;
  getNotebookTasks: () => Promise<NotebookTasksView>;
  mutateNotebookTodo: (payload: NotebookTodoMutatePayload) => Promise<NotebookTasksView>;
  mutateNotebookPomodoro: (payload: NotebookPomodoroMutatePayload) => Promise<NotebookTasksView>;
  /** MCP external tool dock settings & live handshake probe (/api/settings/mcp*) */
  getMcpSettings: () => Promise<McpSettingsView>;
  saveMcpSettings: (payload: McpSettingsSavePayload) => Promise<McpSettingsView>;
  probeMcpServer: (payload: McpProbePayload) => Promise<McpProbeResult>;
  /** Get/set trilingual UI & brain locale preference via /api/settings/locale */
  getLocaleSettings: () => Promise<LocaleSettingsView>;
  setLocalePreference: (
    preference: LocalePreference,
    syncBuiltinPersona?: boolean
  ) => Promise<LocaleSettingsView>;
  onLocaleChanged: (cb: (view: LocaleSettingsView) => void) => () => void;
  /** Report smoke-test status back to main process */
  reportSmokeStatus: (status: {
    ok: boolean;
    mocVersion: number;
    coreVersion: string;
    drawables: number;
    parameters: number;
    expressionsLoaded: number;
    motionsLoaded: number;
    physicsChains: number;
    fps: number;
    error?: string;
  }) => void;
}

export const IPC_CHANNELS = {
  GET_STATE: 'kurisu:get-state',
  SET_IGNORE_MOUSE: 'kurisu:set-ignore-mouse',
  REPORT_HOVER_HIT: 'kurisu:report-hover-hit',
  MOVE_WINDOW_BY: 'kurisu:move-window-by',
  START_WINDOW_DRAG: 'kurisu:start-window-drag',
  START_CAMERA_PAN: 'kurisu:start-camera-pan',
  END_WINDOW_DRAG: 'kurisu:end-window-drag',
  CAMERA_PAN_DELTA: 'kurisu:camera-pan-delta',
  PHYSICAL_DRAG_ENDED: 'kurisu:physical-drag-ended',
  SCALE_WINDOW: 'kurisu:scale-window',
  RESET_WINDOW_SIZE: 'kurisu:reset-window-size',
  RESET_VIEW: 'kurisu:reset-view',
  SET_RENDER_CLOAK: 'kurisu:set-render-cloak',
  APPLY_WINDOW_CONTROL: 'kurisu:apply-window-control',
  SET_FPS: 'kurisu:set-fps',
  SET_LOCKED: 'kurisu:set-locked',
  SET_COMPANION_THROUGH: 'kurisu:set-companion-through',
  SET_COMPANION_MODE: 'kurisu:set-companion-mode',
  SET_PROACTIVE_SCREEN: 'kurisu:set-proactive-screen',
  WAKE_FROM_HIBERNATE: 'kurisu:wake-from-hibernate',
  EXIT_COMPANION_MODE: 'kurisu:exit-companion-mode',
  SET_BUBBLE_MUTE: 'kurisu:set-bubble-mute',
  SET_TTS_MODE: 'kurisu:set-tts-mode',
  SET_CONFIRM_SHORTCUTS: 'kurisu:set-confirm-shortcuts',
  CURSOR_UPDATE: 'kurisu:cursor-update',
  STATE_CHANGED: 'kurisu:state-changed',
  CONFIRM_SHORTCUT_TRIGGERED: 'kurisu:confirm-shortcut-triggered',
  TOGGLE_INPUT_WINDOW: 'kurisu:toggle-input-window',
  HIDE_INPUT_WINDOW: 'kurisu:hide-input-window',
  SET_INPUT_DRAFT_ACTIVE: 'kurisu:set-input-draft-active',
  SUBMIT_CHAT: 'kurisu:submit-chat',
  CHAT_SUBMITTED: 'kurisu:chat-submitted',
  READ_CLIPBOARD_ATTACHMENT: 'kurisu:read-clipboard-attachment',
  READ_LOCAL_FILES: 'kurisu:read-local-files',
  OPEN_INPUT_WITH_FILES: 'kurisu:open-input-with-files',
  INPUT_ATTACHMENTS_ADDED: 'kurisu:input-attachments-added',
  INPUT_FOCUS: 'kurisu:input-focus',
  START_SCREENSHOT_CAPTURE: 'kurisu:start-screenshot-capture',
  SNIP_INIT: 'kurisu:snip-init',
  SNIP_COMPLETE: 'kurisu:snip-complete',
  OPEN_SETTINGS_WINDOW: 'kurisu:open-settings-window',
  CLOSE_SETTINGS_WINDOW: 'kurisu:close-settings-window',
  SETTINGS_SWITCH_TAB: 'kurisu:settings-switch-tab',
  GET_LLM_SETTINGS: 'kurisu:get-llm-settings',
  SAVE_LLM_SETTINGS: 'kurisu:save-llm-settings',
  LIST_LLM_MODELS: 'kurisu:list-llm-models',
  TEST_LLM_SETTINGS: 'kurisu:test-llm-settings',
  GET_PERSONA_SETTINGS: 'kurisu:get-persona-settings',
  SAVE_PERSONA_SETTINGS: 'kurisu:save-persona-settings',
  RESET_PERSONA_SETTINGS: 'kurisu:reset-persona-settings',
  PERSONA_CHANGED: 'kurisu:persona-changed',
  GET_AUDIO_SETTINGS: 'kurisu:get-audio-settings',
  SAVE_AUDIO_SETTINGS: 'kurisu:save-audio-settings',
  TEST_AUDIO_SETTINGS: 'kurisu:test-audio-settings',
  GET_STT_SETTINGS: 'kurisu:get-stt-settings',
  SAVE_STT_SETTINGS: 'kurisu:save-stt-settings',
  TEST_STT_SETTINGS: 'kurisu:test-stt-settings',
  STT_PTT_COMMAND: 'kurisu:stt-ptt-command',
  SET_STT_QUICK_MODE: 'kurisu:set-stt-quick-mode',
  GET_MEMORIES: 'kurisu:get-memories',
  MUTATE_MEMORY: 'kurisu:mutate-memory',
  EXPORT_MEMORIES: 'kurisu:export-memories',
  GET_TOOLS_SETTINGS: 'kurisu:get-tools-settings',
  SAVE_TOOLS_SETTINGS: 'kurisu:save-tools-settings',
  OPEN_TOOLS_FOLDER: 'kurisu:open-tools-folder',
  OPEN_NOTEBOOK_WINDOW: 'kurisu:open-notebook-window',
  TOGGLE_NOTEBOOK_WINDOW: 'kurisu:toggle-notebook-window',
  CLOSE_NOTEBOOK_WINDOW: 'kurisu:close-notebook-window',
  NOTEBOOK_NAVIGATE: 'kurisu:notebook-navigate',
  GET_NOTEBOOK_ARTIFACTS: 'kurisu:get-notebook-artifacts',
  GET_NOTEBOOK_ARTIFACT_DETAIL: 'kurisu:get-notebook-artifact-detail',
  MUTATE_NOTEBOOK_ARTIFACT: 'kurisu:mutate-notebook-artifact',
  GET_NOTEBOOK_HISTORY: 'kurisu:get-notebook-history',
  CLEAR_NOTEBOOK_HISTORY: 'kurisu:clear-notebook-history',
  GET_NOTEBOOK_TASKS: 'kurisu:get-notebook-tasks',
  MUTATE_NOTEBOOK_TODO: 'kurisu:mutate-notebook-todo',
  MUTATE_NOTEBOOK_POMODORO: 'kurisu:mutate-notebook-pomodoro',
  GET_MCP_SETTINGS: 'kurisu:get-mcp-settings',
  SAVE_MCP_SETTINGS: 'kurisu:save-mcp-settings',
  PROBE_MCP_SERVER: 'kurisu:probe-mcp-server',
  GET_LOCALE_SETTINGS: 'kurisu:get-locale-settings',
  SET_LOCALE_PREFERENCE: 'kurisu:set-locale-preference',
  LOCALE_CHANGED: 'kurisu:locale-changed',
  SMOKE_STATUS: 'kurisu:smoke-status'
} as const;
