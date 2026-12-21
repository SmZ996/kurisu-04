import { Menu, Tray, nativeImage } from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import {
  filterPresetsForTray,
  formatShortPersonaLabel,
  type BackendStatus,
  type BanterFrequency,
  type DesktopStateSnapshot,
  type SettingsTabName,
  type SttQuickMode
} from '../shared/ipc';
import type { FpsOption, TtsMode } from '../shared/protocol';
import {
  formatLocaleDisplayName,
  t,
  type LocalePreference,
  type SupportedLocale
} from '../shared/i18n';

export interface TrayCallbacks {
  onToggleInputWindow: () => void;
  onToggleNotebookWindow: () => void;
  onOpenSettings: (tab: SettingsTabName) => void;
  onSelectPersonaPreset: (presetId: string) => void;
  onSetLocalePreference: (preference: LocalePreference) => void;
  onSetFps: (fps: FpsOption) => void;
  onToggleLock: () => void;
  onToggleProactiveScreen: () => void;
  onSetBanterFrequency: (freq: BanterFrequency) => void;
  onSetTtsMode: (mode: TtsMode) => void;
  onSetSttQuickMode: (mode: SttQuickMode) => void;
  onToggleMockPanel: () => void;
  onResetView: () => void;
  onMoveToCorner: () => void;
  onSleepHibernate: () => void;
  onRestoreShow: () => void;
  onExitCompanionMode: () => void;
  onReconnectBackend: () => void;
  onQuit: () => void;
}

function formatTtsModeShort(mode: TtsMode, locale: SupportedLocale): string {
  switch (mode) {
    case 'fish_audio':
      return t(locale, 'tray.voice.short.fish');
    case 'gpt_sovits':
      return t(locale, 'tray.voice.short.sovits');
    default:
      return t(locale, 'tray.voice.short.bubble');
  }
}

function formatBanterFrequencyShort(freq: BanterFrequency, locale: SupportedLocale): string {
  switch (freq) {
    case 'high':
      return t(locale, 'tray.banter.short.high');
    case 'quiet':
      return t(locale, 'tray.banter.short.quiet');
    default:
      return t(locale, 'tray.banter.short.normal');
  }
}

function formatSttStatusShort(state: DesktopStateSnapshot, locale: SupportedLocale): string {
  if (!state.sttEnabled) return t(locale, 'tray.stt.short.off');
  return state.sttMode === 'ptt'
    ? t(locale, 'tray.stt.short.ptt')
    : t(locale, 'tray.stt.short.auto');
}

function formatBackendStatusLabel(status: BackendStatus, locale: SupportedLocale): string {
  switch (status) {
    case 'managed':
      return t(locale, 'tray.backend.managed');
    case 'external':
      return t(locale, 'tray.backend.external');
    case 'starting':
      return t(locale, 'tray.backend.starting');
    case 'disabled':
      return t(locale, 'tray.backend.disabled');
    default:
      return t(locale, 'tray.backend.disconnected');
  }
}

function createTrayIcon(repoRoot: string): Electron.NativeImage {
  const modelIconPath = path.resolve(repoRoot, 'assets/model/Kurisu04/icon.jpg');
  if (fs.existsSync(modelIconPath)) {
    const img = nativeImage.createFromPath(modelIconPath);
    if (!img.isEmpty()) {
      return img.resize({ width: 16, height: 16 });
    }
  }
  // Fallback 16x16 crimson/amadeus dot icon encoded as raw BGRA
  const size = 16;
  const buf = Buffer.alloc(size * size * 4);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      const dx = x - 7.5;
      const dy = y - 7.5;
      const dist = Math.hypot(dx, dy);
      const offset = (y * size + x) * 4;
      if (dist <= 6.5) {
        // BGRA (Kurisu crimson-amber accent)
        buf[offset] = 74;
        buf[offset + 1] = 68;
        buf[offset + 2] = 198;
        buf[offset + 3] = 255;
      } else {
        buf[offset + 3] = 0;
      }
    }
  }
  return nativeImage.createFromBuffer(buf, { width: size, height: size });
}

export class KurisuTrayManager {
  private readonly tray: Tray;
  private readonly callbacks: TrayCallbacks;
  private inputShortcutLabel: string;
  private restoreShortcutLabel: string;
  private notebookShortcutLabel: string;

  constructor(
    repoRoot: string,
    initialState: DesktopStateSnapshot,
    callbacks: TrayCallbacks,
    inputShortcutLabel = 'Alt+Space',
    restoreShortcutLabel = 'Ctrl+Alt+K',
    notebookShortcutLabel = 'Ctrl+Alt+N'
  ) {
    this.callbacks = callbacks;
    this.inputShortcutLabel = inputShortcutLabel;
    this.restoreShortcutLabel = restoreShortcutLabel;
    this.notebookShortcutLabel = notebookShortcutLabel;
    this.tray = new Tray(createTrayIcon(repoRoot));
    this.tray.setToolTip('Kurisu 04 · Amadeus Desktop Companion');
    this.tray.on('double-click', () => {
      this.callbacks.onRestoreShow();
    });
    this.rebuildMenu(initialState);
  }

  setInputShortcutLabel(label: string): void {
    this.inputShortcutLabel = label;
  }

  setRestoreShortcutLabel(label: string): void {
    this.restoreShortcutLabel = label;
  }

  rebuildMenu(state: DesktopStateSnapshot): void {
    const loc: SupportedLocale = state.locale || 'zh-CN';
    this.tray.setToolTip(t(loc, 'tray.tooltip'));
    const shortcutSuffix = this.inputShortcutLabel ? ` (${this.inputShortcutLabel})` : '';
    const restoreSuffix = this.restoreShortcutLabel ? ` / ${this.restoreShortcutLabel}` : '';
    const notebookSuffix = this.notebookShortcutLabel ? ` (${this.notebookShortcutLabel})` : '';
    const langCurrent =
      state.localePreference === 'auto'
        ? `Auto · ${formatLocaleDisplayName(loc)}`
        : formatLocaleDisplayName(loc);
    const activePresetId = state.activePresetId || 'kurisu_amadeus_default';
    const { builtinForLocale, customPresets } = filterPresetsForTray(
      state.personaPresets,
      loc,
      activePresetId
    );
    const activePresetObj = (state.personaPresets || []).find((p) => p.id === activePresetId);
    const currentPersonaShort = formatShortPersonaLabel(activePresetObj?.name);
    const personaSubmenu: Electron.MenuItemConstructorOptions[] = [
      ...builtinForLocale.map((p) => ({
        label: p.worldline_code ? `[${p.worldline_code}] ${p.name}` : p.name,
        type: 'radio' as const,
        checked: p.id === activePresetId,
        click: () => this.callbacks.onSelectPersonaPreset(p.id)
      })),
      ...(customPresets.length > 0
        ? [
            { type: 'separator' as const },
            ...customPresets.map((p) => ({
              label: `${p.name} (${t(loc, 'tray.persona.customTag')})`,
              type: 'radio' as const,
              checked: p.id === activePresetId,
              click: () => this.callbacks.onSelectPersonaPreset(p.id)
            }))
          ]
        : []),
      ...(builtinForLocale.length > 0 || customPresets.length > 0
        ? [{ type: 'separator' as const }]
        : []),
      {
        label: t(loc, 'tray.settings.persona'),
        click: () => this.callbacks.onOpenSettings('persona')
      }
    ];

    const template: Electron.MenuItemConstructorOptions[] = [
      {
        label: t(loc, 'tray.header'),
        enabled: false
      },
      {
        label: formatBackendStatusLabel(state.backendStatus, loc),
        enabled: false
      },
      ...(state.backendStatus === 'disconnected'
        ? [
            {
              label: t(loc, 'tray.reconnectBackend'),
              click: () => this.callbacks.onReconnectBackend()
            }
          ]
        : []),
      { type: 'separator' },
      {
        label: state.inputVisible
          ? t(loc, 'tray.closeInput', { suffix: shortcutSuffix })
          : t(loc, 'tray.openInput', { suffix: shortcutSuffix }),
        click: () => this.callbacks.onToggleInputWindow()
      },
      {
        label: t(loc, 'tray.notebook', { suffix: notebookSuffix }),
        click: () => this.callbacks.onToggleNotebookWindow()
      },
      {
        label: t(loc, 'tray.persona.menu', { current: currentPersonaShort }),
        submenu: personaSubmenu
      },
      {
        label: t(loc, 'tray.settings.persona'),
        click: () => this.callbacks.onOpenSettings('persona')
      },
      {
        label: t(loc, 'tray.settings.api'),
        click: () => this.callbacks.onOpenSettings('api')
      },
      {
        label: t(loc, 'tray.settings.audio'),
        click: () => this.callbacks.onOpenSettings('audio')
      },
      {
        label: t(loc, 'tray.settings.memory'),
        click: () => this.callbacks.onOpenSettings('memory')
      },
      {
        label: t(loc, 'tray.settings.tools'),
        click: () => this.callbacks.onOpenSettings('tools')
      },
      {
        label: t(loc, 'tray.language.menu', { current: langCurrent }),
        submenu: [
          {
            label: t(loc, 'tray.language.auto'),
            type: 'radio',
            checked: state.localePreference === 'auto',
            click: () => this.callbacks.onSetLocalePreference('auto')
          },
          {
            label: t(loc, 'tray.language.zh'),
            type: 'radio',
            checked: state.localePreference === 'zh-CN',
            click: () => this.callbacks.onSetLocalePreference('zh-CN')
          },
          {
            label: t(loc, 'tray.language.en'),
            type: 'radio',
            checked: state.localePreference === 'en',
            click: () => this.callbacks.onSetLocalePreference('en')
          },
          {
            label: t(loc, 'tray.language.ja'),
            type: 'radio',
            checked: state.localePreference === 'ja',
            click: () => this.callbacks.onSetLocalePreference('ja')
          }
        ]
      },
      { type: 'separator' },
      {
        label: t(loc, 'tray.fps.menu', { fps: state.fps }),
        submenu: [
          {
            label: t(loc, 'tray.fps.60'),
            type: 'radio',
            checked: state.fps === 60,
            click: () => this.callbacks.onSetFps(60)
          },
          {
            label: t(loc, 'tray.fps.30'),
            type: 'radio',
            checked: state.fps === 30,
            click: () => this.callbacks.onSetFps(30)
          }
        ]
      },
      {
        label: t(loc, 'tray.lockClickThrough'),
        type: 'checkbox',
        checked: state.lockedClickThrough,
        click: () => this.callbacks.onToggleLock()
      },
      {
        label: t(loc, 'tray.proactiveScreen'),
        type: 'checkbox',
        checked: state.proactiveScreen,
        click: () => this.callbacks.onToggleProactiveScreen()
      },
      {
        label: t(loc, 'tray.banter.menu', {
          freq: formatBanterFrequencyShort(state.banterFrequency, loc)
        }),
        submenu: [
          {
            label: t(loc, 'tray.banter.high'),
            type: 'radio',
            checked: state.banterFrequency === 'high',
            click: () => this.callbacks.onSetBanterFrequency('high')
          },
          {
            label: t(loc, 'tray.banter.normal'),
            type: 'radio',
            checked: state.banterFrequency === 'normal',
            click: () => this.callbacks.onSetBanterFrequency('normal')
          },
          {
            label: t(loc, 'tray.banter.quiet'),
            type: 'radio',
            checked: state.banterFrequency === 'quiet',
            click: () => this.callbacks.onSetBanterFrequency('quiet')
          }
        ]
      },
      {
        label: t(loc, 'tray.voice.menu', { mode: formatTtsModeShort(state.ttsMode, loc) }),
        submenu: [
          {
            label: t(loc, 'tray.voice.bubble'),
            type: 'radio',
            checked: state.ttsMode === 'bubble_only',
            click: () => this.callbacks.onSetTtsMode('bubble_only')
          },
          {
            label: t(loc, 'tray.voice.fish'),
            type: 'radio',
            checked: state.ttsMode === 'fish_audio',
            click: () => this.callbacks.onSetTtsMode('fish_audio')
          },
          {
            label: t(loc, 'tray.voice.sovits'),
            type: 'radio',
            checked: state.ttsMode === 'gpt_sovits',
            click: () => this.callbacks.onSetTtsMode('gpt_sovits')
          },
          { type: 'separator' },
          {
            label: t(loc, 'tray.settings.audio'),
            click: () => this.callbacks.onOpenSettings('audio')
          }
        ]
      },
      {
        label: t(loc, 'tray.stt.menu', { status: formatSttStatusShort(state, loc) }),
        submenu: [
          {
            label: t(loc, 'tray.stt.off'),
            type: 'radio',
            checked: !state.sttEnabled,
            click: () => this.callbacks.onSetSttQuickMode('off')
          },
          {
            label: t(loc, 'tray.stt.auto'),
            type: 'radio',
            checked: state.sttEnabled && state.sttMode === 'auto',
            click: () => this.callbacks.onSetSttQuickMode('auto')
          },
          {
            label: `${t(loc, 'tray.stt.ptt')} (${state.sttPttHotkey || 'Alt+V'})`,
            type: 'radio',
            checked: state.sttEnabled && state.sttMode === 'ptt',
            click: () => this.callbacks.onSetSttQuickMode('ptt')
          },
          { type: 'separator' },
          {
            label: t(loc, 'tray.settings.audio'),
            click: () => this.callbacks.onOpenSettings('audio')
          }
        ]
      },
      { type: 'separator' },
      {
        label: t(loc, 'tray.mockPanel'),
        type: 'checkbox',
        checked: state.mockPanelVisible,
        click: () => this.callbacks.onToggleMockPanel()
      },
      {
        label: t(loc, 'tray.resetView'),
        click: () => this.callbacks.onResetView()
      },
      {
        label: t(loc, 'tray.moveToCorner'),
        click: () => this.callbacks.onMoveToCorner()
      },
      ...(state.companionMode
        ? [
            {
              label: t(loc, 'tray.exitCompanion'),
              click: () => this.callbacks.onExitCompanionMode()
            }
          ]
        : []),
      ...(state.hibernated
        ? [
            {
              label: t(loc, 'tray.wakeRestore', { suffix: restoreSuffix }),
              click: () => this.callbacks.onRestoreShow()
            }
          ]
        : [
            {
              label: t(loc, 'tray.sleepHibernate', { suffix: restoreSuffix }),
              click: () => this.callbacks.onSleepHibernate()
            }
          ]),
      { type: 'separator' },
      {
        label: t(loc, 'tray.quit'),
        click: () => this.callbacks.onQuit()
      }
    ];

    this.tray.setContextMenu(Menu.buildFromTemplate(template));
  }

  dispose(): void {
    this.tray.destroy();
  }
}
