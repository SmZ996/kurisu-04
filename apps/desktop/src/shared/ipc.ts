import type {
  AttachmentPayload,
  ConfirmChoice,
  FpsOption,
  TtsMode,
  WindowAction
} from './protocol';
import type { PendingAttachment } from './attachments';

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

export interface DesktopStateSnapshot {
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

export interface OpenToolsFolderResult {
  ok: boolean;
  path?: string;
  error?: string;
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
}

export interface PersonaSettingsView {
  ok: boolean;
  error?: string;
  active_preset_id: string;
  presets: PersonaPreset[];
  default_preset: PersonaPreset;
  live2d_protocol_preview: string;
}

export interface PersonaSavePayload {
  action: 'save_preset' | 'select_preset' | 'delete_preset' | 'import_preset';
  preset_id?: string;
  preset?: Partial<PersonaPreset>;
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
  SMOKE_STATUS: 'kurisu:smoke-status'
} as const;
