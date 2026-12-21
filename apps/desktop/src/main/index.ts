import {
  app,
  BrowserWindow,
  desktopCapturer,
  globalShortcut,
  ipcMain as rawIpcMain,
  net,
  protocol,
  screen,
  session,
  shell
} from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import {
  IPC_CHANNELS,
  adaptBackendArtifactDetail,
  adaptBackendArtifactMutateResult,
  adaptBackendArtifactsList,
  adaptBackendHistoryList,
  adaptBackendTasksView,
  toBackendArtifactMutateBody,
  unwrapMcpProbePayload,
  type AudioSettingsSavePayload,
  type AudioSettingsView,
  type AudioTestPayload,
  type BanterFrequency,
  type ChatSubmissionPayload,
  type CursorBroadcastPayload,
  type DesktopStateSnapshot,
  type LlmProbePayload,
  type LlmSettingsSavePayload,
  type MemoryMutatePayload,
  type PersonaSavePayload,
  type PersonaSettingsView,
  type TrayPersonaSummary,
  type RendererHoverReport,
  type SettingsTabName,
  type SnipCropRect,
  type SnipInitPayload,
  type StateChangeOrigin,
  type SttMode,
  type SttProviderName,
  type SttPttCommand,
  type SttQuickMode,
  type SttSettingsData,
  type SttSettingsView,
  type LocaleSettingsView
} from '../shared/ipc';
import {
  normalizeLocalePreference,
  normalizeSupportedLocale,
  resolveSystemLocale,
  type LocalePreference,
  type SupportedLocale
} from '../shared/i18n';
import type { PendingAttachment } from '../shared/attachments';
import type { ConfirmChoice, FpsOption, TtsMode, WindowAction } from '../shared/protocol';
import { KurisuTrayManager } from './tray';
import { PythonBackendManager } from './backendManager';
import {
  Win32MouseBridge,
  type PhysicalMouseButton,
  type PhysicalMouseDownEvent
} from './win32MouseBridge';
import {
  computeInputWindowBounds,
  createScreenshotAttachmentFromImage,
  cropCapturedImage,
  readClipboardAsAttachment,
  readLocalFilesAsAttachments
} from './passiveInput';

const IS_SMOKE_TEST = process.argv.includes('--smoke-test');
const IS_E2E_SMOKE = process.argv.includes('--e2e-smoke');
const E2E_AUTO_CONFIRM = process.argv
  .find((arg) => arg.startsWith('--e2e-auto-confirm='))
  ?.split('=')[1];
const E2E_QUIT_FILE = process.argv
  .find((arg) => arg.startsWith('--e2e-quit-file='))
  ?.slice('--e2e-quit-file='.length);
const DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL;

// Resolve paths robustly: in packaged distribution, extraResources live directly under process.resourcesPath
const DESKTOP_ROOT = path.resolve(__dirname, '../..');
const TRUSTED_RENDERER_DIR = path.resolve(DESKTOP_ROOT, 'dist/renderer');
const REPO_ROOT = app.isPackaged ? process.resourcesPath : path.resolve(DESKTOP_ROOT, '../..');
const MODEL_ASSET_ROOT = path.resolve(REPO_ROOT, 'assets/model/Kurisu04');

export function isTrustedRendererUrl(rawUrl: string | undefined | null): boolean {
  const urlStr = String(rawUrl ?? '').trim();
  if (!urlStr) return false;
  if (DEV_SERVER_URL) {
    const devOrigin = DEV_SERVER_URL.replace(/\/+$/, '');
    if (urlStr === devOrigin || urlStr.startsWith(`${devOrigin}/`)) {
      return true;
    }
  }
  if (!urlStr.toLowerCase().startsWith('file://')) {
    return false;
  }
  try {
    const parsed = new URL(urlStr);
    const resolvedFile = path.resolve(fileURLToPath(parsed));
    const normBase =
      process.platform === 'win32'
        ? `${TRUSTED_RENDERER_DIR.toLowerCase()}${path.sep}`
        : `${TRUSTED_RENDERER_DIR}${path.sep}`;
    const normTarget =
      process.platform === 'win32' ? resolvedFile.toLowerCase() : resolvedFile;
    return normTarget.startsWith(normBase);
  } catch {
    return false;
  }
}

function isTrustedIpcSender(
  event: Electron.IpcMainEvent | Electron.IpcMainInvokeEvent
): boolean {
  const senderUrl = event.senderFrame?.url || event.sender?.getURL() || '';
  return isTrustedRendererUrl(senderUrl);
}

const ipcMain = {
  handle(
    channel: string,
    listener: (event: Electron.IpcMainInvokeEvent, ...args: any[]) => any
  ): void {
    rawIpcMain.handle(channel, (event, ...args) => {
      if (!isTrustedIpcSender(event)) {
        console.warn(`[Security] Blocked untrusted IPC invoke on ${channel} from ${event.senderFrame?.url ?? 'unknown'}`);
        throw new Error(`Untrusted IPC sender for ${channel}`);
      }
      return listener(event, ...args);
    });
  },
  on(
    channel: string,
    listener: (event: Electron.IpcMainEvent, ...args: any[]) => void
  ): void {
    rawIpcMain.on(channel, (event, ...args) => {
      if (!isTrustedIpcSender(event)) {
        console.warn(`[Security] Blocked untrusted IPC message on ${channel} from ${event.senderFrame?.url ?? 'unknown'}`);
        return;
      }
      listener(event, ...args);
    });
  }
};

app.on('web-contents-created', (_event, contents) => {
  contents.setWindowOpenHandler(() => ({ action: 'deny' }));
  contents.on('will-navigate', (navEvent, navigationUrl) => {
    if (!isTrustedRendererUrl(navigationUrl)) {
      navEvent.preventDefault();
    }
  });
});

const DEFAULT_WIN_WIDTH = 440;
const DEFAULT_WIN_HEIGHT = 640;
const MIN_WIN_SCALE = 0.6;
const MAX_WIN_SCALE = 1.85;
const INPUT_WIN_WIDTH = 420;
const INPUT_WIN_HEIGHT = 212;
let windowScale = 1.0;

let mainWindow: BrowserWindow | null = null;
let inputWindow: BrowserWindow | null = null;
let settingsWindow: BrowserWindow | null = null;
let notebookWindow: BrowserWindow | null = null;
let inputWindowReady = false;
let inputWindowHasDraft = false;
let inputWindowShownAt = 0;
let pendingInputAttachments: Array<{ attachments: PendingAttachment[]; warnings?: string[] }> = [];
let snipWindow: BrowserWindow | null = null;
let capturedScreenImage: Electron.NativeImage | null = null;
let capturedScaleFactor = 1;
let restoreMainAfterSnip = false;
let trayManager: KurisuTrayManager | null = null;
let backendManager: PythonBackendManager | null = null;
let win32MouseBridge: Win32MouseBridge | null = null;
let cursorTimer: NodeJS.Timeout | null = null;
let lastIgnoreMouse: boolean | null = null;
let activePhysicalDrag: {
  mode: 'window' | 'camera' | 'middle_reset';
  button: PhysicalMouseButton;
  startCursorX: number;
  startCursorY: number;
  lastCursorX: number;
  lastCursorY: number;
  startLocalX: number;
  startLocalY: number;
  winX: number;
  winY: number;
  winWidth: number;
  winHeight: number;
  maxMovePx: number;
  usingWin32Bridge: boolean;
} | null = null;
const physicalButtonHeld: Record<PhysicalMouseButton, boolean> = {
  left: false,
  right: false,
  middle: false
};
let latestHoverReport: (RendererHoverReport & { updatedAt: number }) | null = null;
let confirmShortcutsRegistered = false;
let activeInputShortcut: string | null = null;
let activeRestoreShortcut: string | null = null;
let activeNotebookShortcut: string | null = null;
let activePttShortcut: string | null = null;
let pttHotkeyHolding = false;
let pttReleasePollTimer: NodeJS.Timeout | null = null;
let smokeTimeoutTimer: NodeJS.Timeout | null = null;
let quitCleanupDone = false;

function readConfiguredShortcutKey(
  repoRoot: string,
  keyName: 'toggle_input' | 'restore_assistant' | 'toggle_notebook',
  fallback: string
): string {
  const keyPattern = new RegExp(`^\\s*${keyName}\\s*=\\s*["']([^"']+)["']`, 'm');
  for (const rel of ['config/settings.toml', 'config/settings.example.toml']) {
    const full = path.resolve(repoRoot, rel);
    if (!fs.existsSync(full)) continue;
    try {
      const content = fs.readFileSync(full, 'utf8');
      const sectionMatch = content.match(/\[shortcuts\]([\s\S]*?)(?:\r?\n\[|$)/);
      if (!sectionMatch) continue;
      const keyMatch = sectionMatch[1].match(keyPattern);
      if (keyMatch && keyMatch[1].trim()) {
        return keyMatch[1].trim();
      }
    } catch {
      // ignore malformed user file and fall back cleanly
    }
  }
  return fallback;
}

function readConfiguredToggleInputShortcut(repoRoot: string): string {
  return readConfiguredShortcutKey(repoRoot, 'toggle_input', 'Alt+Space');
}

function readConfiguredRestoreShortcut(repoRoot: string): string {
  return readConfiguredShortcutKey(repoRoot, 'restore_assistant', 'Ctrl+Alt+K');
}

function readConfiguredNotebookShortcut(repoRoot: string): string {
  return readConfiguredShortcutKey(repoRoot, 'toggle_notebook', 'Ctrl+Alt+N');
}

function readInitialPerceptionConfig(repoRoot: string): {
  proactiveScreen: boolean;
  banterFrequency: BanterFrequency;
} {
  let proactiveScreen = false;
  let banterFrequency: BanterFrequency = 'normal';
  let foundProactive = false;
  let foundFreq = false;

  for (const rel of ['config/settings.toml', 'config/settings.example.toml']) {
    const full = path.resolve(repoRoot, rel);
    if (!fs.existsSync(full)) continue;
    try {
      const content = fs.readFileSync(full, 'utf8');
      const sectionMatch = content.match(/\[perception\]([\s\S]*?)(?:\r?\n\[|$)/);
      if (!sectionMatch) continue;
      if (!foundProactive) {
        const m = sectionMatch[1].match(/^\s*proactive_screen_enabled\s*=\s*(true|false)/m);
        if (m) {
          proactiveScreen = m[1] === 'true';
          foundProactive = true;
        }
      }
      if (!foundFreq) {
        const fm = sectionMatch[1].match(/^\s*banter_frequency\s*=\s*["']([^"']+)["']/m);
        if (fm) {
          const cand = fm[1].trim().toLowerCase();
          if (cand === 'high' || cand === 'normal' || cand === 'quiet') {
            banterFrequency = cand;
            foundFreq = true;
          }
        }
      }
      if (foundProactive && foundFreq) break;
    } catch {
      // ignore malformed user file and fall back cleanly
    }
  }
  return { proactiveScreen, banterFrequency };
}

function readInitialAudioConfig(repoRoot: string): {
  ttsMode: TtsMode;
  showBubbleWithVoice: boolean;
} {
  let ttsMode: TtsMode = 'bubble_only';
  let showBubbleWithVoice = true;
  let foundMode = false;
  let foundShowBubble = false;

  for (const rel of ['config/settings.toml', 'config/settings.example.toml']) {
    const full = path.resolve(repoRoot, rel);
    if (!fs.existsSync(full)) continue;
    try {
      const content = fs.readFileSync(full, 'utf8');
      if (!foundMode) {
        const ttsSec = content.match(/\[tts\]([\s\S]*?)(?:\r?\n\[|$)/);
        if (ttsSec) {
          const m = ttsSec[1].match(/^\s*mode\s*=\s*["']([^"']+)["']/m);
          if (m) {
            const candidate = m[1].trim();
            if (
              candidate === 'bubble_only' ||
              candidate === 'fish_audio' ||
              candidate === 'gpt_sovits'
            ) {
              ttsMode = candidate;
              foundMode = true;
            }
          }
        }
      }
      if (!foundShowBubble) {
        const renderSec = content.match(/\[render\]([\s\S]*?)(?:\r?\n\[|$)/);
        if (renderSec) {
          const b = renderSec[1].match(/^\s*show_bubble_with_voice\s*=\s*(true|false)/m);
          if (b) {
            showBubbleWithVoice = b[1] === 'true';
            foundShowBubble = true;
          }
        }
      }
      if (foundMode && foundShowBubble) break;
    } catch {
      // ignore malformed user file and fall back cleanly
    }
  }
  return { ttsMode, showBubbleWithVoice };
}

function readInitialSttConfig(repoRoot: string): {
  enabled: boolean;
  mode: SttMode;
  provider: SttProviderName;
  pttHotkey: string;
  micDeviceId: string;
  pauseInCompanionGame: boolean;
} {
  let enabled = false;
  let mode: SttMode = 'auto';
  let provider: SttProviderName = 'bailian';
  let pttHotkey = 'Alt+V';
  let micDeviceId = '';
  let pauseInCompanionGame = true;
  let foundAny = false;

  for (const rel of ['config/settings.toml', 'config/settings.example.toml']) {
    const full = path.resolve(repoRoot, rel);
    if (!fs.existsSync(full)) continue;
    try {
      const content = fs.readFileSync(full, 'utf8');
      const sec = content.match(/\[stt\]([\s\S]*?)(?:\r?\n\[|$)/);
      if (!sec) continue;
      const body = sec[1];
      const em = body.match(/^\s*enabled\s*=\s*(true|false)/m);
      if (em) {
        enabled = em[1] === 'true';
        foundAny = true;
      }
      const mm = body.match(/^\s*mode\s*=\s*["']([^"']+)["']/m);
      if (mm && (mm[1] === 'auto' || mm[1] === 'ptt')) {
        mode = mm[1];
      }
      const pm = body.match(/^\s*provider\s*=\s*["']([^"']+)["']/m);
      if (
        pm &&
        (pm[1] === 'bailian' ||
          pm[1] === 'soniox' ||
          pm[1] === 'local_offline' ||
          pm[1] === 'disabled')
      ) {
        provider = pm[1];
      }
      const hm = body.match(/^\s*ptt_hotkey\s*=\s*["']([^"']+)["']/m);
      if (hm && hm[1].trim()) {
        pttHotkey = hm[1].trim();
      }
      const dm = body.match(/^\s*mic_device_id\s*=\s*["']([^"']*)["']/m);
      if (dm) {
        micDeviceId = dm[1].trim();
      }
      const cm = body.match(/^\s*pause_in_companion_game\s*=\s*(true|false)/m);
      if (cm) {
        pauseInCompanionGame = cm[1] === 'true';
      }
      if (foundAny) break;
    } catch {
      // ignore malformed user file
    }
  }
  return { enabled, mode, provider, pttHotkey, micDeviceId, pauseInCompanionGame };
}

function readInitialLocalePreference(repoRoot: string): LocalePreference {
  for (const rel of ['config/settings.toml', 'config/settings.example.toml']) {
    const full = path.resolve(repoRoot, rel);
    if (!fs.existsSync(full)) continue;
    try {
      const content = fs.readFileSync(full, 'utf8');
      const sec = content.match(/\[app\]([\s\S]*?)(?:\r?\n\[|$)/);
      if (!sec) continue;
      const m = sec[1].match(/^\s*locale\s*=\s*["']([^"']+)["']/m);
      if (m && m[1].trim()) {
        return normalizeLocalePreference(m[1].trim());
      }
    } catch {
      // ignore malformed user file
    }
  }
  return 'auto';
}

function resolveEffectiveLocale(pref: LocalePreference): SupportedLocale {
  if (pref === 'auto') {
    const osLoc =
      typeof app.getLocale === 'function'
        ? app.getLocale() || Intl.DateTimeFormat().resolvedOptions().locale
        : Intl.DateTimeFormat().resolvedOptions().locale;
    return resolveSystemLocale(osLoc);
  }
  return pref;
}

function readInitialFactoryPersonaPresets(repoRoot: string): {
  activePresetId: string;
  presets: TrayPersonaSummary[];
} {
  const full = path.resolve(repoRoot, 'config/persona.default.json');
  try {
    if (fs.existsSync(full)) {
      const parsed = JSON.parse(fs.readFileSync(full, 'utf8')) as {
        active_preset_id?: string;
        presets?: Array<Record<string, unknown>>;
      };
      const presets: TrayPersonaSummary[] = [];
      for (const item of parsed.presets || []) {
        if (!item || typeof item.id !== 'string' || !item.id.trim()) continue;
        presets.push({
          id: item.id.trim(),
          name: typeof item.name === 'string' && item.name.trim() ? item.name.trim() : item.id.trim(),
          builtin: item.builtin !== false,
          locale: typeof item.locale === 'string' ? item.locale : 'zh-CN',
          worldline_code: typeof item.worldline_code === 'string' ? item.worldline_code : ''
        });
      }
      return {
        activePresetId:
          typeof parsed.active_preset_id === 'string' && parsed.active_preset_id.trim()
            ? parsed.active_preset_id.trim()
            : 'kurisu_amadeus_default',
        presets
      };
    }
  } catch {
    // ignore fallback parse error
  }
  return { activePresetId: 'kurisu_amadeus_default', presets: [] };
}

const initialAudioConfig = readInitialAudioConfig(REPO_ROOT);
const initialPerceptionConfig = readInitialPerceptionConfig(REPO_ROOT);
const initialSttConfig = readInitialSttConfig(REPO_ROOT);
const initialLocalePref = readInitialLocalePreference(REPO_ROOT);
const initialPersonaFactory = readInitialFactoryPersonaPresets(REPO_ROOT);

const state: DesktopStateSnapshot = {
  locale: resolveEffectiveLocale(initialLocalePref),
  localePreference: initialLocalePref,
  activePresetId: initialPersonaFactory.activePresetId,
  personaPresets: initialPersonaFactory.presets,
  fps: 60,
  lockedClickThrough: false,
  companionClickThrough: false,
  companionMode: false,
  proactiveScreen: initialPerceptionConfig.proactiveScreen,
  banterFrequency: initialPerceptionConfig.banterFrequency,
  bubbleOnlyMute: initialAudioConfig.ttsMode === 'bubble_only',
  ttsMode: initialAudioConfig.ttsMode,
  showBubbleWithVoice: initialAudioConfig.showBubbleWithVoice,
  sttEnabled: initialSttConfig.enabled,
  sttMode: initialSttConfig.mode,
  sttProvider: initialSttConfig.provider,
  sttPttHotkey: initialSttConfig.pttHotkey,
  sttMicDeviceId: initialSttConfig.micDeviceId,
  sttPauseInCompanionGame: initialSttConfig.pauseInCompanionGame,
  mockPanelVisible: false,
  inputVisible: false,
  hibernated: false,
  backendStatus: IS_SMOKE_TEST ? 'disabled' : 'starting',
  lastChangeOrigin: 'init',
  win32PhysicalMouseActive: false
};

protocol.registerSchemesAsPrivileged([
  {
    scheme: 'kurisu-asset',
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true
    }
  }
]);

function registerAssetProtocol(): void {
  protocol.handle('kurisu-asset', (request) => {
    const parsed = new URL(request.url);
    if (parsed.hostname !== 'model') {
      return new Response('Forbidden asset host', { status: 403 });
    }
    const relPath = decodeURIComponent(parsed.pathname).replace(/^\/+/, '');
    const resolved = path.resolve(MODEL_ASSET_ROOT, relPath);
    if (!resolved.startsWith(MODEL_ASSET_ROOT) || !fs.existsSync(resolved)) {
      return new Response('Asset not found', { status: 404 });
    }
    return net.fetch(pathToFileURL(resolved).toString());
  });
}

function broadcastState(origin: StateChangeOrigin = 'user'): void {
  state.lastChangeOrigin = origin;
  trayManager?.rebuildMenu(state);
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.STATE_CHANGED, { ...state });
  }
}

let lastActivePresetId = '';

function applyPersonaViewToState(
  rawView: Record<string, unknown> | PersonaSettingsView | null | undefined,
  notifySettingsWindow = false
): void {
  if (!rawView || typeof rawView !== 'object') return;
  const view = rawView as Record<string, unknown>;
  if (view.ok === false) return;
  if (typeof view.active_preset_id === 'string' && view.active_preset_id.trim()) {
    lastActivePresetId = view.active_preset_id.trim();
    state.activePresetId = lastActivePresetId;
  }
  if (Array.isArray(view.presets)) {
    const summaries: TrayPersonaSummary[] = [];
    for (const entry of view.presets) {
      if (!entry || typeof entry !== 'object') continue;
      const item = entry as Record<string, unknown>;
      if (typeof item.id !== 'string' || !item.id.trim()) continue;
      summaries.push({
        id: item.id.trim(),
        name: typeof item.name === 'string' && item.name.trim() ? item.name.trim() : item.id.trim(),
        builtin: Boolean(item.builtin),
        locale: typeof item.locale === 'string' ? item.locale : 'zh-CN',
        worldline_code: typeof item.worldline_code === 'string' ? item.worldline_code : ''
      });
    }
    if (summaries.length > 0) {
      state.personaPresets = summaries;
    }
  }
  trayManager?.rebuildMenu(state);
  if (notifySettingsWindow && settingsWindow && !settingsWindow.isDestroyed()) {
    settingsWindow.webContents.send(IPC_CHANNELS.PERSONA_CHANGED, rawView);
  }
}

async function syncPersonaFromBackend(notifySettingsWindow = false): Promise<void> {
  if (IS_SMOKE_TEST) return;
  try {
    const res = await callBackendJson('/api/settings/persona', 'GET');
    applyPersonaViewToState(res, notifySettingsWindow);
  } catch {
    // offline fallback uses initial factory presets
  }
}

async function selectPersonaFromTray(presetId: string): Promise<void> {
  const cleanId = String(presetId || '').trim();
  if (!cleanId) return;
  if (IS_SMOKE_TEST) {
    state.activePresetId = cleanId;
    trayManager?.rebuildMenu(state);
    return;
  }
  try {
    const res = await callBackendJson('/api/settings/persona', 'POST', {
      action: 'select_preset',
      preset_id: cleanId,
      announce: true
    });
    applyPersonaViewToState(res, true);
  } catch {
    state.activePresetId = cleanId;
    trayManager?.rebuildMenu(state);
  }
}

function broadcastLocaleChanged(activePresetId?: string): void {
  if (typeof activePresetId === 'string' && activePresetId.trim()) {
    lastActivePresetId = activePresetId.trim();
    state.activePresetId = lastActivePresetId;
  }
  const payload: LocaleSettingsView = {
    ok: true,
    preference: state.localePreference,
    locale: state.locale,
    active_preset_id: lastActivePresetId
  };
  trayManager?.rebuildMenu(state);
  const targets = [mainWindow, inputWindow, snipWindow, settingsWindow, notebookWindow];
  for (const win of targets) {
    if (win && !win.isDestroyed()) {
      win.webContents.send(IPC_CHANNELS.LOCALE_CHANGED, payload);
    }
  }
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.STATE_CHANGED, { ...state });
  }
}

async function applyLocalePreference(
  preference: LocalePreference,
  syncBuiltinPersona = true
): Promise<LocaleSettingsView> {
  const normPref = normalizeLocalePreference(preference);
  state.localePreference = normPref;
  state.locale = resolveEffectiveLocale(normPref);
  broadcastLocaleChanged();

  if (IS_SMOKE_TEST) {
    return {
      ok: true,
      preference: state.localePreference,
      locale: state.locale,
      active_preset_id: lastActivePresetId
    };
  }

  try {
    const res = await callBackendJson('/api/settings/locale', 'POST', {
      preference: normPref,
      sync_builtin_persona: syncBuiltinPersona
    });
    if (res && typeof res === 'object') {
      state.localePreference = normalizeLocalePreference(res.preference ?? normPref);
      state.locale = normalizeSupportedLocale(res.locale, state.locale);
      const presetId =
        typeof res.active_preset_id === 'string' ? res.active_preset_id : lastActivePresetId;
      broadcastLocaleChanged(presetId);
      void syncPersonaFromBackend(false);
      return {
        ok: res.ok !== false,
        preference: state.localePreference,
        locale: state.locale,
        active_preset_id: presetId
      };
    }
  } catch (err) {
    return {
      ok: true,
      preference: state.localePreference,
      locale: state.locale,
      active_preset_id: lastActivePresetId,
      error: `已本地切换界面语言（后端离线）：${err instanceof Error ? err.message : String(err)}`
    };
  }

  return {
    ok: true,
    preference: state.localePreference,
    locale: state.locale,
    active_preset_id: lastActivePresetId
  };
}

async function syncLocaleFromBackend(): Promise<void> {
  if (IS_SMOKE_TEST) return;
  try {
    const res = await callBackendJson('/api/settings/locale', 'GET');
    if (res && typeof res === 'object') {
      const nextPref = normalizeLocalePreference(res.preference ?? state.localePreference);
      const nextLoc = normalizeSupportedLocale(res.locale, resolveEffectiveLocale(nextPref));
      const nextPreset =
        typeof res.active_preset_id === 'string' ? res.active_preset_id : lastActivePresetId;
      const changed =
        nextPref !== state.localePreference ||
        nextLoc !== state.locale ||
        nextPreset !== lastActivePresetId;
      state.localePreference = nextPref;
      state.locale = nextLoc;
      lastActivePresetId = nextPreset;
      if (changed) {
        broadcastLocaleChanged(nextPreset);
      }
    }
  } catch {
    // offline fallback already active
  }
}

function readBrowserWindowHwndUint32(win: BrowserWindow | null): number {
  if (!win || win.isDestroyed()) return 0;
  try {
    const buf = win.getNativeWindowHandle();
    if (buf.length >= 4) {
      return buf.readUInt32LE(0) >>> 0;
    }
  } catch {
    // ignore
  }
  return 0;
}

function scrubFramelessWindowGdi(win: BrowserWindow | null): void {
  const hwnd = readBrowserWindowHwndUint32(win);
  if (!hwnd || !win32MouseBridge) return;
  win32MouseBridge.cleanWindowGdiSurface(hwnd);
  setTimeout(() => {
    if (win && !win.isDestroyed()) {
      win32MouseBridge?.cleanWindowGdiSurface(readBrowserWindowHwndUint32(win));
    }
  }, 85);
}

function pointInBounds(pt: { x: number; y: number }, b: Electron.Rectangle): boolean {
  return pt.x >= b.x && pt.x <= b.x + b.width && pt.y >= b.y && pt.y <= b.y + b.height;
}

function applyIgnoreMouse(ignore: boolean): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const effectiveIgnore =
    activePhysicalDrag !== null
      ? false
      : state.lockedClickThrough || state.companionClickThrough
        ? true
        : ignore;
  if (lastIgnoreMouse === effectiveIgnore) return;
  lastIgnoreMouse = effectiveIgnore;
  // Do NOT pass `{ forward: true }`: on Windows Electron, `{ forward: true }` corrupts mouse hooks
  // once secondary transparent BrowserWindows (`inputWindow` / `snipWindow`) are created.
  // We already poll `screen.getCursorScreenPoint()` at 60Hz in Main Process for hit-testing,
  // and `Win32MouseBridge` keeps `WS_EX_TRANSPARENT` synchronized directly on the native HWND!
  mainWindow.setIgnoreMouseEvents(effectiveIgnore);
  win32MouseBridge?.syncIgnoreMouse(effectiveIgnore);
}

function finishPhysicalDrag(allowTapOnRelease: boolean): void {
  const finished = activePhysicalDrag;
  activePhysicalDrag = null;
  if (!finished) return;

  if (
    finished.mode === 'window' &&
    finished.maxMovePx > 2 &&
    inputWindow &&
    !inputWindow.isDestroyed() &&
    inputWindow.isVisible()
  ) {
    positionInputWindow();
  }
  lastIgnoreMouse = null;
  if ((allowTapOnRelease || finished.usingWin32Bridge) && mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.PHYSICAL_DRAG_ENDED, {
      mode: finished.mode,
      maxMovePx: allowTapOnRelease ? finished.maxMovePx : Math.max(999, finished.maxMovePx),
      localX: finished.startLocalX,
      localY: finished.startLocalY
    });
  }
}

async function handlePhysicalMouseDown(ev: PhysicalMouseDownEvent): Promise<void> {
  physicalButtonHeld[ev.button] = true;
  if (
    !mainWindow ||
    mainWindow.isDestroyed() ||
    !mainWindow.isVisible() ||
    state.hibernated ||
    state.lockedClickThrough ||
    state.companionClickThrough
  ) {
    return;
  }
  if (ev.isMenu) return;
  if (snipWindow && !snipWindow.isDestroyed()) return;
  if (activePhysicalDrag !== null) return;

  const cursor = screen.getCursorScreenPoint();
  if (!isValidCursorPoint(cursor)) return;

  // Never intercept clicks aimed at visible sibling windows (chat input box or settings console)
  if (
    inputWindow &&
    !inputWindow.isDestroyed() &&
    inputWindow.isVisible() &&
    pointInBounds(cursor, inputWindow.getBounds())
  ) {
    return;
  }
  if (
    settingsWindow &&
    !settingsWindow.isDestroyed() &&
    settingsWindow.isVisible() &&
    pointInBounds(cursor, settingsWindow.getBounds())
  ) {
    return;
  }
  if (
    notebookWindow &&
    !notebookWindow.isDestroyed() &&
    notebookWindow.isVisible() &&
    pointInBounds(cursor, notebookWindow.getBounds())
  ) {
    return;
  }

  const contentBounds = mainWindow.getContentBounds();
  if (!pointInBounds(cursor, contentBounds)) {
    return;
  }

  const localX = cursor.x - contentBounds.x;
  const localY = cursor.y - contentBounds.y;

  let overCharacterOrBubble = false;
  let overOverlayControl = false;

  if (
    latestHoverReport !== null &&
    Date.now() - latestHoverReport.updatedAt <= 140 &&
    Math.hypot(localX - latestHoverReport.localX, localY - latestHoverReport.localY) <= 22
  ) {
    overCharacterOrBubble = latestHoverReport.overCharacterOrBubble;
    overOverlayControl = latestHoverReport.overOverlayControl;
  } else {
    try {
      const liveHit = (await mainWindow.webContents.executeJavaScript(
        `window.__kurisuHitTest ? window.__kurisuHitTest(${Math.round(localX)}, ${Math.round(localY)}) : null`,
        true
      )) as { overCharacterOrBubble: boolean; overOverlayControl: boolean } | null;
      if (liveHit) {
        overCharacterOrBubble = Boolean(liveHit.overCharacterOrBubble);
        overOverlayControl = Boolean(liveHit.overOverlayControl);
      }
    } catch {
      return;
    }
  }

  // Yield to interactive DOM buttons inside ConfirmBar / MockDebugPanel or transparent empty air
  if (overOverlayControl || !overCharacterOrBubble) {
    return;
  }
  if (!mainWindow || mainWindow.isDestroyed()) return;

  const mode: 'window' | 'camera' | 'middle_reset' =
    ev.button === 'left' ? 'window' : ev.button === 'right' ? 'camera' : 'middle_reset';

  // If user already released within <1ms during fast-whip hit-test fallback, fire tap immediately without leaking drag state
  if (!physicalButtonHeld[ev.button]) {
    mainWindow.webContents.send(IPC_CHANNELS.PHYSICAL_DRAG_ENDED, {
      mode,
      maxMovePx: 0,
      localX,
      localY
    });
    return;
  }

  const winBounds = mainWindow.getBounds();
  activePhysicalDrag = {
    mode,
    button: ev.button,
    startCursorX: cursor.x,
    startCursorY: cursor.y,
    lastCursorX: cursor.x,
    lastCursorY: cursor.y,
    startLocalX: localX,
    startLocalY: localY,
    winX: winBounds.x,
    winY: winBounds.y,
    winWidth: winBounds.width,
    winHeight: winBounds.height,
    maxMovePx: 0,
    usingWin32Bridge: true
  };
  applyIgnoreMouse(false);
}

function handlePhysicalMouseUp(button: PhysicalMouseButton): void {
  physicalButtonHeld[button] = false;
  if (activePhysicalDrag && activePhysicalDrag.usingWin32Bridge && activePhysicalDrag.button === button) {
    finishPhysicalDrag(true);
  }
}

function resyncMainWindowInteractivity(): void {
  // Never interrupt an active Win32 physical button drag when inputWindow / settingsWindow hides on blur
  if (!activePhysicalDrag?.usingWin32Bridge) {
    finishPhysicalDrag(false);
  }
  lastIgnoreMouse = null;
  if (mainWindow && !mainWindow.isDestroyed() && !state.hibernated) {
    // Use pure DOM/CSS cloak reset instead of `mainWindow.setOpacity(1)` so Win32 DirectComposition EXSTYLE stays clean
    mainWindow.webContents.send(IPC_CHANNELS.SET_RENDER_CLOAK, false);
    mainWindow.setAlwaysOnTop(true, 'screen-saver');
    scrubFramelessWindowGdi(mainWindow);
  }
}

function resizeWindowAnchoredBottomCenter(nextScale: number): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const clamped = Math.max(MIN_WIN_SCALE, Math.min(MAX_WIN_SCALE, nextScale));
  if (Math.abs(clamped - windowScale) < 0.001 && nextScale !== 1.0) return;
  windowScale = clamped;

  const oldBounds = mainWindow.getBounds();
  const nextW = Math.round(DEFAULT_WIN_WIDTH * windowScale);
  const nextH = Math.round(DEFAULT_WIN_HEIGHT * windowScale);
  const centerX = oldBounds.x + oldBounds.width * 0.5;
  const bottomY = oldBounds.y + oldBounds.height;
  const nextX = Math.round(centerX - nextW * 0.5);
  const nextY = Math.round(bottomY - nextH);

  // CRITICAL: Do NOT call `setResizable(true)` on a frameless transparent window on Windows 11,
  // as it adds WS_THICKFRAME/WS_CAPTION and paints a white non-client titlebar!
  mainWindow.setBounds({ x: nextX, y: nextY, width: nextW, height: nextH }, false);
  scrubFramelessWindowGdi(mainWindow);
  if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
    positionInputWindow();
  }
}

function triggerResetViewAndWindow(): void {
  resizeWindowAnchoredBottomCenter(1.0);
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.RESET_VIEW);
  }
}

function moveWindowToSafeCorner(): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const display = screen.getPrimaryDisplay();
  const area = display.workArea;
  const [w, h] = mainWindow.getSize();
  const x = Math.round(area.x + area.width - w - 24);
  const y = Math.round(area.y + area.height - h - 8);
  mainWindow.setPosition(x, y, false);
  if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
    positionInputWindow();
  }
}

async function notifyBackendPerceptionAction(
  action: 'wake_restore' | 'exit_companion' | 'sleep_hibernate'
): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 1800);
  try {
    const authTok = backendManager?.getAuthToken() ?? '';
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (authTok) {
      headers['X-Kurisu-Token'] = authTok;
    }
    const resp = await fetch('http://127.0.0.1:18765/api/perception/action', {
      method: 'POST',
      headers,
      body: JSON.stringify({ action }),
      signal: controller.signal
    });
    return resp.ok;
  } catch {
    // Backend offline, 404, or timed out: return false so local fallback takes over cleanly
    return false;
  } finally {
    clearTimeout(timer);
  }
}

let manualSleepInFlight = false;

async function triggerManualSleepHibernate(): Promise<void> {
  if (state.hibernated || manualSleepInFlight) return;
  manualSleepInFlight = true;
  try {
    const handledByBackend = await notifyBackendPerceptionAction('sleep_hibernate');
    if (!handledByBackend) {
      // Offline local fallback: hide immediately & stop WebGL rendering
      applyWindowAction('hide_hibernate');
    }
  } finally {
    manualSleepInFlight = false;
  }
}

function triggerManualWakeRestore(): void {
  void notifyBackendPerceptionAction('wake_restore');
  if (!mainWindow || mainWindow.isDestroyed()) return;
  state.hibernated = false;
  state.companionMode = false;
  state.companionClickThrough = false;
  mainWindow.showInactive();
  scrubFramelessWindowGdi(mainWindow);
  resyncMainWindowInteractivity();
  broadcastState('user');
}

function triggerManualExitCompanion(): void {
  void notifyBackendPerceptionAction('exit_companion');
  if (!mainWindow || mainWindow.isDestroyed()) return;
  state.companionMode = false;
  state.companionClickThrough = false;
  resyncMainWindowInteractivity();
  broadcastState('user');
}

function applyWindowAction(action: WindowAction, fps?: FpsOption): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (action === 'move_to_corner') {
    moveWindowToSafeCorner();
    state.companionMode = true;
    state.companionClickThrough = true;
    applyIgnoreMouse(true);
    broadcastState('server');
  } else if (action === 'hide_hibernate') {
    finishPhysicalDrag(false);
    state.hibernated = true;
    state.companionMode = false;
    state.companionClickThrough = false;
    unregisterConfirmShortcuts();
    hideInputWindow();
    mainWindow.hide();
    broadcastState('server');
  } else if (action === 'restore_show') {
    state.hibernated = false;
    state.companionMode = false;
    state.companionClickThrough = false;
    mainWindow.showInactive();
    scrubFramelessWindowGdi(mainWindow);
    resyncMainWindowInteractivity();
    broadcastState('server');
  } else if (action === 'set_fps' && (fps === 30 || fps === 60)) {
    if (state.fps !== fps) {
      state.fps = fps;
      broadcastState('server');
    }
  }
}

function unregisterConfirmShortcuts(): void {
  if (!confirmShortcutsRegistered) return;
  try {
    globalShortcut.unregister('F8');
    globalShortcut.unregister('F9');
  } catch {
    // ignore cleanup errors on exit
  }
  confirmShortcutsRegistered = false;
}

function registerConfirmShortcuts(): void {
  unregisterConfirmShortcuts();
  const emitChoice = (choice: ConfirmChoice) => {
    unregisterConfirmShortcuts();
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send(IPC_CHANNELS.CONFIRM_SHORTCUT_TRIGGERED, choice);
    }
  };
  const okYes = globalShortcut.register('F8', () => emitChoice('yes'));
  const okNo = globalShortcut.register('F9', () => emitChoice('no'));
  confirmShortcutsRegistered = okYes || okNo;
}

function registerInputShortcut(): string {
  if (IS_SMOKE_TEST || IS_E2E_SMOKE) return 'Alt+Space';
  unregisterInputShortcut();
  const preferred = readConfiguredToggleInputShortcut(REPO_ROOT);
  const candidates = Array.from(new Set([preferred, 'Alt+Shift+Space', 'Ctrl+Shift+Space']));
  for (const accel of candidates) {
    try {
      if (globalShortcut.register(accel, () => toggleInputWindow())) {
        activeInputShortcut = accel;
        return accel;
      }
    } catch {
      // try next candidate
    }
  }
  activeInputShortcut = null;
  return '双击人物';
}

function unregisterInputShortcut(): void {
  if (!activeInputShortcut) return;
  try {
    globalShortcut.unregister(activeInputShortcut);
  } catch {
    // ignore cleanup errors on exit
  }
  activeInputShortcut = null;
}

function registerRestoreShortcut(): string {
  const configured = readConfiguredRestoreShortcut(REPO_ROOT);
  if (IS_SMOKE_TEST || IS_E2E_SMOKE) return configured;
  unregisterRestoreShortcut();
  try {
    if (globalShortcut.register(configured, () => {
      if (state.hibernated) {
        triggerManualWakeRestore();
      } else {
        void triggerManualSleepHibernate();
      }
    })) {
      activeRestoreShortcut = configured;
      return configured;
    }
  } catch {
    // ignore conflict if another app holds the hotkey
  }
  activeRestoreShortcut = null;
  return configured;
}

function unregisterRestoreShortcut(): void {
  if (!activeRestoreShortcut) return;
  try {
    globalShortcut.unregister(activeRestoreShortcut);
  } catch {
    // ignore cleanup errors on exit
  }
  activeRestoreShortcut = null;
}

function registerNotebookShortcut(): string {
  const configured = readConfiguredNotebookShortcut(REPO_ROOT);
  if (IS_SMOKE_TEST || IS_E2E_SMOKE) return configured;
  unregisterNotebookShortcut();
  try {
    if (globalShortcut.register(configured, () => toggleNotebookWindow())) {
      activeNotebookShortcut = configured;
      return configured;
    }
  } catch {
    // ignore conflict if another app holds the hotkey
  }
  activeNotebookShortcut = null;
  return configured;
}

function unregisterNotebookShortcut(): void {
  if (!activeNotebookShortcut) return;
  try {
    globalShortcut.unregister(activeNotebookShortcut);
  } catch {
    // ignore cleanup errors on exit
  }
  activeNotebookShortcut = null;
}

function stopPttReleasePolling(emitStopIfHolding: boolean): void {
  if (pttReleasePollTimer !== null) {
    clearInterval(pttReleasePollTimer);
    pttReleasePollTimer = null;
  }
  if (pttHotkeyHolding) {
    pttHotkeyHolding = false;
    if (emitStopIfHolding) {
      dispatchSttPttCommand('stop');
    }
  }
}

function unregisterPttShortcut(): void {
  stopPttReleasePolling(true);
  if (!activePttShortcut) return;
  try {
    globalShortcut.unregister(activePttShortcut);
  } catch {
    // ignore cleanup errors on exit
  }
  activePttShortcut = null;
}

function dispatchSttPttCommand(command: SttPttCommand): void {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.STT_PTT_COMMAND, command);
  }
}

function startPttReleasePolling(accel: string): void {
  if (pttReleasePollTimer !== null) {
    clearInterval(pttReleasePollTimer);
    pttReleasePollTimer = null;
  }
  let checkInFlight = false;
  let consecutiveErrors = 0;
  pttReleasePollTimer = setInterval(() => {
    if (!pttHotkeyHolding) {
      stopPttReleasePolling(false);
      return;
    }
    if (checkInFlight) return;
    checkInFlight = true;
    void callBackendJson(
      `/api/window/keystate?accel=${encodeURIComponent(accel)}`,
      'GET'
    )
      .then((res) => {
        consecutiveErrors = 0;
        const pressed = Boolean((res as { pressed?: boolean })?.pressed);
        if (!pressed && pttHotkeyHolding) {
          stopPttReleasePolling(true);
        }
      })
      .catch(() => {
        consecutiveErrors += 1;
        // Safety release if backend went offline mid-hold
        if (consecutiveErrors >= 15 && pttHotkeyHolding) {
          stopPttReleasePolling(true);
        }
      })
      .finally(() => {
        checkInFlight = false;
      });
  }, 45);
}

function registerPttShortcut(hotkey?: string): void {
  unregisterPttShortcut();
  if (IS_SMOKE_TEST || IS_E2E_SMOKE) return;
  const accel = (hotkey ?? state.sttPttHotkey ?? 'Alt+V').trim();
  if (!accel) return;
  try {
    if (
      globalShortcut.register(accel, () => {
        // Ignore OS key-repeat events while user is physically holding the PTT key down!
        if (pttHotkeyHolding || state.hibernated) return;
        pttHotkeyHolding = true;
        dispatchSttPttCommand('start');
        startPttReleasePolling(accel);
      })
    ) {
      activePttShortcut = accel;
    }
  } catch {
    activePttShortcut = null;
  }
}

function applySttQuickMode(quickMode: SttQuickMode): void {
  const nextEnabled = quickMode !== 'off';
  const nextMode: SttMode = quickMode === 'ptt' ? 'ptt' : 'auto';
  const changed = state.sttEnabled !== nextEnabled || (nextEnabled && state.sttMode !== nextMode);
  state.sttEnabled = nextEnabled;
  if (nextEnabled) {
    state.sttMode = nextMode;
  }
  if (changed) {
    broadcastState('user');
  } else {
    trayManager?.rebuildMenu(state);
  }
  void callBackendJson('/api/settings/stt', 'POST', {
    enabled: state.sttEnabled,
    mode: state.sttMode
  }).catch(() => {
    // ignore offline persistence errors
  });
}

function positionInputWindow(): void {
  if (!inputWindow || inputWindow.isDestroyed()) return;
  const display = mainWindow && !mainWindow.isDestroyed()
    ? screen.getDisplayMatching(mainWindow.getBounds())
    : screen.getPrimaryDisplay();
  const mainBounds = mainWindow && !mainWindow.isDestroyed()
    ? mainWindow.getBounds()
    : {
        x: display.workArea.x + display.workArea.width - DEFAULT_WIN_WIDTH - 36,
        y: display.workArea.y + display.workArea.height - DEFAULT_WIN_HEIGHT - 12,
        width: DEFAULT_WIN_WIDTH,
        height: DEFAULT_WIN_HEIGHT
      };
  const bounds = computeInputWindowBounds(
    mainBounds,
    display.workArea,
    INPUT_WIN_WIDTH,
    INPUT_WIN_HEIGHT
  );
  inputWindow.setBounds(bounds, false);
}

function flushPendingInputAttachments(): void {
  if (!inputWindow || inputWindow.isDestroyed() || !inputWindowReady) return;
  while (pendingInputAttachments.length > 0) {
    const item = pendingInputAttachments.shift();
    if (item) {
      inputWindow.webContents.send(IPC_CHANNELS.INPUT_ATTACHMENTS_ADDED, item);
    }
  }
}

function ensureInputWindow(): BrowserWindow {
  if (inputWindow && !inputWindow.isDestroyed()) {
    return inputWindow;
  }
  inputWindowReady = false;
  inputWindow = new BrowserWindow({
    width: INPUT_WIN_WIDTH,
    height: INPUT_WIN_HEIGHT,
    title: '',
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    resizable: false,
    thickFrame: false,
    roundedCorners: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    hasShadow: false,
    skipTaskbar: true,
    focusable: true,
    alwaysOnTop: true,
    show: false,
    webPreferences: {
      preload: path.resolve(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  inputWindow.on('page-title-updated', (e) => {
    e.preventDefault();
  });

  inputWindow.setAlwaysOnTop(true, 'screen-saver');
  inputWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });

  inputWindow.on('blur', () => {
    scrubFramelessWindowGdi(inputWindow);
    // Auto-dismiss an empty chat box when user clicks away on desktop / Kurisu / another app
    setTimeout(() => {
      if (!inputWindow || inputWindow.isDestroyed() || !inputWindow.isVisible()) return;
      if (inputWindow.isFocused()) return;
      if (snipWindow && !snipWindow.isDestroyed()) return;
      if (Date.now() - inputWindowShownAt < 260) return;
      if (!inputWindowHasDraft && pendingInputAttachments.length === 0) {
        hideInputWindow();
      }
    }, 90);
  });

  inputWindow.webContents.once('did-finish-load', () => {
    inputWindowReady = true;
    flushPendingInputAttachments();
    if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
      inputWindow.webContents.send(IPC_CHANNELS.INPUT_FOCUS);
    }
  });

  inputWindow.on('hide', () => {
    resyncMainWindowInteractivity();
    if (state.inputVisible) {
      state.inputVisible = false;
      broadcastState('user');
    }
  });

  inputWindow.on('closed', () => {
    inputWindow = null;
    inputWindowReady = false;
    resyncMainWindowInteractivity();
    if (state.inputVisible) {
      state.inputVisible = false;
      broadcastState('user');
    }
  });

  if (DEV_SERVER_URL) {
    const devBase = DEV_SERVER_URL.endsWith('/') ? DEV_SERVER_URL : `${DEV_SERVER_URL}/`;
    void inputWindow.loadURL(`${devBase}input.html`);
  } else {
    void inputWindow.loadFile(path.resolve(DESKTOP_ROOT, 'dist/renderer/input.html'));
  }

  return inputWindow;
}

function showInputWindow(): void {
  finishPhysicalDrag(false);
  if (state.hibernated) {
    applyWindowAction('restore_show');
  }
  const win = ensureInputWindow();
  positionInputWindow();
  inputWindowShownAt = Date.now();
  win.setAlwaysOnTop(true, 'screen-saver');
  win.show();
  win.focus();
  scrubFramelessWindowGdi(win);
  state.inputVisible = true;
  broadcastState('user');
  if (inputWindowReady) {
    flushPendingInputAttachments();
    win.webContents.send(IPC_CHANNELS.INPUT_FOCUS);
  }
}

function hideInputWindow(): void {
  if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
    inputWindow.hide();
  }
  if (state.inputVisible) {
    state.inputVisible = false;
    broadcastState('user');
  }
}

function toggleInputWindow(): void {
  if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
    hideInputWindow();
  } else {
    showInputWindow();
  }
}

function pushAttachmentsToInput(
  attachments: PendingAttachment[],
  warnings?: string[]
): void {
  const payload = { attachments, warnings };
  if (inputWindow && !inputWindow.isDestroyed() && inputWindowReady) {
    inputWindow.webContents.send(IPC_CHANNELS.INPUT_ATTACHMENTS_ADDED, payload);
  } else {
    pendingInputAttachments.push(payload);
  }
}

let pendingSettingsTab: SettingsTabName = 'persona';

function openSettingsWindow(tab: SettingsTabName = 'persona'): void {
  pendingSettingsTab = tab;
  if (settingsWindow && !settingsWindow.isDestroyed()) {
    settingsWindow.webContents.send(IPC_CHANNELS.SETTINGS_SWITCH_TAB, tab);
    settingsWindow.show();
    settingsWindow.focus();
    scrubFramelessWindowGdi(settingsWindow);
    return;
  }

  const display = screen.getPrimaryDisplay();
  const winW = 880;
  const winH = 740;
  const x = Math.round(display.workArea.x + (display.workArea.width - winW) / 2);
  const y = Math.round(display.workArea.y + (display.workArea.height - winH) / 2);

  settingsWindow = new BrowserWindow({
    x,
    y,
    width: winW,
    height: winH,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    resizable: false,
    thickFrame: false,
    minimizable: false,
    maximizable: false,
    hasShadow: false,
    skipTaskbar: false,
    title: 'Kurisu 04 · 助手设置中心',
    focusable: true,
    alwaysOnTop: true,
    show: false,
    webPreferences: {
      preload: path.resolve(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  settingsWindow.setAlwaysOnTop(true, 'floating');
  settingsWindow.webContents.once('did-finish-load', () => {
    if (!settingsWindow || settingsWindow.isDestroyed()) return;
    settingsWindow.webContents.send(IPC_CHANNELS.SETTINGS_SWITCH_TAB, pendingSettingsTab);
    settingsWindow.show();
    settingsWindow.focus();
    scrubFramelessWindowGdi(settingsWindow);
  });
  settingsWindow.on('blur', () => {
    scrubFramelessWindowGdi(settingsWindow);
  });
  settingsWindow.on('closed', () => {
    settingsWindow = null;
    resyncMainWindowInteractivity();
  });

  if (DEV_SERVER_URL) {
    const devBase = DEV_SERVER_URL.endsWith('/') ? DEV_SERVER_URL : `${DEV_SERVER_URL}/`;
    void settingsWindow.loadURL(`${devBase}settings.html?tab=${tab}`);
  } else {
    void settingsWindow.loadFile(path.resolve(DESKTOP_ROOT, 'dist/renderer/settings.html'), {
      query: { tab }
    });
  }
}

function closeSettingsWindow(): void {
  if (settingsWindow && !settingsWindow.isDestroyed()) {
    settingsWindow.close();
  }
  settingsWindow = null;
}

let pendingNotebookNav: { tab?: 'artifacts' | 'history' | 'tasks'; artifactId?: string } = {
  tab: 'artifacts'
};

function openNotebookWindow(opts?: {
  tab?: 'artifacts' | 'history' | 'tasks';
  artifactId?: string;
}): void {
  const nav = {
    tab:
      opts?.tab === 'history' || opts?.tab === 'tasks' || opts?.tab === 'artifacts'
        ? opts.tab
        : 'artifacts',
    artifactId: opts?.artifactId
  };
  pendingNotebookNav = nav;

  if (notebookWindow && !notebookWindow.isDestroyed()) {
    notebookWindow.webContents.send(IPC_CHANNELS.NOTEBOOK_NAVIGATE, nav);
    notebookWindow.show();
    notebookWindow.focus();
    scrubFramelessWindowGdi(notebookWindow);
    return;
  }

  const display = screen.getPrimaryDisplay();
  const winW = 480;
  const winH = Math.min(680, Math.max(520, display.workArea.height - 32));
  const x = Math.round(display.workArea.x + display.workArea.width - winW - 16);
  const y = Math.round(display.workArea.y + (display.workArea.height - winH) / 2);

  notebookWindow = new BrowserWindow({
    x,
    y,
    width: winW,
    height: winH,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    resizable: false,
    thickFrame: false,
    minimizable: false,
    maximizable: false,
    hasShadow: false,
    skipTaskbar: true,
    title: 'Amadeus 实验笔记与历史',
    focusable: true,
    alwaysOnTop: true,
    show: false,
    webPreferences: {
      preload: path.resolve(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  notebookWindow.setAlwaysOnTop(true, 'floating');
  scrubFramelessWindowGdi(notebookWindow);

  notebookWindow.webContents.once('did-finish-load', () => {
    if (!notebookWindow || notebookWindow.isDestroyed()) return;
    notebookWindow.webContents.send(IPC_CHANNELS.NOTEBOOK_NAVIGATE, pendingNotebookNav);
    notebookWindow.show();
    notebookWindow.focus();
    scrubFramelessWindowGdi(notebookWindow);
  });
  notebookWindow.on('blur', () => {
    scrubFramelessWindowGdi(notebookWindow);
  });
  notebookWindow.on('closed', () => {
    notebookWindow = null;
    resyncMainWindowInteractivity();
  });

  const queryParams = new URLSearchParams();
  if (nav.tab) queryParams.set('tab', nav.tab);
  if (nav.artifactId) queryParams.set('artifactId', nav.artifactId);
  const qs = queryParams.toString();

  if (DEV_SERVER_URL) {
    const devBase = DEV_SERVER_URL.endsWith('/') ? DEV_SERVER_URL : `${DEV_SERVER_URL}/`;
    void notebookWindow.loadURL(`${devBase}notebook.html${qs ? `?${qs}` : ''}`);
  } else {
    const queryObj: Record<string, string> = {};
    if (nav.tab) queryObj.tab = nav.tab;
    if (nav.artifactId) queryObj.artifactId = nav.artifactId;
    void notebookWindow.loadFile(path.resolve(DESKTOP_ROOT, 'dist/renderer/notebook.html'), {
      query: queryObj
    });
  }
}

function closeNotebookWindow(): void {
  if (notebookWindow && !notebookWindow.isDestroyed()) {
    notebookWindow.close();
  }
  notebookWindow = null;
}

function toggleNotebookWindow(opts?: {
  tab?: 'artifacts' | 'history' | 'tasks';
  artifactId?: string;
}): void {
  if (notebookWindow && !notebookWindow.isDestroyed() && notebookWindow.isVisible()) {
    if (opts?.artifactId) {
      openNotebookWindow(opts);
      return;
    }
    closeNotebookWindow();
  } else {
    openNotebookWindow(opts);
  }
}

async function callBackendJson(
  endpointPath: string,
  method: 'GET' | 'POST',
  body?: unknown
): Promise<any> {
  if (backendManager && state.backendStatus === 'disconnected') {
    await backendManager.ensureStarted();
  }
  const headers: Record<string, string> = {};
  if (body) {
    headers['Content-Type'] = 'application/json';
  }
  const authTok = backendManager?.getAuthToken() ?? '';
  if (authTok) {
    headers['X-Kurisu-Token'] = authTok;
  }
  const resp = await fetch(`http://127.0.0.1:18765${endpointPath}`, {
    method,
    headers: Object.keys(headers).length > 0 ? headers : undefined,
    body: body ? JSON.stringify(body) : undefined
  });
  return await resp.json();
}

function restoreMainAfterScreenshotIfNeeded(): void {
  if (!restoreMainAfterSnip) return;
  restoreMainAfterSnip = false;
  resyncMainWindowInteractivity();
}

function closeSnipWindow(): void {
  if (snipWindow && !snipWindow.isDestroyed()) {
    snipWindow.close();
  }
  snipWindow = null;
  capturedScreenImage = null;
  restoreMainAfterScreenshotIfNeeded();
}

async function startInteractiveScreenshot(): Promise<void> {
  if (snipWindow && !snipWindow.isDestroyed()) {
    return;
  }

  // Temporarily hide inputWindow and zero mainWindow opacity (instead of `mainWindow.hide()`)
  // so Win32 HWND z-order & mouse passthrough hooks stay 100% intact!
  const hadInputVisible = Boolean(
    inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()
  );
  const hadMainVisible = Boolean(
    mainWindow && !mainWindow.isDestroyed() && mainWindow.isVisible() && !state.hibernated
  );
  if (hadInputVisible) {
    inputWindow!.hide();
  }
  if (hadMainVisible) {
    restoreMainAfterSnip = true;
    mainWindow!.webContents.send(IPC_CHANNELS.SET_RENDER_CLOAK, true);
  }
  if (hadInputVisible || hadMainVisible) {
    await new Promise((resolve) => setTimeout(resolve, 90));
  }

  const display = screen.getPrimaryDisplay();
  const scaleFactor = display.scaleFactor || 1;
  const physWidth = Math.max(1, Math.round(display.bounds.width * scaleFactor));
  const physHeight = Math.max(1, Math.round(display.bounds.height * scaleFactor));

  const sources = await desktopCapturer.getSources({
    types: ['screen'],
    thumbnailSize: { width: physWidth, height: physHeight }
  });

  const primarySource =
    sources.find((s) => s.display_id === String(display.id)) ?? sources[0];

  if (!primarySource || primarySource.thumbnail.isEmpty()) {
    restoreMainAfterScreenshotIfNeeded();
    showInputWindow();
    pushAttachmentsToInput([], ['未能获取屏幕画面，请重试']);
    return;
  }

  capturedScreenImage = primarySource.thumbnail;
  capturedScaleFactor = capturedScreenImage.getSize().width / Math.max(1, display.bounds.width);

  const initPayload: SnipInitPayload = {
    previewDataUrl: capturedScreenImage.toDataURL(),
    screenWidth: display.bounds.width,
    screenHeight: display.bounds.height,
    scaleFactor: capturedScaleFactor
  };

  snipWindow = new BrowserWindow({
    x: display.bounds.x,
    y: display.bounds.y,
    width: display.bounds.width,
    height: display.bounds.height,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    skipTaskbar: true,
    hasShadow: false,
    focusable: true,
    alwaysOnTop: true,
    fullscreenable: false,
    show: false,
    webPreferences: {
      preload: path.resolve(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  snipWindow.setAlwaysOnTop(true, 'screen-saver');

  snipWindow.webContents.once('did-finish-load', () => {
    if (!snipWindow || snipWindow.isDestroyed()) return;
    snipWindow.webContents.send(IPC_CHANNELS.SNIP_INIT, initPayload);
    snipWindow.show();
    snipWindow.focus();
  });

  snipWindow.on('closed', () => {
    snipWindow = null;
    restoreMainAfterScreenshotIfNeeded();
  });

  if (DEV_SERVER_URL) {
    const devBase = DEV_SERVER_URL.endsWith('/') ? DEV_SERVER_URL : `${DEV_SERVER_URL}/`;
    void snipWindow.loadURL(`${devBase}snip.html`);
  } else {
    void snipWindow.loadFile(path.resolve(DESKTOP_ROOT, 'dist/renderer/snip.html'));
  }
}

function isValidCursorPoint(pt: { x: number; y: number }): boolean {
  return (
    Number.isFinite(pt.x) &&
    Number.isFinite(pt.y) &&
    Math.abs(pt.x) <= 65535 &&
    Math.abs(pt.y) <= 65535
  );
}

function startGlobalCursorPolling(): void {
  if (cursorTimer) clearInterval(cursorTimer);
  cursorTimer = setInterval(() => {
    if (!mainWindow || mainWindow.isDestroyed() || !mainWindow.isVisible() || state.hibernated) {
      return;
    }
    const cursor = screen.getCursorScreenPoint();
    if (!isValidCursorPoint(cursor)) {
      return;
    }

    // Smooth 60Hz OS-cursor-anchored physical window drag & camera pan (100% immune to Chromium
    // premature `pointerup` on `focusable: false` windows after sibling focus changes!).
    if (
      activePhysicalDrag !== null &&
      !state.lockedClickThrough &&
      !state.companionClickThrough
    ) {
      const totalDx = cursor.x - activePhysicalDrag.startCursorX;
      const totalDy = cursor.y - activePhysicalDrag.startCursorY;
      activePhysicalDrag.maxMovePx = Math.max(
        activePhysicalDrag.maxMovePx,
        Math.hypot(totalDx, totalDy)
      );

      if (activePhysicalDrag.mode === 'window') {
        const nextX = Math.round(activePhysicalDrag.winX + totalDx);
        const nextY = Math.round(activePhysicalDrag.winY + totalDy);
        const curBounds = mainWindow.getBounds();
        if (curBounds.x !== nextX || curBounds.y !== nextY) {
          mainWindow.setBounds(
            {
              x: nextX,
              y: nextY,
              width: activePhysicalDrag.winWidth,
              height: activePhysicalDrag.winHeight
            },
            false
          );
          if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
            positionInputWindow();
          }
        }
      } else if (activePhysicalDrag.mode === 'camera') {
        const stepDx = cursor.x - activePhysicalDrag.lastCursorX;
        const stepDy = cursor.y - activePhysicalDrag.lastCursorY;
        if (stepDx !== 0 || stepDy !== 0) {
          mainWindow.webContents.send(IPC_CHANNELS.CAMERA_PAN_DELTA, {
            dx: stepDx,
            dy: stepDy
          });
        }
      }
      activePhysicalDrag.lastCursorX = cursor.x;
      activePhysicalDrag.lastCursorY = cursor.y;
    }

    const bounds = mainWindow.getContentBounds();
    const localX = cursor.x - bounds.x;
    const localY = cursor.y - bounds.y;
    const insideWindow =
      localX >= 0 && localX <= bounds.width && localY >= 0 && localY <= bounds.height;

    // Character eye anchor sits around 50% width, 28% height of the window
    const anchorX = bounds.x + bounds.width * 0.5;
    const anchorY = bounds.y + bounds.height * 0.28;
    const normX = Math.max(-1, Math.min(1, (cursor.x - anchorX) / 620));
    // Screen Y grows downward; Live2D Y grows upward
    const normY = Math.max(-1, Math.min(1, (anchorY - cursor.y) / 460));

    const payload: CursorBroadcastPayload = {
      screenX: cursor.x,
      screenY: cursor.y,
      winX: bounds.x,
      winY: bounds.y,
      winWidth: bounds.width,
      winHeight: bounds.height,
      localX,
      localY,
      normX,
      normY,
      insideWindow
    };
    mainWindow.webContents.send(IPC_CHANNELS.CURSOR_UPDATE, payload);
  }, 16);
}

function createMainWindow(): void {
  const display = screen.getPrimaryDisplay();
  const area = display.workArea;
  const initX = Math.round(area.x + area.width - DEFAULT_WIN_WIDTH - 36);
  const initY = Math.round(area.y + area.height - DEFAULT_WIN_HEIGHT - 12);

  mainWindow = new BrowserWindow({
    width: DEFAULT_WIN_WIDTH,
    height: DEFAULT_WIN_HEIGHT,
    x: initX,
    y: initY,
    title: '',
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    resizable: false,
    thickFrame: false,
    roundedCorners: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    hasShadow: false,
    skipTaskbar: true,
    // Critical hard constraint: never steal keyboard focus from foreground apps/games
    focusable: false,
    alwaysOnTop: true,
    show: false,
    webPreferences: {
      preload: path.resolve(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      backgroundThrottling: false
    }
  });

  mainWindow.on('page-title-updated', (e) => {
    e.preventDefault();
  });

  mainWindow.setAlwaysOnTop(true, 'screen-saver');
  mainWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  win32MouseBridge?.setTargetHwnd(readBrowserWindowHwndUint32(mainWindow));
  applyIgnoreMouse(true);

  mainWindow.once('ready-to-show', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    // showInactive guarantees zero focus stealing on launch
    mainWindow.showInactive();
    mainWindow.setAlwaysOnTop(true, 'screen-saver');
    win32MouseBridge?.setTargetHwnd(readBrowserWindowHwndUint32(mainWindow));
    scrubFramelessWindowGdi(mainWindow);
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
    closeSnipWindow();
    closeSettingsWindow();
    if (inputWindow && !inputWindow.isDestroyed()) {
      inputWindow.destroy();
      inputWindow = null;
    }
  });

  if (DEV_SERVER_URL) {
    void mainWindow.loadURL(DEV_SERVER_URL);
  } else {
    const indexHtml = path.resolve(DESKTOP_ROOT, 'dist/renderer/index.html');
    void mainWindow.loadFile(indexHtml, {
      query: IS_SMOKE_TEST ? { smoke: '1' } : undefined
    });
  }
}

function setupIpc(): void {
  ipcMain.handle(IPC_CHANNELS.GET_STATE, () => ({ ...state }));

  ipcMain.on(IPC_CHANNELS.SET_IGNORE_MOUSE, (_event, ignore: boolean) => {
    applyIgnoreMouse(Boolean(ignore));
  });

  ipcMain.on(IPC_CHANNELS.REPORT_HOVER_HIT, (_event, report: RendererHoverReport) => {
    if (!report || typeof report !== 'object') return;
    latestHoverReport = {
      ignore: Boolean(report.ignore),
      overCharacterOrBubble: Boolean(report.overCharacterOrBubble),
      overOverlayControl: Boolean(report.overOverlayControl),
      localX: Number(report.localX) || 0,
      localY: Number(report.localY) || 0,
      updatedAt: Date.now()
    };
    applyIgnoreMouse(Boolean(report.ignore));
  });

  function beginFallbackDomDragOrPan(mode: 'window' | 'camera'): boolean {
    if (
      !mainWindow ||
      mainWindow.isDestroyed() ||
      state.lockedClickThrough ||
      state.companionClickThrough
    ) {
      return false;
    }
    if (state.win32PhysicalMouseActive) {
      return true;
    }
    const cursor = screen.getCursorScreenPoint();
    if (!isValidCursorPoint(cursor)) {
      activePhysicalDrag = null;
      return false;
    }
    const bounds = mainWindow.getBounds();
    const contentBounds = mainWindow.getContentBounds();
    activePhysicalDrag = {
      mode,
      button: mode === 'window' ? 'left' : 'right',
      startCursorX: cursor.x,
      startCursorY: cursor.y,
      lastCursorX: cursor.x,
      lastCursorY: cursor.y,
      startLocalX: cursor.x - contentBounds.x,
      startLocalY: cursor.y - contentBounds.y,
      winX: bounds.x,
      winY: bounds.y,
      winWidth: bounds.width,
      winHeight: bounds.height,
      maxMovePx: 0,
      usingWin32Bridge: false
    };
    applyIgnoreMouse(false);
    return false;
  }

  ipcMain.handle(IPC_CHANNELS.START_WINDOW_DRAG, () => {
    return beginFallbackDomDragOrPan('window');
  });

  ipcMain.handle(IPC_CHANNELS.START_CAMERA_PAN, () => {
    return beginFallbackDomDragOrPan('camera');
  });

  ipcMain.on(IPC_CHANNELS.END_WINDOW_DRAG, () => {
    // CRITICAL: When Win32 physical button tracking is active, NEVER let Chromium's premature
    // synthetic `pointerup` on `focusable: false` abort an ongoing physical drag!
    if (activePhysicalDrag?.usingWin32Bridge) {
      return;
    }
    finishPhysicalDrag(false);
  });

  ipcMain.on(IPC_CHANNELS.MOVE_WINDOW_BY, (_event, dx: number, dy: number) => {
    if (
      !mainWindow ||
      mainWindow.isDestroyed() ||
      state.lockedClickThrough ||
      state.companionClickThrough
    ) {
      return;
    }
    if (!Number.isFinite(dx) || !Number.isFinite(dy)) return;
    const [x, y] = mainWindow.getPosition();
    mainWindow.setPosition(Math.round(x + dx), Math.round(y + dy), false);
    if (inputWindow && !inputWindow.isDestroyed() && inputWindow.isVisible()) {
      positionInputWindow();
    }
  });

  ipcMain.on(IPC_CHANNELS.SCALE_WINDOW, (_event, factor: number) => {
    if (state.lockedClickThrough || state.companionClickThrough) return;
    if (!Number.isFinite(factor) || factor <= 0) return;
    resizeWindowAnchoredBottomCenter(windowScale * factor);
  });

  ipcMain.on(IPC_CHANNELS.RESET_WINDOW_SIZE, () => {
    resizeWindowAnchoredBottomCenter(1.0);
  });

  ipcMain.on(
    IPC_CHANNELS.APPLY_WINDOW_CONTROL,
    (_event, action: WindowAction, fps?: FpsOption) => {
      applyWindowAction(action, fps);
    }
  );

  ipcMain.on(IPC_CHANNELS.SET_FPS, (_event, fps: FpsOption) => {
    if ((fps === 30 || fps === 60) && state.fps !== fps) {
      state.fps = fps;
      broadcastState('user');
    }
  });

  ipcMain.on(IPC_CHANNELS.SET_LOCKED, (_event, locked: boolean) => {
    state.lockedClickThrough = Boolean(locked);
    if (state.lockedClickThrough) {
      applyIgnoreMouse(true);
    }
    broadcastState('user');
  });

  ipcMain.on(IPC_CHANNELS.SET_COMPANION_THROUGH, (_event, active: boolean) => {
    const next = Boolean(active);
    if (state.companionClickThrough !== next) {
      state.companionClickThrough = next;
      if (next) {
        applyIgnoreMouse(true);
      }
      broadcastState('server');
    }
  });

  ipcMain.on(IPC_CHANNELS.SET_COMPANION_MODE, (_event, active: boolean) => {
    const next = Boolean(active);
    const nextThrough = next;
    if (state.companionMode !== next || state.companionClickThrough !== nextThrough) {
      state.companionMode = next;
      state.companionClickThrough = nextThrough;
      if (nextThrough) {
        applyIgnoreMouse(true);
      } else {
        resyncMainWindowInteractivity();
      }
      broadcastState('server');
    }
  });

  ipcMain.on(IPC_CHANNELS.SET_PROACTIVE_SCREEN, (_event, enabled: boolean) => {
    const next = Boolean(enabled);
    if (state.proactiveScreen !== next) {
      state.proactiveScreen = next;
      broadcastState('user');
      void callBackendJson('/api/settings/perception', 'POST', {
        proactive_screen_enabled: next
      }).catch(() => {
        // WS system.toggle already updated runtime memory; ignore offline persistence errors
      });
    }
  });

  ipcMain.on(IPC_CHANNELS.WAKE_FROM_HIBERNATE, () => {
    triggerManualWakeRestore();
  });

  ipcMain.on(IPC_CHANNELS.EXIT_COMPANION_MODE, () => {
    triggerManualExitCompanion();
  });

  ipcMain.on(IPC_CHANNELS.SET_BUBBLE_MUTE, (_event, muted: boolean) => {
    const isMuted = Boolean(muted);
    const nextMode: TtsMode = isMuted ? 'bubble_only' : 'fish_audio';
    if (state.ttsMode !== nextMode || state.bubbleOnlyMute !== isMuted) {
      state.bubbleOnlyMute = isMuted;
      state.ttsMode = nextMode;
      broadcastState('user');
    }
  });

  ipcMain.on(IPC_CHANNELS.SET_TTS_MODE, (_event, mode: TtsMode) => {
    if (mode !== 'bubble_only' && mode !== 'fish_audio' && mode !== 'gpt_sovits') {
      return;
    }
    const nextMute = mode === 'bubble_only';
    if (state.ttsMode !== mode || state.bubbleOnlyMute !== nextMute) {
      state.ttsMode = mode;
      state.bubbleOnlyMute = nextMute;
      broadcastState('user');
    }
  });

  ipcMain.on(IPC_CHANNELS.SET_CONFIRM_SHORTCUTS, (_event, active: boolean) => {
    if (active) {
      registerConfirmShortcuts();
      if (IS_E2E_SMOKE && (E2E_AUTO_CONFIRM === 'yes' || E2E_AUTO_CONFIRM === 'no')) {
        const choice = E2E_AUTO_CONFIRM;
        setTimeout(() => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            void mainWindow.webContents.executeJavaScript(
              `document.querySelector('.kurisu-confirm-btn.${choice}')?.click();`
            );
          }
        }, 250);
      }
    } else {
      unregisterConfirmShortcuts();
    }
  });

  ipcMain.on(IPC_CHANNELS.TOGGLE_INPUT_WINDOW, () => {
    toggleInputWindow();
  });

  ipcMain.on(IPC_CHANNELS.HIDE_INPUT_WINDOW, () => {
    hideInputWindow();
  });

  ipcMain.on(IPC_CHANNELS.SET_INPUT_DRAFT_ACTIVE, (_event, hasDraft: boolean) => {
    inputWindowHasDraft = Boolean(hasDraft);
  });

  ipcMain.on(IPC_CHANNELS.SUBMIT_CHAT, (_event, payload: ChatSubmissionPayload) => {
    inputWindowHasDraft = false;
    hideInputWindow();
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send(IPC_CHANNELS.CHAT_SUBMITTED, payload);
    }
  });

  ipcMain.handle(IPC_CHANNELS.READ_CLIPBOARD_ATTACHMENT, () => {
    return readClipboardAsAttachment();
  });

  ipcMain.handle(IPC_CHANNELS.READ_LOCAL_FILES, (_event, filePaths: string[]) => {
    return readLocalFilesAsAttachments(Array.isArray(filePaths) ? filePaths : []);
  });

  ipcMain.handle(IPC_CHANNELS.OPEN_INPUT_WITH_FILES, (_event, filePaths: string[]) => {
    const result = readLocalFilesAsAttachments(Array.isArray(filePaths) ? filePaths : []);
    showInputWindow();
    if (result.attachments.length > 0 || result.warnings.length > 0) {
      pushAttachmentsToInput(result.attachments, result.warnings);
    }
  });

  ipcMain.handle(IPC_CHANNELS.START_SCREENSHOT_CAPTURE, async () => {
    await startInteractiveScreenshot();
  });

  ipcMain.on(IPC_CHANNELS.SNIP_COMPLETE, (_event, rect: SnipCropRect | null) => {
    const fullImg = capturedScreenImage;
    const scale = capturedScaleFactor;
    closeSnipWindow();

    if (rect && fullImg && !fullImg.isEmpty()) {
      const cropped = cropCapturedImage(fullImg, rect, scale);
      if (!cropped.isEmpty()) {
        const attachment = createScreenshotAttachmentFromImage(cropped);
        showInputWindow();
        pushAttachmentsToInput([attachment]);
        return;
      }
    }
    showInputWindow();
  });

  ipcMain.on(IPC_CHANNELS.OPEN_SETTINGS_WINDOW, (_event, tab?: SettingsTabName) => {
    const resolvedTab: SettingsTabName =
      tab === 'api' || tab === 'audio' || tab === 'memory' || tab === 'tools'
        ? tab
        : 'persona';
    openSettingsWindow(resolvedTab);
  });

  ipcMain.on(IPC_CHANNELS.CLOSE_SETTINGS_WINDOW, () => {
    closeSettingsWindow();
  });

  ipcMain.handle(IPC_CHANNELS.GET_LLM_SETTINGS, async () => {
    try {
      return await callBackendJson('/api/settings/llm', 'GET');
    } catch (err) {
      return {
        ok: false,
        error: `无法连接本地核心服务 (127.0.0.1:18765)：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.SAVE_LLM_SETTINGS,
    async (_event, payload: LlmSettingsSavePayload) => {
      try {
        return await callBackendJson('/api/settings/llm', 'POST', payload);
      } catch (err) {
        return {
          ok: false,
          error: `保存失败，无法连接本地核心服务：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.LIST_LLM_MODELS,
    async (_event, payload: Omit<LlmProbePayload, 'model'> & { model?: string }) => {
      try {
        return await callBackendJson('/api/settings/llm/models', 'POST', payload);
      } catch (err) {
        return {
          ok: false,
          models: [],
          error: `获取模型列表失败，无法连接本地核心服务：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.TEST_LLM_SETTINGS, async (_event, payload: LlmProbePayload) => {
    try {
      return await callBackendJson('/api/settings/llm/test', 'POST', payload);
    } catch (err) {
      return {
        ok: false,
        error: `测试失败，无法连接本地核心服务：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.GET_PERSONA_SETTINGS, async () => {
    try {
      const res = await callBackendJson('/api/settings/persona', 'GET');
      applyPersonaViewToState(res, false);
      return res;
    } catch (err) {
      return {
        ok: false,
        active_preset_id: state.activePresetId || 'kurisu_amadeus_default',
        presets: [],
        default_preset: null,
        live2d_protocol_preview: '',
        error: `无法读取人设配置：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.SAVE_PERSONA_SETTINGS,
    async (_event, payload: PersonaSavePayload) => {
      try {
        const res = await callBackendJson('/api/settings/persona', 'POST', payload);
        applyPersonaViewToState(res, false);
        return res;
      } catch (err) {
        return {
          ok: false,
          active_preset_id: state.activePresetId || 'kurisu_amadeus_default',
          presets: [],
          default_preset: null,
          live2d_protocol_preview: '',
          error: `保存人设失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.RESET_PERSONA_SETTINGS, async () => {
    try {
      const res = await callBackendJson('/api/settings/persona/reset', 'POST', {});
      applyPersonaViewToState(res, false);
      return res;
    } catch (err) {
      return {
        ok: false,
        active_preset_id: state.activePresetId || 'kurisu_amadeus_default',
        presets: [],
        default_preset: null,
        live2d_protocol_preview: '',
        error: `恢复默认人设失败：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.GET_AUDIO_SETTINGS, async () => {
    try {
      return await callBackendJson('/api/settings/audio', 'GET');
    } catch (err) {
      return {
        ok: false,
        error: `无法读取语音与听觉设置：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.SAVE_AUDIO_SETTINGS,
    async (_event, payload: AudioSettingsSavePayload) => {
      try {
        const res = (await callBackendJson(
          '/api/settings/audio',
          'POST',
          payload
        )) as AudioSettingsView;
        if (res && res.ok && res.tts) {
          const nextMode = res.tts.mode;
          const nextMute = nextMode === 'bubble_only';
          const nextShowBubble = Boolean(res.tts.show_bubble_with_voice);
          if (
            state.ttsMode !== nextMode ||
            state.bubbleOnlyMute !== nextMute ||
            state.showBubbleWithVoice !== nextShowBubble
          ) {
            state.ttsMode = nextMode;
            state.bubbleOnlyMute = nextMute;
            state.showBubbleWithVoice = nextShowBubble;
            broadcastState('user');
          } else {
            trayManager?.rebuildMenu(state);
          }
        }
        return res;
      } catch (err) {
        return {
          ok: false,
          error: `保存语音与听觉设置失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.TEST_AUDIO_SETTINGS, async (_event, payload: AudioTestPayload) => {
    try {
      return await callBackendJson('/api/settings/audio/test', 'POST', payload);
    } catch (err) {
      return {
        ok: false,
        error: `语音测试失败，无法连接本地核心服务：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.GET_STT_SETTINGS, async () => {
    try {
      const res = (await callBackendJson('/api/settings/stt', 'GET')) as SttSettingsView;
      if (res && typeof res.enabled === 'boolean') {
        state.sttEnabled = res.enabled;
        if (res.mode === 'auto' || res.mode === 'ptt') state.sttMode = res.mode;
        if (res.provider) state.sttProvider = res.provider;
        if (typeof res.ptt_hotkey === 'string' && res.ptt_hotkey.trim()) {
          state.sttPttHotkey = res.ptt_hotkey.trim();
        }
        if (typeof res.mic_device_id === 'string') {
          state.sttMicDeviceId = res.mic_device_id;
        }
        if (typeof res.pause_in_companion_game === 'boolean') {
          state.sttPauseInCompanionGame = res.pause_in_companion_game;
        }
        trayManager?.rebuildMenu(state);
      }
      return { ok: true, ...res };
    } catch (err) {
      return {
        ok: false,
        enabled: state.sttEnabled,
        mode: state.sttMode,
        ptt_hotkey: state.sttPttHotkey,
        mic_device_id: state.sttMicDeviceId,
        pause_in_companion_game: state.sttPauseInCompanionGame,
        provider: state.sttProvider === 'disabled' ? 'bailian' : state.sttProvider,
        bailian: {
          api_key_configured: false,
          api_key: '',
          clear_api_key: false,
          region: 'auto',
          detected_region: '',
          model: 'qwen-audio-3.1-asr-flash-streaming',
          hotwords_enabled: true
        },
        soniox: {
          api_key_configured: false,
          api_key: '',
          clear_api_key: false,
          model: 'stt-rt-v6',
          proxy_url: ''
        },
        local_offline: {
          base_url: 'http://127.0.0.1:9890',
          endpoint: '/v1/audio/transcriptions',
          model: 'sensevoice-small',
          language: 'auto'
        },
        error: `无法读取语音识别设置：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.SAVE_STT_SETTINGS,
    async (_event, payload: Partial<SttSettingsData>) => {
      try {
        const res = (await callBackendJson(
          '/api/settings/stt',
          'POST',
          payload
        )) as SttSettingsView;
        if (res && typeof res.enabled === 'boolean') {
          state.sttEnabled = res.enabled;
          if (res.mode === 'auto' || res.mode === 'ptt') state.sttMode = res.mode;
          if (res.provider) state.sttProvider = res.provider;
          if (typeof res.ptt_hotkey === 'string' && res.ptt_hotkey.trim()) {
            const nextHotkey = res.ptt_hotkey.trim();
            if (nextHotkey !== state.sttPttHotkey) {
              state.sttPttHotkey = nextHotkey;
              registerPttShortcut(nextHotkey);
            }
          }
          if (typeof res.mic_device_id === 'string') {
            state.sttMicDeviceId = res.mic_device_id;
          }
          if (typeof res.pause_in_companion_game === 'boolean') {
            state.sttPauseInCompanionGame = res.pause_in_companion_game;
          }
          broadcastState('user');
        }
        return { ok: true, ...res };
      } catch (err) {
        return {
          ok: false,
          error: `保存语音识别设置失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.TEST_STT_SETTINGS,
    async (_event, payload?: Partial<SttSettingsData>) => {
      try {
        return await callBackendJson('/api/settings/stt/test', 'POST', payload ?? {});
      } catch (err) {
        return {
          ok: false,
          provider: payload?.provider ?? state.sttProvider,
          detected_region: '',
          latency_ms: 0,
          detail: `测试语音识别连通性失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.on(IPC_CHANNELS.STT_PTT_COMMAND, (_event, command: SttPttCommand) => {
    if (command === 'start' || command === 'stop' || command === 'toggle') {
      dispatchSttPttCommand(command);
    }
  });

  ipcMain.on(IPC_CHANNELS.SET_STT_QUICK_MODE, (_event, mode: SttQuickMode) => {
    if (mode === 'off' || mode === 'auto' || mode === 'ptt') {
      applySttQuickMode(mode);
    }
  });

  ipcMain.handle(IPC_CHANNELS.GET_MEMORIES, async (_event, query?: string) => {
    try {
      const trimmed = typeof query === 'string' ? query.trim() : '';
      const urlPath = trimmed
        ? `/api/memories?q=${encodeURIComponent(trimmed)}`
        : '/api/memories';
      return await callBackendJson(urlPath, 'GET');
    } catch (err) {
      return {
        ok: false,
        facts: [],
        episodes: [],
        profile: [],
        error: `无法读取记忆库：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.MUTATE_MEMORY,
    async (_event, payload: MemoryMutatePayload) => {
      try {
        return await callBackendJson('/api/memories/mutate', 'POST', payload);
      } catch (err) {
        return {
          ok: false,
          facts: [],
          episodes: [],
          profile: [],
          error: `修改记忆失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.EXPORT_MEMORIES, async () => {
    try {
      return await callBackendJson('/api/memories/export', 'GET');
    } catch (err) {
      return {
        ok: false,
        error: `导出记忆备份失败：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.GET_TOOLS_SETTINGS, async () => {
    try {
      const res = await callBackendJson('/api/settings/tools', 'GET');
      return { ok: true, ...res };
    } catch (err) {
      return {
        ok: false,
        web_search_enabled: true,
        search_provider: 'duckduckgo',
        tavily_api_key_configured: false,
        tavily_api_key: '',
        clear_tavily_api_key: false,
        bocha_api_key_configured: false,
        bocha_api_key: '',
        clear_bocha_api_key: false,
        proxy_url: '',
        notes_output_dir: 'data/notes',
        allowed_organize_dirs: [],
        require_confirm_for_writes: true,
        error: `无法读取实用工具与安全设置：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.SAVE_TOOLS_SETTINGS,
    async (_event, payload: Record<string, unknown>) => {
      try {
        const res = await callBackendJson('/api/settings/tools', 'POST', payload);
        return { ok: true, ...res };
      } catch (err) {
        return {
          ok: false,
          error: `保存实用工具与安全设置失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.OPEN_TOOLS_FOLDER,
    async (_event, rawDir?: string) => {
      try {
        const cleaned =
          (typeof rawDir === 'string' ? rawDir : '')
            .trim()
            .replace(/^["']+|["']+$/g, '')
            .trim() || 'data/notes';
        const resolved = path.isAbsolute(cleaned)
          ? path.resolve(cleaned)
          : path.resolve(REPO_ROOT, 'services/core', cleaned);
        fs.mkdirSync(resolved, { recursive: true });
        const errMsg = await shell.openPath(resolved);
        if (errMsg) {
          return { ok: false, path: resolved, error: `打开文件夹失败：${errMsg}` };
        }
        return { ok: true, path: resolved };
      } catch (err) {
        return {
          ok: false,
          error: `无法打开目标文件夹：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.on(IPC_CHANNELS.OPEN_NOTEBOOK_WINDOW, (_event, opts) => {
    openNotebookWindow(opts);
  });

  ipcMain.on(IPC_CHANNELS.TOGGLE_NOTEBOOK_WINDOW, (_event, opts) => {
    toggleNotebookWindow(opts);
  });

  ipcMain.on(IPC_CHANNELS.CLOSE_NOTEBOOK_WINDOW, () => {
    closeNotebookWindow();
  });

  ipcMain.handle(
    IPC_CHANNELS.GET_NOTEBOOK_ARTIFACTS,
    async (_event, query?: string, limit = 50) => {
      try {
        const q = typeof query === 'string' ? query.trim() : '';
        const lim = Number.isFinite(limit) ? Math.max(1, Math.min(200, Math.floor(limit))) : 50;
        const urlPath = `/api/notebook/artifacts?q=${encodeURIComponent(q)}&limit=${lim}`;
        const res = await callBackendJson(urlPath, 'GET');
        return adaptBackendArtifactsList(res);
      } catch (err) {
        return {
          ok: false,
          artifacts: [],
          error: `无法读取实验笔记列表：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.GET_NOTEBOOK_ARTIFACT_DETAIL,
    async (_event, artifactId: string) => {
      try {
        const id = encodeURIComponent(String(artifactId || '').trim());
        const res = await callBackendJson(`/api/notebook/artifacts/${id}`, 'GET');
        return adaptBackendArtifactDetail(res);
      } catch (err) {
        return {
          ok: false,
          artifact: null,
          error: `无法读取笔记详情：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.MUTATE_NOTEBOOK_ARTIFACT,
    async (_event, payload: Record<string, unknown>) => {
      try {
        const body = toBackendArtifactMutateBody(payload);
        const res = await callBackendJson('/api/notebook/artifacts/mutate', 'POST', body);
        return adaptBackendArtifactMutateResult(res);
      } catch (err) {
        return {
          ok: false,
          error: `操作实验笔记失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.GET_NOTEBOOK_HISTORY,
    async (_event, query?: string, limit = 80) => {
      try {
        const q = typeof query === 'string' ? query.trim() : '';
        const lim = Number.isFinite(limit) ? Math.max(1, Math.min(200, Math.floor(limit))) : 80;
        const urlPath = `/api/notebook/history?q=${encodeURIComponent(q)}&limit=${lim}`;
        const res = await callBackendJson(urlPath, 'GET');
        return adaptBackendHistoryList(res);
      } catch (err) {
        return {
          ok: false,
          items: [],
          error: `无法读取对话历史：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.CLEAR_NOTEBOOK_HISTORY, async () => {
    try {
      const res = await callBackendJson('/api/notebook/history/clear', 'POST', {});
      return { ok: true, ...res };
    } catch (err) {
      return {
        ok: false,
        error: `清空对话历史失败：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.GET_NOTEBOOK_TASKS, async () => {
    try {
      const res = await callBackendJson('/api/notebook/tasks', 'GET');
      return adaptBackendTasksView(res);
    } catch (err) {
      return {
        ok: false,
        tasks: [],
        todos: [],
        pomodoro: null,
        error: `无法读取日程与任务：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.MUTATE_NOTEBOOK_TODO,
    async (_event, payload: Record<string, unknown>) => {
      try {
        const res = await callBackendJson('/api/notebook/todos/mutate', 'POST', payload);
        return adaptBackendTasksView(res);
      } catch (err) {
        return {
          ok: false,
          tasks: [],
          todos: [],
          pomodoro: null,
          error: `更新待办失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.MUTATE_NOTEBOOK_POMODORO,
    async (_event, payload: Record<string, unknown>) => {
      try {
        const res = await callBackendJson('/api/notebook/pomodoro/mutate', 'POST', payload);
        return adaptBackendTasksView(res);
      } catch (err) {
        return {
          ok: false,
          tasks: [],
          todos: [],
          pomodoro: null,
          error: `操作番茄钟失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.GET_MCP_SETTINGS, async () => {
    try {
      const res = await callBackendJson('/api/settings/mcp', 'GET');
      return { ok: true, enabled: false, total_tools: 0, servers: [], ...res };
    } catch (err) {
      return {
        ok: false,
        enabled: false,
        total_tools: 0,
        servers: [],
        error: `无法读取 MCP 扩展坞设置：${err instanceof Error ? err.message : String(err)}`
      };
    }
  });

  ipcMain.handle(
    IPC_CHANNELS.SAVE_MCP_SETTINGS,
    async (_event, payload: Record<string, unknown>) => {
      try {
        const res = await callBackendJson('/api/settings/mcp', 'POST', payload);
        return { ok: true, enabled: false, total_tools: 0, servers: [], ...res };
      } catch (err) {
        return {
          ok: false,
          enabled: false,
          total_tools: 0,
          servers: [],
          error: `保存 MCP 扩展坞设置失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(
    IPC_CHANNELS.PROBE_MCP_SERVER,
    async (_event, payload: Record<string, unknown>) => {
      try {
        const body = unwrapMcpProbePayload(payload);
        const res = await callBackendJson('/api/settings/mcp/probe', 'POST', body);
        return { ok: false, latency_ms: 0, tools: [], detail: '', ...res };
      } catch (err) {
        return {
          ok: false,
          latency_ms: 0,
          tools: [],
          detail: `测试 MCP 连接失败：${err instanceof Error ? err.message : String(err)}`
        };
      }
    }
  );

  ipcMain.handle(IPC_CHANNELS.GET_LOCALE_SETTINGS, async () => {
    if (!IS_SMOKE_TEST) {
      try {
        const res = await callBackendJson('/api/settings/locale', 'GET');
        if (res && typeof res === 'object') {
          state.localePreference = normalizeLocalePreference(
            res.preference ?? state.localePreference
          );
          state.locale = normalizeSupportedLocale(res.locale, state.locale);
          if (typeof res.active_preset_id === 'string') {
            lastActivePresetId = res.active_preset_id;
          }
          return {
            ok: res.ok !== false,
            preference: state.localePreference,
            locale: state.locale,
            active_preset_id: lastActivePresetId
          };
        }
      } catch {
        // fall back to local resolved locale
      }
    }
    return {
      ok: true,
      preference: state.localePreference,
      locale: state.locale,
      active_preset_id: lastActivePresetId
    };
  });

  ipcMain.handle(
    IPC_CHANNELS.SET_LOCALE_PREFERENCE,
    async (_event, preference: LocalePreference, syncBuiltinPersona = true) => {
      return await applyLocalePreference(preference, syncBuiltinPersona !== false);
    }
  );

  ipcMain.on(IPC_CHANNELS.SMOKE_STATUS, (_event, report) => {
    if (!IS_SMOKE_TEST) return;
    if (smokeTimeoutTimer) {
      clearTimeout(smokeTimeoutTimer);
      smokeTimeoutTimer = null;
    }
    console.log(`SMOKE_REPORT=${JSON.stringify(report)}`);
    const exitCode = report && report.ok ? 0 : 1;
    setTimeout(() => {
      app.exit(exitCode);
    }, 150);
  });
}

const hasSingleInstanceLock =
  IS_SMOKE_TEST || IS_E2E_SMOKE ? true : app.requestSingleInstanceLock();

if (!hasSingleInstanceLock) {
  app.quit();
} else {
  if (!IS_SMOKE_TEST && !IS_E2E_SMOKE) {
    app.on('second-instance', () => {
      applyWindowAction('restore_show');
    });
  }

  app.whenReady().then(() => {
  // Re-resolve OS locale now that Electron app is ready
  state.locale = resolveEffectiveLocale(state.localePreference);
  // Explicitly grant local microphone (`media`) permission ONLY for Kurisu's own trusted renderer windows
  session.defaultSession.setPermissionCheckHandler((webContents, permission, requestingOrigin) => {
    if (permission === 'media') {
      const targetUrl = requestingOrigin || webContents?.getURL() || '';
      return isTrustedRendererUrl(targetUrl);
    }
    return false;
  });
  session.defaultSession.setPermissionRequestHandler(
    (webContents, permission, callback, details) => {
      const targetUrl = details.requestingUrl || webContents?.getURL() || '';
      callback(permission === 'media' && isTrustedRendererUrl(targetUrl));
    }
  );

  registerAssetProtocol();
  setupIpc();

  if (!IS_SMOKE_TEST) {
    if (!IS_E2E_SMOKE) {
      win32MouseBridge = new Win32MouseBridge(REPO_ROOT, true, {
        onReady: () => {
          state.win32PhysicalMouseActive = true;
          if (mainWindow && !mainWindow.isDestroyed()) {
            win32MouseBridge?.setTargetHwnd(readBrowserWindowHwndUint32(mainWindow));
          }
          if (lastIgnoreMouse !== null) {
            win32MouseBridge?.syncIgnoreMouse(lastIgnoreMouse);
          }
          broadcastState('init');
        },
        onButtonDown: (ev) => {
          void handlePhysicalMouseDown(ev);
        },
        onButtonUp: (button) => {
          handlePhysicalMouseUp(button);
        }
      });
    }
    backendManager = new PythonBackendManager({
      repoRoot: REPO_ROOT,
      onStatusChange: (nextStatus) => {
        if (state.backendStatus !== nextStatus) {
          state.backendStatus = nextStatus;
          broadcastState('server');
          if (nextStatus === 'managed' || nextStatus === 'external') {
            void syncLocaleFromBackend();
            void syncPersonaFromBackend(false);
          }
        }
      }
    });
    state.gatewayToken = backendManager.getAuthToken();
  }

  createMainWindow();

  if (!IS_SMOKE_TEST) {
    const shortcutLabel = registerInputShortcut();
    const restoreShortcutLabel = registerRestoreShortcut();
    const notebookShortcutLabel = registerNotebookShortcut();
    registerPttShortcut(state.sttPttHotkey);
    trayManager = new KurisuTrayManager(
      REPO_ROOT,
      state,
      {
      onToggleInputWindow: () => {
        toggleInputWindow();
      },
      onToggleNotebookWindow: () => {
        toggleNotebookWindow();
      },
      onOpenSettings: (tab) => {
        openSettingsWindow(tab);
      },
      onSelectPersonaPreset: (presetId) => {
        void selectPersonaFromTray(presetId);
      },
      onSetLocalePreference: (pref) => {
        void applyLocalePreference(pref, true);
      },
      onSetFps: (fps) => {
        if (state.fps !== fps) {
          state.fps = fps;
          broadcastState('user');
        }
      },
      onToggleLock: () => {
        state.lockedClickThrough = !state.lockedClickThrough;
        if (state.lockedClickThrough) {
          applyIgnoreMouse(true);
        }
        broadcastState('user');
      },
      onToggleProactiveScreen: () => {
        state.proactiveScreen = !state.proactiveScreen;
        broadcastState('user');
        void callBackendJson('/api/settings/perception', 'POST', {
          proactive_screen_enabled: state.proactiveScreen
        }).catch(() => {
          // WS system.toggle already updated runtime memory; ignore offline persistence errors
        });
      },
      onSetBanterFrequency: (freq) => {
        if (state.banterFrequency !== freq) {
          state.banterFrequency = freq;
          broadcastState('user');
          void callBackendJson('/api/settings/perception', 'POST', {
            banter_frequency: freq
          }).catch(() => {
            // ignore offline persistence errors
          });
        }
      },
      onSetTtsMode: (mode) => {
        const nextMute = mode === 'bubble_only';
        if (state.ttsMode !== mode || state.bubbleOnlyMute !== nextMute) {
          state.ttsMode = mode;
          state.bubbleOnlyMute = nextMute;
          broadcastState('user');
          // Persist player's Tray TTS choice to settings.toml asynchronously so Console & restarts stay aligned
          const ttsPatch =
            mode === 'bubble_only'
              ? { enabled: false }
              : { enabled: true, preferred_engine: mode };
          void callBackendJson('/api/settings/audio', 'POST', { tts: ttsPatch }).catch(() => {
            // In-memory WS system.toggle already took effect; ignore offline persistence errors
          });
        }
      },
      onSetSttQuickMode: (quickMode) => {
        applySttQuickMode(quickMode);
      },
      onToggleMockPanel: () => {
        state.mockPanelVisible = !state.mockPanelVisible;
        broadcastState();
      },
      onResetView: () => {
        triggerResetViewAndWindow();
      },
      onMoveToCorner: () => {
        moveWindowToSafeCorner();
      },
      onSleepHibernate: () => {
        void triggerManualSleepHibernate();
      },
      onRestoreShow: () => {
        triggerManualWakeRestore();
      },
      onExitCompanionMode: () => {
        triggerManualExitCompanion();
      },
      onReconnectBackend: () => {
        void backendManager?.ensureStarted();
      },
      onQuit: () => {
        app.quit();
      }
    },
    shortcutLabel,
    restoreShortcutLabel,
    notebookShortcutLabel);

    const startPromise = backendManager?.ensureStarted();
    if (IS_E2E_SMOKE && startPromise) {
      void startPromise.then((status) => {
        console.log(
          `E2E_BACKEND_STATUS=${JSON.stringify({
            status,
            managedPid: backendManager?.getManagedPid() ?? null,
            error: backendManager?.getLastError() ?? null
          })}`
        );
      });
      if (E2E_QUIT_FILE) {
        const quitWatcher = setInterval(() => {
          if (fs.existsSync(E2E_QUIT_FILE)) {
            clearInterval(quitWatcher);
            app.quit();
          }
        }, 150);
      }
    }
  } else {
    smokeTimeoutTimer = setTimeout(() => {
      console.error('SMOKE_REPORT={"ok":false,"error":"Smoke test timed out after 25s"}');
      app.exit(1);
    }, 25_000);
  }

    startGlobalCursorPolling();
  });
}

app.on('before-quit', (event) => {
  if (quitCleanupDone) return;
  if (!backendManager || !backendManager.hasManagedProcess()) {
    quitCleanupDone = true;
    return;
  }
  event.preventDefault();
  void backendManager.stop().finally(() => {
    quitCleanupDone = true;
    app.quit();
  });
});

app.on('will-quit', () => {
  if (cursorTimer) {
    clearInterval(cursorTimer);
    cursorTimer = null;
  }
  unregisterConfirmShortcuts();
  unregisterInputShortcut();
  unregisterRestoreShortcut();
  unregisterNotebookShortcut();
  unregisterPttShortcut();
  closeSnipWindow();
  closeSettingsWindow();
  closeNotebookWindow();
  if (inputWindow && !inputWindow.isDestroyed()) {
    inputWindow.destroy();
    inputWindow = null;
  }
  backendManager?.stopSyncFallback();
  win32MouseBridge?.dispose();
  win32MouseBridge = null;
  trayManager?.dispose();
  trayManager = null;
});

app.on('window-all-closed', () => {
  app.quit();
});
