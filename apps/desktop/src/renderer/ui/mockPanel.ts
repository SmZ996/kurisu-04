/**
 * Built-in local Mock Director debug drawer so WP-1.1 can independently demonstrate and test
 * all 10 expressions, all 26 motions, streaming bubble subtitles, F8/F9 confirm prompt,
 * and 30/60 FPS hot-switching even when the Python backend is offline.
 */

import {
  EXPRESSION_LIST,
  MOTION_LIST,
  type ExpressionName,
  type FpsOption,
  type MotionName,
  type ServerToClientMessage
} from '../../shared/protocol';
import type { WsConnectionStatus } from '../net/wsClient';
import { generateMockSpeechWav } from '../audio/voicePlayer';

export interface MockPanelOptions {
  container: HTMLElement;
  onInjectServerMessage: (msg: ServerToClientMessage) => void;
  onSetFps: (fps: FpsOption) => void;
  onToggleLock: () => void;
  onToggleProactiveScreen: () => void;
  onResetView: () => void;
  onClose: () => void;
}

export class MockDebugPanel {
  private readonly root: HTMLDivElement;
  private readonly wsBadgeEl: HTMLSpanElement;
  private readonly fpsBadgeEl: HTMLSpanElement;
  private readonly proactiveBtn: HTMLButtonElement;
  private readonly logEl: HTMLDivElement;
  private expIndex = 0;
  private motionIndex = 0;
  private visible = false;
  private streamTimers: number[] = [];
  private closeActiveMenu: (() => void) | null = null;

  constructor(private readonly options: MockPanelOptions) {
    this.root = document.createElement('div');
    this.root.className = 'kurisu-mock-panel hidden interactive-zone';

    const header = document.createElement('div');
    header.className = 'mock-header';
    const title = document.createElement('span');
    title.textContent = 'Amadeus Mock 控制台';

    const badges = document.createElement('div');
    badges.className = 'mock-badges';
    this.wsBadgeEl = document.createElement('span');
    this.wsBadgeEl.className = 'mock-badge disconnected';
    this.wsBadgeEl.textContent = 'WS: offline';
    this.fpsBadgeEl = document.createElement('span');
    this.fpsBadgeEl.className = 'mock-badge';
    this.fpsBadgeEl.textContent = '60 FPS';

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'mock-close-btn';
    closeBtn.textContent = '×';
    closeBtn.title = '收起面板（可从托盘重新打开）';
    closeBtn.addEventListener('click', () => {
      this.setVisible(false);
      this.options.onClose();
    });

    badges.appendChild(this.wsBadgeEl);
    badges.appendChild(this.fpsBadgeEl);
    badges.appendChild(closeBtn);
    header.appendChild(title);
    header.appendChild(badges);

    // FPS row
    const fpsRow = document.createElement('div');
    fpsRow.className = 'mock-row';
    const fps30Btn = this.makeButton('切 30 FPS', () => this.options.onSetFps(30));
    const fps60Btn = this.makeButton('切 60 FPS', () => this.options.onSetFps(60));
    const lockBtn = this.makeButton('锁穿透', () => this.options.onToggleLock());
    const resetViewBtn = this.makeButton('重置视角', () => this.options.onResetView());
    fpsRow.append(fps30Btn, fps60Btn, lockBtn, resetViewBtn);

    // Focusless pure-DOM Expression picker (works inside BrowserWindow focusable: false on Win32)
    const expRow = this.makeFocuslessPickerRow(
      '表情',
      EXPRESSION_LIST,
      () => this.expIndex,
      (idx) => {
        this.expIndex = idx;
      },
      '切表情',
      (expression) => {
        this.options.onInjectServerMessage({
          type: 'assistant.perform',
          payload: {
            utterance_id: `mock-exp-${Date.now()}`,
            text_chunk: `已切换表情：${expression}`,
            expression,
            mode: 'bubble_only',
            is_final: true
          }
        });
      }
    );

    // Focusless pure-DOM Motion picker
    const motionRow = this.makeFocuslessPickerRow(
      '动作',
      MOTION_LIST,
      () => this.motionIndex,
      (idx) => {
        this.motionIndex = idx;
      },
      '播动作',
      (motion) => {
        this.options.onInjectServerMessage({
          type: 'assistant.perform',
          payload: {
            utterance_id: `mock-mot-${Date.now()}`,
            text_chunk: `正在播放动作：${motion}`,
            motion,
            mode: 'bubble_only',
            is_final: true
          }
        });
      }
    );

    // Scenario presets
    const presetRow = document.createElement('div');
    presetRow.className = 'mock-row';
    const streamBtn = this.makeButton('流式气泡演示', () => this.triggerStreamingDemo());
    const voiceBtn = this.makeButton('语音口型测试', () => this.triggerMockVoiceDemo());
    const confirmBtn = this.makeButton('全屏询问 [F8/F9]', () => this.triggerConfirmDemo());
    const thinkBtn = this.makeButton('思考态', () => {
      this.options.onInjectServerMessage({
        type: 'assistant.state',
        payload: { status: 'thinking' }
      });
    });
    presetRow.append(streamBtn, voiceBtn, confirmBtn, thinkBtn);

    // Phase 4 perception & companion/hibernate drill row
    const perceptionRow = document.createElement('div');
    perceptionRow.className = 'mock-row';
    this.proactiveBtn = this.makeButton('主动看屏：关', () =>
      this.options.onToggleProactiveScreen()
    );
    const companionBtn = this.makeButton('陪玩演练', () => {
      this.options.onInjectServerMessage({
        type: 'assistant.state',
        payload: { status: 'companion_game' }
      });
    });
    const hibernateBtn = this.makeButton('休眠演练', () => {
      this.options.onInjectServerMessage({
        type: 'assistant.state',
        payload: { status: 'hibernated' }
      });
    });
    perceptionRow.append(this.proactiveBtn, companionBtn, hibernateBtn);

    this.logEl = document.createElement('div');
    this.logEl.className = 'mock-log';
    this.logEl.textContent = '就绪 · 右键托盘可随时显隐本面板';

    this.root.append(header, fpsRow, expRow, motionRow, presetRow, perceptionRow, this.logEl);
    options.container.appendChild(this.root);
  }

  private makeFocuslessPickerRow<T extends string>(
    prefix: string,
    items: readonly T[],
    getIndex: () => number,
    setIndex: (idx: number) => void,
    actionLabel: string,
    onApply: (item: T) => void
  ): HTMLDivElement {
    const row = document.createElement('div');
    row.className = 'mock-row mock-picker-row';

    const prevBtn = this.makeButton('◀', () => {
      const next = (getIndex() - 1 + items.length) % items.length;
      setIndex(next);
      syncLabel();
      onApply(items[next]);
    });
    prevBtn.classList.add('mock-step-btn');

    const pickerWrap = document.createElement('div');
    pickerWrap.className = 'mock-picker-wrap';

    const triggerBtn = document.createElement('button');
    triggerBtn.type = 'button';
    triggerBtn.className = 'mock-select mock-picker-trigger';

    const menuEl = document.createElement('div');
    menuEl.className = 'mock-picker-menu hidden';

    const closeMenu = () => {
      menuEl.classList.add('hidden');
      if (this.closeActiveMenu === closeMenu) {
        this.closeActiveMenu = null;
      }
    };

    const syncLabel = () => {
      const idx = getIndex();
      triggerBtn.textContent = `${prefix}: ${items[idx]} (${idx + 1}/${items.length})`;
    };

    items.forEach((item, idx) => {
      const itemBtn = document.createElement('button');
      itemBtn.type = 'button';
      itemBtn.className = 'mock-picker-item';
      itemBtn.textContent = item;
      itemBtn.addEventListener('click', () => {
        setIndex(idx);
        syncLabel();
        closeMenu();
        onApply(item);
      });
      menuEl.appendChild(itemBtn);
    });

    triggerBtn.addEventListener('click', () => {
      const willOpen = menuEl.classList.contains('hidden');
      this.closeActiveMenu?.();
      if (willOpen) {
        menuEl.classList.remove('hidden');
        this.closeActiveMenu = closeMenu;
      }
    });

    const nextBtn = this.makeButton('▶', () => {
      const next = (getIndex() + 1) % items.length;
      setIndex(next);
      syncLabel();
      onApply(items[next]);
    });
    nextBtn.classList.add('mock-step-btn');

    const applyBtn = this.makeButton(actionLabel, () => {
      closeMenu();
      onApply(items[getIndex()]);
    });

    syncLabel();
    pickerWrap.append(triggerBtn, menuEl);
    row.append(prevBtn, pickerWrap, nextBtn, applyBtn);
    return row;
  }

  private makeButton(label: string, onClick: () => void): HTMLButtonElement {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'mock-btn';
    btn.textContent = label;
    btn.addEventListener('click', onClick);
    return btn;
  }

  private triggerStreamingDemo(): void {
    for (const id of this.streamTimers) clearTimeout(id);
    this.streamTimers = [];

    const uid = `mock-stream-${Date.now()}`;
    const chunks: Array<{ delay: number; text: string; exp?: ExpressionName; mot?: MotionName; final?: boolean }> = [
      { delay: 0, text: '哈？你居然在用 ', exp: 'annoyed', mot: 'tilt' },
      { delay: 420, text: '60fps 盯着我的物理发丝看吗……', exp: 'flustered', mot: 'Flustered' },
      { delay: 980, text: '算了，既然步长归一化做得还算严谨，', exp: 'calm', mot: 'nod' },
      { delay: 1550, text: '就勉强给你打个及格分吧，助手。', exp: 'proud', mot: 'wink', final: true }
    ];

    for (const c of chunks) {
      const t = window.setTimeout(() => {
        const payload: Extract<ServerToClientMessage, { type: 'assistant.perform' }>['payload'] = {
          utterance_id: uid,
          text_chunk: c.text,
          mode: 'bubble_only'
        };
        if (c.exp) payload.expression = c.exp;
        if (c.mot) payload.motion = c.mot;
        if (c.final !== undefined) payload.is_final = c.final;
        this.options.onInjectServerMessage({ type: 'assistant.perform', payload });
      }, c.delay);
      this.streamTimers.push(t);
    }
  }

  private triggerMockVoiceDemo(): void {
    const uid = `mock-voice-${Date.now()}`;
    const seg1 = generateMockSpeechWav(1.35, 310);
    const seg2 = generateMockSpeechWav(1.25, 345);

    this.options.onInjectServerMessage({
      type: 'assistant.perform',
      payload: {
        utterance_id: uid,
        text_chunk: '音频通道与 ParamMouthOpenY 口型同步已就绪，',
        expression: 'pleased',
        motion: 'nod',
        mode: 'voice',
        audio_b64: seg1.audioB64,
        audio_mime: seg1.audioMime,
        mouth_envelope: seg1.mouthEnvelope,
        is_final: false
      }
    });

    this.options.onInjectServerMessage({
      type: 'assistant.perform',
      payload: {
        utterance_id: uid,
        text_chunk: '现在测试连续分句无缝衔接与播完平滑闭嘴。',
        expression: 'soft',
        motion: 'tilt',
        mode: 'voice',
        audio_b64: seg2.audioB64,
        audio_mime: seg2.audioMime,
        mouth_envelope: seg2.mouthEnvelope,
        is_final: true
      }
    });
  }

  private triggerConfirmDemo(): void {
    this.options.onInjectServerMessage({
      type: 'assistant.confirm_prompt',
      payload: {
        prompt_id: `mock-confirm-${Date.now()}`,
        app_name: 'ELDEN RING',
        text: '检测到全屏游戏。要在旁边一起看你玩吗？嫌挡视线我就先退下。',
        yes_label: '[F8] 一起玩',
        no_label: '[F9] 先去休息',
        timeout_sec: 20,
        default_choice: 'no'
      }
    });
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    if (!visible) {
      this.closeActiveMenu?.();
    }
    this.root.classList.toggle('hidden', !visible);
  }

  isVisible(): boolean {
    return this.visible;
  }

  containsPoint(clientX: number, clientY: number): boolean {
    if (!this.visible) return false;
    const rect = this.root.getBoundingClientRect();
    return (
      clientX >= rect.left &&
      clientX <= rect.right &&
      clientY >= rect.top &&
      clientY <= rect.bottom
    );
  }

  updateWsStatus(status: WsConnectionStatus): void {
    this.wsBadgeEl.className = `mock-badge ${status}`;
    this.wsBadgeEl.textContent =
      status === 'connected' ? 'WS: live' : status === 'connecting' ? 'WS: ...' : 'WS: mock';
  }

  updateFps(targetFps: FpsOption, actualFps: number): void {
    this.fpsBadgeEl.textContent = `${actualFps || targetFps}/${targetFps} FPS`;
  }

  updateProactiveScreen(enabled: boolean): void {
    this.proactiveBtn.textContent = enabled ? '主动看屏：开' : '主动看屏：关';
  }

  log(line: string): void {
    this.logEl.textContent = line;
  }

  dispose(): void {
    for (const id of this.streamTimers) clearTimeout(id);
    this.streamTimers = [];
    this.root.remove();
  }
}
