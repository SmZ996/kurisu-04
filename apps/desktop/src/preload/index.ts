import { contextBridge, ipcRenderer, webUtils } from 'electron';
import {
  IPC_CHANNELS,
  type AudioSettingsSavePayload,
  type AudioSettingsView,
  type AudioTestPayload,
  type AudioTestResult,
  type ChatSubmissionPayload,
  type ClipboardReadResult,
  type CursorBroadcastPayload,
  type DesktopStateSnapshot,
  type KurisuDesktopBridge,
  type LlmModelsListResult,
  type LlmProbePayload,
  type LlmProbeResult,
  type LlmSettingsSavePayload,
  type LlmSettingsView,
  type LocalFilesReadResult,
  type MemoryExportResult,
  type MemoryListView,
  type MemoryMutatePayload,
  type PersonaSavePayload,
  type PersonaSettingsView,
  type PhysicalDragEndedInfo,
  type RendererHoverReport,
  type SettingsTabName,
  type SnipCropRect,
  type SnipInitPayload,
  type SttPttCommand,
  type SttQuickMode,
  type SttSettingsData,
  type SttSettingsView,
  type SttTestResult,
  type OpenToolsFolderResult,
  type ToolsSettingsData,
  type ToolsSettingsView,
  type NotebookOpenOptions,
  type NotebookArtifactsListView,
  type NotebookArtifactDetailView,
  type NotebookArtifactMutatePayload,
  type NotebookArtifactMutateResult,
  type NotebookHistoryView,
  type NotebookTasksView,
  type NotebookTodoMutatePayload,
  type NotebookPomodoroMutatePayload,
  type McpSettingsView,
  type McpSettingsSavePayload,
  type McpProbePayload,
  type McpProbeResult,
  type LocaleSettingsView
} from '../shared/ipc';
import type { LocalePreference } from '../shared/i18n';
import type { PendingAttachment } from '../shared/attachments';
import type { ConfirmChoice, FpsOption, TtsMode, WindowAction } from '../shared/protocol';

const bridge: KurisuDesktopBridge = {
  getState: () => ipcRenderer.invoke(IPC_CHANNELS.GET_STATE) as Promise<DesktopStateSnapshot>,

  setIgnoreMouseEvents: (ignore: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_IGNORE_MOUSE, ignore);
  },

  reportHoverHitTest: (report: RendererHoverReport) => {
    ipcRenderer.send(IPC_CHANNELS.REPORT_HOVER_HIT, report);
  },

  moveWindowBy: (dx: number, dy: number) => {
    ipcRenderer.send(IPC_CHANNELS.MOVE_WINDOW_BY, dx, dy);
  },

  startWindowDrag: () =>
    ipcRenderer.invoke(IPC_CHANNELS.START_WINDOW_DRAG) as Promise<boolean>,

  startCameraPan: () =>
    ipcRenderer.invoke(IPC_CHANNELS.START_CAMERA_PAN) as Promise<boolean>,

  endWindowDrag: () => {
    ipcRenderer.send(IPC_CHANNELS.END_WINDOW_DRAG);
  },

  onPhysicalCameraPanDelta: (cb: (delta: { dx: number; dy: number }) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, delta: { dx: number; dy: number }) => {
      cb(delta);
    };
    ipcRenderer.on(IPC_CHANNELS.CAMERA_PAN_DELTA, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.CAMERA_PAN_DELTA, listener);
  },

  onPhysicalDragEnded: (cb: (info: PhysicalDragEndedInfo) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, info: PhysicalDragEndedInfo) => {
      cb(info);
    };
    ipcRenderer.on(IPC_CHANNELS.PHYSICAL_DRAG_ENDED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.PHYSICAL_DRAG_ENDED, listener);
  },

  scaleWindow: (factor: number) => {
    ipcRenderer.send(IPC_CHANNELS.SCALE_WINDOW, factor);
  },

  resetWindowSize: () => {
    ipcRenderer.send(IPC_CHANNELS.RESET_WINDOW_SIZE);
  },

  applyWindowControl: (action: WindowAction, fps?: FpsOption) => {
    ipcRenderer.send(IPC_CHANNELS.APPLY_WINDOW_CONTROL, action, fps);
  },

  setFps: (fps: FpsOption) => {
    ipcRenderer.send(IPC_CHANNELS.SET_FPS, fps);
  },

  setLockedClickThrough: (locked: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_LOCKED, locked);
  },

  setCompanionClickThrough: (active: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_COMPANION_THROUGH, active);
  },

  setCompanionMode: (active: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_COMPANION_MODE, active);
  },

  setProactiveScreen: (enabled: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_PROACTIVE_SCREEN, enabled);
  },

  wakeFromHibernate: () => {
    ipcRenderer.send(IPC_CHANNELS.WAKE_FROM_HIBERNATE);
  },

  exitCompanionMode: () => {
    ipcRenderer.send(IPC_CHANNELS.EXIT_COMPANION_MODE);
  },

  setBubbleOnlyMute: (muted: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_BUBBLE_MUTE, muted);
  },

  setTtsMode: (mode: TtsMode) => {
    ipcRenderer.send(IPC_CHANNELS.SET_TTS_MODE, mode);
  },

  setConfirmShortcutsActive: (active: boolean, promptId?: string) => {
    ipcRenderer.send(IPC_CHANNELS.SET_CONFIRM_SHORTCUTS, active, promptId);
  },

  onCursorUpdate: (cb: (payload: CursorBroadcastPayload) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: CursorBroadcastPayload) => {
      cb(payload);
    };
    ipcRenderer.on(IPC_CHANNELS.CURSOR_UPDATE, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.CURSOR_UPDATE, listener);
  },

  onStateChange: (cb: (state: DesktopStateSnapshot) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, state: DesktopStateSnapshot) => {
      cb(state);
    };
    ipcRenderer.on(IPC_CHANNELS.STATE_CHANGED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.STATE_CHANGED, listener);
  },

  onConfirmShortcutTriggered: (cb: (choice: ConfirmChoice) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, choice: ConfirmChoice) => {
      cb(choice);
    };
    ipcRenderer.on(IPC_CHANNELS.CONFIRM_SHORTCUT_TRIGGERED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.CONFIRM_SHORTCUT_TRIGGERED, listener);
  },

  onResetView: (cb: () => void) => {
    const listener = () => cb();
    ipcRenderer.on(IPC_CHANNELS.RESET_VIEW, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.RESET_VIEW, listener);
  },

  onRenderCloak: (cb: (cloaked: boolean) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, cloaked: boolean) => {
      cb(Boolean(cloaked));
    };
    ipcRenderer.on(IPC_CHANNELS.SET_RENDER_CLOAK, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.SET_RENDER_CLOAK, listener);
  },

  toggleInputWindow: () => {
    ipcRenderer.send(IPC_CHANNELS.TOGGLE_INPUT_WINDOW);
  },

  hideInputWindow: () => {
    ipcRenderer.send(IPC_CHANNELS.HIDE_INPUT_WINDOW);
  },

  setInputDraftActive: (hasDraft: boolean) => {
    ipcRenderer.send(IPC_CHANNELS.SET_INPUT_DRAFT_ACTIVE, Boolean(hasDraft));
  },

  submitChat: (payload: ChatSubmissionPayload) => {
    ipcRenderer.send(IPC_CHANNELS.SUBMIT_CHAT, payload);
  },

  onChatSubmitted: (cb: (payload: ChatSubmissionPayload) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: ChatSubmissionPayload) => {
      cb(payload);
    };
    ipcRenderer.on(IPC_CHANNELS.CHAT_SUBMITTED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.CHAT_SUBMITTED, listener);
  },

  readClipboardAttachment: () =>
    ipcRenderer.invoke(IPC_CHANNELS.READ_CLIPBOARD_ATTACHMENT) as Promise<ClipboardReadResult>,

  readLocalFiles: (filePaths: string[]) =>
    ipcRenderer.invoke(IPC_CHANNELS.READ_LOCAL_FILES, filePaths) as Promise<LocalFilesReadResult>,

  getPathForFile: (file: File) => {
    try {
      return webUtils.getPathForFile(file) || '';
    } catch {
      return '';
    }
  },

  openInputWithFiles: (filePaths: string[]) =>
    ipcRenderer.invoke(IPC_CHANNELS.OPEN_INPUT_WITH_FILES, filePaths) as Promise<void>,

  onInputAttachmentsAdded: (
    cb: (payload: { attachments: PendingAttachment[]; warnings?: string[] }) => void
  ) => {
    const listener = (
      _event: Electron.IpcRendererEvent,
      payload: { attachments: PendingAttachment[]; warnings?: string[] }
    ) => {
      cb(payload);
    };
    ipcRenderer.on(IPC_CHANNELS.INPUT_ATTACHMENTS_ADDED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.INPUT_ATTACHMENTS_ADDED, listener);
  },

  onInputFocus: (cb: () => void) => {
    const listener = () => cb();
    ipcRenderer.on(IPC_CHANNELS.INPUT_FOCUS, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.INPUT_FOCUS, listener);
  },

  startScreenshotCapture: () =>
    ipcRenderer.invoke(IPC_CHANNELS.START_SCREENSHOT_CAPTURE) as Promise<void>,

  onSnipInit: (cb: (payload: SnipInitPayload) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, payload: SnipInitPayload) => {
      cb(payload);
    };
    ipcRenderer.on(IPC_CHANNELS.SNIP_INIT, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.SNIP_INIT, listener);
  },

  completeSnipSelection: (rect: SnipCropRect | null) => {
    ipcRenderer.send(IPC_CHANNELS.SNIP_COMPLETE, rect);
  },

  openSettingsWindow: (tab?: SettingsTabName) => {
    ipcRenderer.send(IPC_CHANNELS.OPEN_SETTINGS_WINDOW, tab);
  },

  closeSettingsWindow: () => {
    ipcRenderer.send(IPC_CHANNELS.CLOSE_SETTINGS_WINDOW);
  },

  onSettingsSwitchTab: (cb: (tab: SettingsTabName) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, tab: SettingsTabName) => {
      cb(tab);
    };
    ipcRenderer.on(IPC_CHANNELS.SETTINGS_SWITCH_TAB, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.SETTINGS_SWITCH_TAB, listener);
  },

  getLlmSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_LLM_SETTINGS) as Promise<LlmSettingsView>,

  saveLlmSettings: (payload: LlmSettingsSavePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.SAVE_LLM_SETTINGS, payload) as Promise<LlmSettingsView>,

  listLlmModels: (payload) =>
    ipcRenderer.invoke(IPC_CHANNELS.LIST_LLM_MODELS, payload) as Promise<LlmModelsListResult>,

  testLlmSettings: (payload: LlmProbePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.TEST_LLM_SETTINGS, payload) as Promise<LlmProbeResult>,

  getPersonaSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_PERSONA_SETTINGS) as Promise<PersonaSettingsView>,

  savePersonaSettings: (payload: PersonaSavePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.SAVE_PERSONA_SETTINGS, payload) as Promise<PersonaSettingsView>,

  resetPersonaSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.RESET_PERSONA_SETTINGS) as Promise<PersonaSettingsView>,

  onPersonaChanged: (cb: (view: PersonaSettingsView) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, view: PersonaSettingsView) => {
      cb(view);
    };
    ipcRenderer.on(IPC_CHANNELS.PERSONA_CHANGED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.PERSONA_CHANGED, listener);
  },

  getAudioSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_AUDIO_SETTINGS) as Promise<AudioSettingsView>,

  saveAudioSettings: (payload: AudioSettingsSavePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.SAVE_AUDIO_SETTINGS, payload) as Promise<AudioSettingsView>,

  testAudioSettings: (payload: AudioTestPayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.TEST_AUDIO_SETTINGS, payload) as Promise<AudioTestResult>,

  getSttSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_STT_SETTINGS) as Promise<SttSettingsView>,

  saveSttSettings: (payload: Partial<SttSettingsData>) =>
    ipcRenderer.invoke(IPC_CHANNELS.SAVE_STT_SETTINGS, payload) as Promise<SttSettingsView>,

  testSttSettings: (payload?: Partial<SttSettingsData>) =>
    ipcRenderer.invoke(IPC_CHANNELS.TEST_STT_SETTINGS, payload) as Promise<SttTestResult>,

  sendSttPttCommand: (command: SttPttCommand) => {
    ipcRenderer.send(IPC_CHANNELS.STT_PTT_COMMAND, command);
  },

  onSttPttCommand: (cb: (command: SttPttCommand) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, command: SttPttCommand) => {
      cb(command);
    };
    ipcRenderer.on(IPC_CHANNELS.STT_PTT_COMMAND, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.STT_PTT_COMMAND, listener);
  },

  setSttQuickMode: (mode: SttQuickMode) => {
    ipcRenderer.send(IPC_CHANNELS.SET_STT_QUICK_MODE, mode);
  },

  getMemories: (query?: string) =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_MEMORIES, query) as Promise<MemoryListView>,

  mutateMemory: (payload: MemoryMutatePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.MUTATE_MEMORY, payload) as Promise<MemoryListView>,

  exportMemories: () =>
    ipcRenderer.invoke(IPC_CHANNELS.EXPORT_MEMORIES) as Promise<MemoryExportResult>,

  getToolsSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_TOOLS_SETTINGS) as Promise<ToolsSettingsView>,

  saveToolsSettings: (payload: Partial<ToolsSettingsData>) =>
    ipcRenderer.invoke(IPC_CHANNELS.SAVE_TOOLS_SETTINGS, payload) as Promise<ToolsSettingsView>,

  openToolsFolder: (dirPath: string) =>
    ipcRenderer.invoke(IPC_CHANNELS.OPEN_TOOLS_FOLDER, dirPath) as Promise<OpenToolsFolderResult>,

  openNotebookWindow: (opts?: NotebookOpenOptions) => {
    ipcRenderer.send(IPC_CHANNELS.OPEN_NOTEBOOK_WINDOW, opts);
  },

  toggleNotebookWindow: (opts?: NotebookOpenOptions) => {
    ipcRenderer.send(IPC_CHANNELS.TOGGLE_NOTEBOOK_WINDOW, opts);
  },

  closeNotebookWindow: () => {
    ipcRenderer.send(IPC_CHANNELS.CLOSE_NOTEBOOK_WINDOW);
  },

  onNotebookNavigate: (cb: (opts: NotebookOpenOptions) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, opts: NotebookOpenOptions) => {
      cb(opts);
    };
    ipcRenderer.on(IPC_CHANNELS.NOTEBOOK_NAVIGATE, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.NOTEBOOK_NAVIGATE, listener);
  },

  getNotebookArtifacts: (query?: string, limit?: number) =>
    ipcRenderer.invoke(
      IPC_CHANNELS.GET_NOTEBOOK_ARTIFACTS,
      query,
      limit
    ) as Promise<NotebookArtifactsListView>,

  getNotebookArtifactDetail: (artifactId: string) =>
    ipcRenderer.invoke(
      IPC_CHANNELS.GET_NOTEBOOK_ARTIFACT_DETAIL,
      artifactId
    ) as Promise<NotebookArtifactDetailView>,

  mutateNotebookArtifact: (payload: NotebookArtifactMutatePayload) =>
    ipcRenderer.invoke(
      IPC_CHANNELS.MUTATE_NOTEBOOK_ARTIFACT,
      payload
    ) as Promise<NotebookArtifactMutateResult>,

  getNotebookHistory: (query?: string, limit?: number) =>
    ipcRenderer.invoke(
      IPC_CHANNELS.GET_NOTEBOOK_HISTORY,
      query,
      limit
    ) as Promise<NotebookHistoryView>,

  clearNotebookHistory: () =>
    ipcRenderer.invoke(IPC_CHANNELS.CLEAR_NOTEBOOK_HISTORY) as Promise<{
      ok: boolean;
      error?: string;
    }>,

  getNotebookTasks: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_NOTEBOOK_TASKS) as Promise<NotebookTasksView>,

  mutateNotebookTodo: (payload: NotebookTodoMutatePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.MUTATE_NOTEBOOK_TODO, payload) as Promise<NotebookTasksView>,

  mutateNotebookPomodoro: (payload: NotebookPomodoroMutatePayload) =>
    ipcRenderer.invoke(
      IPC_CHANNELS.MUTATE_NOTEBOOK_POMODORO,
      payload
    ) as Promise<NotebookTasksView>,

  getMcpSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_MCP_SETTINGS) as Promise<McpSettingsView>,

  saveMcpSettings: (payload: McpSettingsSavePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.SAVE_MCP_SETTINGS, payload) as Promise<McpSettingsView>,

  probeMcpServer: (payload: McpProbePayload) =>
    ipcRenderer.invoke(IPC_CHANNELS.PROBE_MCP_SERVER, payload) as Promise<McpProbeResult>,

  getLocaleSettings: () =>
    ipcRenderer.invoke(IPC_CHANNELS.GET_LOCALE_SETTINGS) as Promise<LocaleSettingsView>,

  setLocalePreference: (preference: LocalePreference, syncBuiltinPersona = true) =>
    ipcRenderer.invoke(
      IPC_CHANNELS.SET_LOCALE_PREFERENCE,
      preference,
      syncBuiltinPersona
    ) as Promise<LocaleSettingsView>,

  onLocaleChanged: (cb: (view: LocaleSettingsView) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, view: LocaleSettingsView) => {
      cb(view);
    };
    ipcRenderer.on(IPC_CHANNELS.LOCALE_CHANGED, listener);
    return () => ipcRenderer.removeListener(IPC_CHANNELS.LOCALE_CHANGED, listener);
  },

  reportSmokeStatus: (status) => {
    ipcRenderer.send(IPC_CHANNELS.SMOKE_STATUS, status);
  }
};

contextBridge.exposeInMainWorld('kurisuDesktop', bridge);
