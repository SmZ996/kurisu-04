import { Menu, Tray, nativeImage } from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import type {
  BackendStatus,
  BanterFrequency,
  DesktopStateSnapshot,
  SettingsTabName,
  SttQuickMode
} from '../shared/ipc';
import type { FpsOption, TtsMode } from '../shared/protocol';

export interface TrayCallbacks {
  onToggleInputWindow: () => void;
  onOpenSettings: (tab: SettingsTabName) => void;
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

function formatTtsModeShort(mode: TtsMode): string {
  switch (mode) {
    case 'fish_audio':
      return 'Fish Audio';
    case 'gpt_sovits':
      return 'GPT-SoVITS';
    default:
      return '纯气泡';
  }
}

function formatBanterFrequencyShort(freq: BanterFrequency): string {
  switch (freq) {
    case 'high':
      return '高频活泼';
    case 'quiet':
      return '安静克制';
    default:
      return '标准自然';
  }
}

function formatSttStatusShort(state: DesktopStateSnapshot): string {
  if (!state.sttEnabled) return '关闭';
  return state.sttMode === 'ptt' ? '按键说话' : '自动识别';
}

function formatBackendStatusLabel(status: BackendStatus): string {
  switch (status) {
    case 'managed':
      return '后端核心：运行中 (托管)';
    case 'external':
      return '后端核心：运行中 (外部)';
    case 'starting':
      return '后端核心：启动中...';
    case 'disabled':
      return '后端核心：已禁用 (纯前端冒烟)';
    default:
      return '后端核心：未连接';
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

  constructor(
    repoRoot: string,
    initialState: DesktopStateSnapshot,
    callbacks: TrayCallbacks,
    inputShortcutLabel = 'Alt+Space',
    restoreShortcutLabel = 'Ctrl+Alt+K'
  ) {
    this.callbacks = callbacks;
    this.inputShortcutLabel = inputShortcutLabel;
    this.restoreShortcutLabel = restoreShortcutLabel;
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
    const shortcutSuffix = this.inputShortcutLabel ? ` (${this.inputShortcutLabel})` : '';
    const restoreSuffix = this.restoreShortcutLabel ? ` / ${this.restoreShortcutLabel}` : '';
    const template: Electron.MenuItemConstructorOptions[] = [
      {
        label: 'Kurisu 04 · Amadeus 桌面助手',
        enabled: false
      },
      {
        label: formatBackendStatusLabel(state.backendStatus),
        enabled: false
      },
      ...(state.backendStatus === 'disconnected'
        ? [
            {
              label: '重新连接 / 拉起后端核心',
              click: () => this.callbacks.onReconnectBackend()
            }
          ]
        : []),
      { type: 'separator' },
      {
        label: state.inputVisible
          ? `收起聊天框${shortcutSuffix}`
          : `打开聊天框${shortcutSuffix}`,
        click: () => this.callbacks.onToggleInputWindow()
      },
      {
        label: '人设与提示词调校…',
        click: () => this.callbacks.onOpenSettings('persona')
      },
      {
        label: 'API 与模型分工设置…',
        click: () => this.callbacks.onOpenSettings('api')
      },
      {
        label: '语音与听觉设置（TTS / STT）…',
        click: () => this.callbacks.onOpenSettings('audio')
      },
      {
        label: '记忆库查看与调整…',
        click: () => this.callbacks.onOpenSettings('memory')
      },
      {
        label: '实用工具与安全设置…',
        click: () => this.callbacks.onOpenSettings('tools')
      },
      { type: 'separator' },
      {
        label: `帧率模式 (当前 ${state.fps} FPS)`,
        submenu: [
          {
            label: '60 FPS (丝滑)',
            type: 'radio',
            checked: state.fps === 60,
            click: () => this.callbacks.onSetFps(60)
          },
          {
            label: '30 FPS (省电/游戏低占)',
            type: 'radio',
            checked: state.fps === 30,
            click: () => this.callbacks.onSetFps(30)
          }
        ]
      },
      {
        label: '位置锁定（全穿透防误触）',
        type: 'checkbox',
        checked: state.lockedClickThrough,
        click: () => this.callbacks.onToggleLock()
      },
      {
        label: '主动看屏陪伴（内存差分零落盘）',
        type: 'checkbox',
        checked: state.proactiveScreen,
        click: () => this.callbacks.onToggleProactiveScreen()
      },
      {
        label: `看屏吐槽频率 (当前 ${formatBanterFrequencyShort(state.banterFrequency)})`,
        submenu: [
          {
            label: '高频活泼（约 25~35 秒 · 随时搭话）',
            type: 'radio',
            checked: state.banterFrequency === 'high',
            click: () => this.callbacks.onSetBanterFrequency('high')
          },
          {
            label: '标准自然（约 40~65 秒 · 推荐）',
            type: 'radio',
            checked: state.banterFrequency === 'normal',
            click: () => this.callbacks.onSetBanterFrequency('normal')
          },
          {
            label: '安静克制（约 90~180 秒 · 少话陪伴）',
            type: 'radio',
            checked: state.banterFrequency === 'quiet',
            click: () => this.callbacks.onSetBanterFrequency('quiet')
          }
        ]
      },
      {
        label: `语音模式 (当前 ${formatTtsModeShort(state.ttsMode)})`,
        submenu: [
          {
            label: '纯气泡字幕（0 显存）',
            type: 'radio',
            checked: state.ttsMode === 'bubble_only',
            click: () => this.callbacks.onSetTtsMode('bubble_only')
          },
          {
            label: 'Fish Audio（在线流式）',
            type: 'radio',
            checked: state.ttsMode === 'fish_audio',
            click: () => this.callbacks.onSetTtsMode('fish_audio')
          },
          {
            label: 'GPT-SoVITS（本地独显）',
            type: 'radio',
            checked: state.ttsMode === 'gpt_sovits',
            click: () => this.callbacks.onSetTtsMode('gpt_sovits')
          },
          { type: 'separator' },
          {
            label: '配置语音参数与开关…',
            click: () => this.callbacks.onOpenSettings('audio')
          }
        ]
      },
      {
        label: `语音听写 (STT · 当前 ${formatSttStatusShort(state)})`,
        submenu: [
          {
            label: '关闭（零麦克风占用）',
            type: 'radio',
            checked: !state.sttEnabled,
            click: () => this.callbacks.onSetSttQuickMode('off')
          },
          {
            label: '自动识别（外放抗干扰）',
            type: 'radio',
            checked: state.sttEnabled && state.sttMode === 'auto',
            click: () => this.callbacks.onSetSttQuickMode('auto')
          },
          {
            label: `按键说话（${state.sttPttHotkey || 'Alt+V'}）`,
            type: 'radio',
            checked: state.sttEnabled && state.sttMode === 'ptt',
            click: () => this.callbacks.onSetSttQuickMode('ptt')
          },
          { type: 'separator' },
          {
            label: '配置语音识别引擎与麦克风…',
            click: () => this.callbacks.onOpenSettings('audio')
          }
        ]
      },
      { type: 'separator' },
      {
        label: state.mockPanelVisible ? '隐藏本地 Mock 调试面板' : '显示本地 Mock 调试面板',
        click: () => this.callbacks.onToggleMockPanel()
      },
      {
        label: '重置视角与窗口大小',
        click: () => this.callbacks.onResetView()
      },
      {
        label: '停靠右下角安全位',
        click: () => this.callbacks.onMoveToCorner()
      },
      ...(state.companionMode
        ? [
            {
              label: '退出游戏陪玩模式（恢复常规交互）',
              click: () => this.callbacks.onExitCompanionMode()
            }
          ]
        : []),
      ...(state.hibernated
        ? [
            {
              label: `唤醒红莉栖（恢复显示${restoreSuffix}）`,
              click: () => this.callbacks.onRestoreShow()
            }
          ]
        : [
            {
              label: `安静暂退隐藏（0 显存休眠${restoreSuffix}）`,
              click: () => this.callbacks.onSleepHibernate()
            }
          ]),
      { type: 'separator' },
      {
        label: '退出 Kurisu 04',
        click: () => this.callbacks.onQuit()
      }
    ];

    this.tray.setContextMenu(Menu.buildFromTemplate(template));
  }

  dispose(): void {
    this.tray.destroy();
  }
}
