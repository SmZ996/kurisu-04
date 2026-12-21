import { contextBridge, ipcRenderer, webUtils } from 'electron';
import type {
  IPC_CHANNELS as IpcChannelsMap,
  AudioSettingsSavePayload,
  AudioSettingsView,
  AudioTestPayload,
  AudioTestResult,
  ChatSubmissionPayload,
  ClipboardReadResult,
  CursorBroadcastPayload,
  DesktopStateSnapshot,
  KurisuDesktopBridge,
  LlmModelsListResult,
  LlmProbePayload,
  LlmProbeResult,
  LlmSettingsSavePayload,
  LlmSettingsView,
  LocalFilesReadResult,
  MemoryExportResult,
  MemoryListView,
  MemoryMutatePayload,
  PersonaSavePayload,
  PersonaSettingsView,
  PhysicalDragEndedInfo,
  RendererHoverReport,
  SettingsTabName,
  SnipCropRect,
  SnipInitPayload,
  SttPttCommand,
  SttQuickMode,
  SttSettingsData,
  SttSettingsView,
  SttTestResult,
  OpenToolsFolderResult,
  ToolsSettingsData,
  ToolsSettingsView,
  NotebookOpenOptions,
  NotebookArtifactsListView,
  NotebookArtifactDetailView,
  NotebookArtifactMutatePayload,
  NotebookArtifactMutateResult,
  NotebookHistoryView,
  NotebookTasksView,
  NotebookTodoMutatePayload,
  NotebookPomodoroMutatePayload,
  McpSettingsView,
  McpSettingsSavePayload,
  McpProbePayload,
  McpProbeResult,
  LocaleSettingsView
} from '../shared/ipc';
import type { LocalePreference } from '../shared/i18n';
import type { PendingAttachment } from '../shared/attachments';
import type { ConfirmChoice, FpsOption, TtsMode, WindowAction } from '../shared/protocol';

/**
 * Self-contained channel map verified at compile time against `IPC_CHANNELS` so the
 * preload bundle runs cleanly inside Electron's `sandbox: true` VM (which prohibits
 * relative CommonJS `require('../shared/ipc')` filesystem loads).
 */
const CH = {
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
} as const satisfies typeof IpcChannelsMap;

/**
 * Closure-private allowlist of native file paths explicitly resolved from user-dropped
 * OS `File` objects via `webUtils.getPathForFile(file)`. Renderer scripts cannot forge
 * arbitrary filesystem paths into `readLocalFiles` or `openInputWithFiles`.
 */
const MAX_AUTHORIZED_DROPPED_FILES = 256;
const authorizedDroppedPaths = new Set<string>();

function rememberAuthorizedDroppedPath(resolvedPath: string): void {
  const trimmed = resolvedPath.trim();
  if (!trimmed) return;
  if (authorizedDroppedPaths.size >= MAX_AUTHORIZED_DROPPED_FILES && !authorizedDroppedPaths.has(trimmed)) {
    const oldest = authorizedDroppedPaths.values().next().value;
    if (oldest !== undefined) {
      authorizedDroppedPaths.delete(oldest);
    }
  }
  authorizedDroppedPaths.add(trimmed);
}

function filterAuthorizedDroppedPaths(filePaths: unknown): {
  allowed: string[];
  blockedCount: number;
} {
  if (!Array.isArray(filePaths)) {
    return { allowed: [], blockedCount: 0 };
  }
  const allowed: string[] = [];
  let blockedCount = 0;
  for (const item of filePaths) {
    if (typeof item !== 'string' || !item.trim()) continue;
    const candidate = item.trim();
    if (authorizedDroppedPaths.has(candidate)) {
      allowed.push(candidate);
    } else {
      blockedCount += 1;
    }
  }
  return { allowed, blockedCount };
}

const bridge: KurisuDesktopBridge = {
  getState: () => ipcRenderer.invoke(CH.GET_STATE) as Promise<DesktopStateSnapshot>,

  setIgnoreMouseEvents: (ignore: boolean) => {
    ipcRenderer.send(CH.SET_IGNORE_MOUSE, ignore);
  },

  reportHoverHitTest: (report: RendererHoverReport) => {
    ipcRenderer.send(CH.REPORT_HOVER_HIT, report);
  },

  moveWindowBy: (dx: number, dy: number) => {
    ipcRenderer.send(CH.MOVE_WINDOW_BY, dx, dy);
  },

  startWindowDrag: () => ipcRenderer.invoke(CH.START_WINDOW_DRAG) as Promise<boolean>,

  startCameraPan: () => ipcRenderer.invoke(CH.START_CAMERA_PAN) as Promise<boolean>,

  endWindowDrag: () => {
    ipcRenderer.send(CH.END_WINDOW_DRAG);
  },

  onPhysicalCameraPanDelta: (cb: (delta: { dx: number; dy: number }) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, delta: { dx: number; dy: number }) => {
      cb(delta);
    };
    ipcRenderer.on(CH.CAMERA_PAN_DELTA, listener);
    return () => ipcRenderer.removeListener(CH.CAMERA_PAN_DELTA, listener);
  },

  onPhysicalDragEnded: (cb: (info: PhysicalDragEndedInfo) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, info: PhysicalDragEndedInfo) => {
      cb(info);
    };
    ipcRenderer.on(CH.PHYSICAL_DRAG_ENDED, listener);
    return () => ipcRenderer.removeListener(CH.PHYSICAL_DRAG_ENDED, listener);
  },

  scaleWindow: (factor: number) => {
    ipcRenderer.send(CH.SCALE_WINDOW, factor);
  },

  resetWindowSize: () => {
    ipcRenderer.send(CH.RESET_WINDOW_SIZE);
  },

  applyWindowControl: (action: WindowAction, fps?: FpsOption) => {
    ipcRenderer.send(CH.APPLY_WINDOW_CONTROL, action, fps);
  },

  setFps: (fps: FpsOption) => {
    ipcRenderer.send(CH.SET_FPS, fps);
  },

  setLockedClickThrough: (locked: boolean) => {
    ipcRenderer.send(CH.SET_LOCKED, locked);
  },

  setCompanionClickThrough: (active: boolean) => {
    ipcRenderer.send(CH.SET_COMPANION_THROUGH, active);
  },

  setCompanionMode: (active: boolean) => {
    ipcRenderer.send(CH.SET_COMPANION_MODE, active);
  },

  setProactiveScreen: (enabled: boolean) => {
    ipcRenderer.send(CH.SET_PROACTIVE_SCREEN, enabled);
  },

  wakeFromHibernate: () => {
    ipcRenderer.send(CH.WAKE_FROM_HIBERNATE);
  },

  exitCompanionMode: () => {
    ipcRenderer.send(CH.EXIT_COMPANION_MODE);
  },

  setBubbleOnlyMute: (muted: boolean) => {
    ipcRenderer.send(CH.SET_BUBBLE_MUTE, muted);
  },

  setTtsMode: (mode: TtsMode) => {
    ipcRenderer.send(CH.SET_TTS_MODE, mode);
  },

  setConfirmShortcutsActive: (active: boolean, promptId?: string) => {
    ipcRenderer.send(CH.SET_CONFIRM_SHORTCUTS, active, promptId);
  },

  onCursorUpdate: (cb: (payload: CursorBroadcastPayload) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: CursorBroadcastPayload) => {
      cb(payload);
    };
    ipcRenderer.on(CH.CURSOR_UPDATE, listener);
    return () => ipcRenderer.removeListener(CH.CURSOR_UPDATE, listener);
  },

  onStateChange: (cb: (state: DesktopStateSnapshot) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, state: DesktopStateSnapshot) => {
      cb(state);
    };
    ipcRenderer.on(CH.STATE_CHANGED, listener);
    return () => ipcRenderer.removeListener(CH.STATE_CHANGED, listener);
  },

  onConfirmShortcutTriggered: (cb: (choice: ConfirmChoice) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, choice: ConfirmChoice) => {
      cb(choice);
    };
    ipcRenderer.on(CH.CONFIRM_SHORTCUT_TRIGGERED, listener);
    return () => ipcRenderer.removeListener(CH.CONFIRM_SHORTCUT_TRIGGERED, listener);
  },

  onResetView: (cb: () => void) => {
    const listener = () => cb();
    ipcRenderer.on(CH.RESET_VIEW, listener);
    return () => ipcRenderer.removeListener(CH.RESET_VIEW, listener);
  },

  onRenderCloak: (cb: (cloaked: boolean) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, cloaked: boolean) => {
      cb(Boolean(cloaked));
    };
    ipcRenderer.on(CH.SET_RENDER_CLOAK, listener);
    return () => ipcRenderer.removeListener(CH.SET_RENDER_CLOAK, listener);
  },

  toggleInputWindow: () => {
    ipcRenderer.send(CH.TOGGLE_INPUT_WINDOW);
  },

  hideInputWindow: () => {
    ipcRenderer.send(CH.HIDE_INPUT_WINDOW);
  },

  setInputDraftActive: (hasDraft: boolean) => {
    ipcRenderer.send(CH.SET_INPUT_DRAFT_ACTIVE, Boolean(hasDraft));
  },

  submitChat: (payload: ChatSubmissionPayload) => {
    ipcRenderer.send(CH.SUBMIT_CHAT, payload);
  },

  onChatSubmitted: (cb: (payload: ChatSubmissionPayload) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: ChatSubmissionPayload) => {
      cb(payload);
    };
    ipcRenderer.on(CH.CHAT_SUBMITTED, listener);
    return () => ipcRenderer.removeListener(CH.CHAT_SUBMITTED, listener);
  },

  readClipboardAttachment: () =>
    ipcRenderer.invoke(CH.READ_CLIPBOARD_ATTACHMENT) as Promise<ClipboardReadResult>,

  readLocalFiles: (filePaths: string[]) => {
    const { allowed, blockedCount } = filterAuthorizedDroppedPaths(filePaths);
    if (allowed.length === 0 && blockedCount > 0) {
      return Promise.resolve({
        attachments: [],
        warnings: ['已拦截未经用户拖放授权的本地文件路径访问']
      });
    }
    return (ipcRenderer.invoke(CH.READ_LOCAL_FILES, allowed) as Promise<LocalFilesReadResult>).then(
      (res) =>
        blockedCount > 0
          ? {
              attachments: res.attachments,
              warnings: [...res.warnings, `已忽略 ${blockedCount} 个未授权文件路径`]
            }
          : res
    );
  },

  getPathForFile: (file: File) => {
    try {
      const resolvedPath = webUtils.getPathForFile(file) || '';
      if (resolvedPath) {
        rememberAuthorizedDroppedPath(resolvedPath);
      }
      return resolvedPath;
    } catch {
      return '';
    }
  },

  openInputWithFiles: (filePaths: string[]) => {
    const { allowed } = filterAuthorizedDroppedPaths(filePaths);
    if (allowed.length === 0) {
      return Promise.resolve();
    }
    return ipcRenderer.invoke(CH.OPEN_INPUT_WITH_FILES, allowed) as Promise<void>;
  },

  onInputAttachmentsAdded: (
    cb: (payload: { attachments: PendingAttachment[]; warnings?: string[] }) => void
  ) => {
    const listener = (
      _event: Electron.IpcRendererEvent,
      payload: { attachments: PendingAttachment[]; warnings?: string[] }
    ) => {
      cb(payload);
    };
    ipcRenderer.on(CH.INPUT_ATTACHMENTS_ADDED, listener);
    return () => ipcRenderer.removeListener(CH.INPUT_ATTACHMENTS_ADDED, listener);
  },

  onInputFocus: (cb: () => void) => {
    const listener = () => cb();
    ipcRenderer.on(CH.INPUT_FOCUS, listener);
    return () => ipcRenderer.removeListener(CH.INPUT_FOCUS, listener);
  },

  startScreenshotCapture: () =>
    ipcRenderer.invoke(CH.START_SCREENSHOT_CAPTURE) as Promise<void>,

  onSnipInit: (cb: (payload: SnipInitPayload) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: SnipInitPayload) => {
      cb(payload);
    };
    ipcRenderer.on(CH.SNIP_INIT, listener);
    return () => ipcRenderer.removeListener(CH.SNIP_INIT, listener);
  },

  completeSnipSelection: (rect: SnipCropRect | null) => {
    ipcRenderer.send(CH.SNIP_COMPLETE, rect);
  },

  openSettingsWindow: (tab?: SettingsTabName) => {
    ipcRenderer.send(CH.OPEN_SETTINGS_WINDOW, tab);
  },

  closeSettingsWindow: () => {
    ipcRenderer.send(CH.CLOSE_SETTINGS_WINDOW);
  },

  onSettingsSwitchTab: (cb: (tab: SettingsTabName) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, tab: SettingsTabName) => {
      cb(tab);
    };
    ipcRenderer.on(CH.SETTINGS_SWITCH_TAB, listener);
    return () => ipcRenderer.removeListener(CH.SETTINGS_SWITCH_TAB, listener);
  },

  getLlmSettings: () => ipcRenderer.invoke(CH.GET_LLM_SETTINGS) as Promise<LlmSettingsView>,

  saveLlmSettings: (payload: LlmSettingsSavePayload) =>
    ipcRenderer.invoke(CH.SAVE_LLM_SETTINGS, payload) as Promise<LlmSettingsView>,

  listLlmModels: (payload) =>
    ipcRenderer.invoke(CH.LIST_LLM_MODELS, payload) as Promise<LlmModelsListResult>,

  testLlmSettings: (payload: LlmProbePayload) =>
    ipcRenderer.invoke(CH.TEST_LLM_SETTINGS, payload) as Promise<LlmProbeResult>,

  getPersonaSettings: () =>
    ipcRenderer.invoke(CH.GET_PERSONA_SETTINGS) as Promise<PersonaSettingsView>,

  savePersonaSettings: (payload: PersonaSavePayload) =>
    ipcRenderer.invoke(CH.SAVE_PERSONA_SETTINGS, payload) as Promise<PersonaSettingsView>,

  resetPersonaSettings: () =>
    ipcRenderer.invoke(CH.RESET_PERSONA_SETTINGS) as Promise<PersonaSettingsView>,

  onPersonaChanged: (cb: (view: PersonaSettingsView) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, view: PersonaSettingsView) => {
      cb(view);
    };
    ipcRenderer.on(CH.PERSONA_CHANGED, listener);
    return () => ipcRenderer.removeListener(CH.PERSONA_CHANGED, listener);
  },

  getAudioSettings: () => ipcRenderer.invoke(CH.GET_AUDIO_SETTINGS) as Promise<AudioSettingsView>,

  saveAudioSettings: (payload: AudioSettingsSavePayload) =>
    ipcRenderer.invoke(CH.SAVE_AUDIO_SETTINGS, payload) as Promise<AudioSettingsView>,

  testAudioSettings: (payload: AudioTestPayload) =>
    ipcRenderer.invoke(CH.TEST_AUDIO_SETTINGS, payload) as Promise<AudioTestResult>,

  getSttSettings: () => ipcRenderer.invoke(CH.GET_STT_SETTINGS) as Promise<SttSettingsView>,

  saveSttSettings: (payload: Partial<SttSettingsData>) =>
    ipcRenderer.invoke(CH.SAVE_STT_SETTINGS, payload) as Promise<SttSettingsView>,

  testSttSettings: (payload?: Partial<SttSettingsData>) =>
    ipcRenderer.invoke(CH.TEST_STT_SETTINGS, payload) as Promise<SttTestResult>,

  sendSttPttCommand: (command: SttPttCommand) => {
    ipcRenderer.send(CH.STT_PTT_COMMAND, command);
  },

  onSttPttCommand: (cb: (command: SttPttCommand) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, command: SttPttCommand) => {
      cb(command);
    };
    ipcRenderer.on(CH.STT_PTT_COMMAND, listener);
    return () => ipcRenderer.removeListener(CH.STT_PTT_COMMAND, listener);
  },

  setSttQuickMode: (mode: SttQuickMode) => {
    ipcRenderer.send(CH.SET_STT_QUICK_MODE, mode);
  },

  getMemories: (query?: string) =>
    ipcRenderer.invoke(CH.GET_MEMORIES, query) as Promise<MemoryListView>,

  mutateMemory: (payload: MemoryMutatePayload) =>
    ipcRenderer.invoke(CH.MUTATE_MEMORY, payload) as Promise<MemoryListView>,

  exportMemories: () => ipcRenderer.invoke(CH.EXPORT_MEMORIES) as Promise<MemoryExportResult>,

  getToolsSettings: () => ipcRenderer.invoke(CH.GET_TOOLS_SETTINGS) as Promise<ToolsSettingsView>,

  saveToolsSettings: (payload: Partial<ToolsSettingsData>) =>
    ipcRenderer.invoke(CH.SAVE_TOOLS_SETTINGS, payload) as Promise<ToolsSettingsView>,

  openToolsFolder: (dirPath: string) =>
    ipcRenderer.invoke(CH.OPEN_TOOLS_FOLDER, dirPath) as Promise<OpenToolsFolderResult>,

  openNotebookWindow: (opts?: NotebookOpenOptions) => {
    ipcRenderer.send(CH.OPEN_NOTEBOOK_WINDOW, opts);
  },

  toggleNotebookWindow: (opts?: NotebookOpenOptions) => {
    ipcRenderer.send(CH.TOGGLE_NOTEBOOK_WINDOW, opts);
  },

  closeNotebookWindow: () => {
    ipcRenderer.send(CH.CLOSE_NOTEBOOK_WINDOW);
  },

  onNotebookNavigate: (cb: (opts: NotebookOpenOptions) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, opts: NotebookOpenOptions) => {
      cb(opts);
    };
    ipcRenderer.on(CH.NOTEBOOK_NAVIGATE, listener);
    return () => ipcRenderer.removeListener(CH.NOTEBOOK_NAVIGATE, listener);
  },

  getNotebookArtifacts: (query?: string, limit?: number) =>
    ipcRenderer.invoke(CH.GET_NOTEBOOK_ARTIFACTS, query, limit) as Promise<NotebookArtifactsListView>,

  getNotebookArtifactDetail: (artifactId: string) =>
    ipcRenderer.invoke(CH.GET_NOTEBOOK_ARTIFACT_DETAIL, artifactId) as Promise<NotebookArtifactDetailView>,

  mutateNotebookArtifact: (payload: NotebookArtifactMutatePayload) =>
    ipcRenderer.invoke(CH.MUTATE_NOTEBOOK_ARTIFACT, payload) as Promise<NotebookArtifactMutateResult>,

  getNotebookHistory: (query?: string, limit?: number) =>
    ipcRenderer.invoke(CH.GET_NOTEBOOK_HISTORY, query, limit) as Promise<NotebookHistoryView>,

  clearNotebookHistory: () =>
    ipcRenderer.invoke(CH.CLEAR_NOTEBOOK_HISTORY) as Promise<{
      ok: boolean;
      error?: string;
    }>,

  getNotebookTasks: () => ipcRenderer.invoke(CH.GET_NOTEBOOK_TASKS) as Promise<NotebookTasksView>,

  mutateNotebookTodo: (payload: NotebookTodoMutatePayload) =>
    ipcRenderer.invoke(CH.MUTATE_NOTEBOOK_TODO, payload) as Promise<NotebookTasksView>,

  mutateNotebookPomodoro: (payload: NotebookPomodoroMutatePayload) =>
    ipcRenderer.invoke(CH.MUTATE_NOTEBOOK_POMODORO, payload) as Promise<NotebookTasksView>,

  getMcpSettings: () => ipcRenderer.invoke(CH.GET_MCP_SETTINGS) as Promise<McpSettingsView>,

  saveMcpSettings: (payload: McpSettingsSavePayload) =>
    ipcRenderer.invoke(CH.SAVE_MCP_SETTINGS, payload) as Promise<McpSettingsView>,

  probeMcpServer: (payload: McpProbePayload) =>
    ipcRenderer.invoke(CH.PROBE_MCP_SERVER, payload) as Promise<McpProbeResult>,

  getLocaleSettings: () => ipcRenderer.invoke(CH.GET_LOCALE_SETTINGS) as Promise<LocaleSettingsView>,

  setLocalePreference: (preference: LocalePreference, syncBuiltinPersona = true) =>
    ipcRenderer.invoke(
      CH.SET_LOCALE_PREFERENCE,
      preference,
      syncBuiltinPersona
    ) as Promise<LocaleSettingsView>,

  onLocaleChanged: (cb: (view: LocaleSettingsView) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, view: LocaleSettingsView) => {
      cb(view);
    };
    ipcRenderer.on(CH.LOCALE_CHANGED, listener);
    return () => ipcRenderer.removeListener(CH.LOCALE_CHANGED, listener);
  },

  reportSmokeStatus: (status) => {
    ipcRenderer.send(CH.SMOKE_STATUS, status);
  }
};

contextBridge.exposeInMainWorld('kurisuDesktop', bridge);
