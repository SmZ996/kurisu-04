/**
 * Tab 3 bottom section (STT: Bailian / Soniox / Local Offline) controller & pure payload helpers.
 */

import type {
  KurisuDesktopBridge,
  SttMode,
  SttSettingsData,
  SttSettingsView
} from '../../shared/ipc';

export type SttEngineChoice = 'bailian' | 'soniox' | 'local_offline';

export function normalizeSttEngineChoice(raw: string | undefined): SttEngineChoice {
  if (raw === 'soniox' || raw === 'local_offline') return raw;
  return 'bailian';
}

export function formatSttTestFeedback(res: {
  ok: boolean;
  provider: string;
  detected_region: string;
  latency_ms: number;
  detail: string;
  error?: string;
}): string {
  const regionPart = res.detected_region ? ` · 地域：${res.detected_region}` : '';
  const latencyPart = res.latency_ms > 0 ? ` · ${Math.round(res.latency_ms)}ms` : '';
  if (res.ok) {
    return `语音识别连通正常（${res.provider}${regionPart}${latencyPart}）${res.detail ? ` · ${res.detail}` : ''}`;
  }
  return `语音识别测试未通过：${res.detail || res.error || '请检查密钥或服务地址'}`;
}

export interface SttPanelControllerOptions {
  desktop: KurisuDesktopBridge | undefined;
  setFeedback: (msg: string, tone?: 'neutral' | 'ok' | 'err') => void;
}

export class SttPanelController {
  private readonly desktop: KurisuDesktopBridge | undefined;
  private readonly setFeedback: SttPanelControllerOptions['setFeedback'];

  private readonly enabledCheckbox = document.getElementById('stt-enabled') as HTMLInputElement;
  private readonly modeSelect = document.getElementById('stt-mode-select') as HTMLSelectElement;
  private readonly providerSelect = document.getElementById(
    'stt-provider-select'
  ) as HTMLSelectElement;
  private readonly micSelect = document.getElementById('stt-mic-select') as HTMLSelectElement;
  private readonly btnRefreshMics = document.getElementById(
    'btn-refresh-mics'
  ) as HTMLButtonElement;
  private readonly pttHotkeyInput = document.getElementById('stt-ptt-hotkey') as HTMLInputElement;
  private readonly pauseCompanionCheckbox = document.getElementById(
    'stt-pause-companion'
  ) as HTMLInputElement;
  private readonly btnTestStt = document.getElementById('btn-test-stt') as HTMLButtonElement;

  // Bailian
  private readonly panelBailian = document.getElementById('stt-panel-bailian') as HTMLDivElement;
  private readonly bailianKeyInput = document.getElementById('stt-bailian-key') as HTMLInputElement;
  private readonly bailianKeyHint = document.getElementById(
    'stt-bailian-key-hint'
  ) as HTMLSpanElement;
  private readonly btnToggleBailianKey = document.getElementById(
    'btn-toggle-bailian-key'
  ) as HTMLButtonElement;
  private readonly btnClearBailianKey = document.getElementById(
    'btn-clear-bailian-key'
  ) as HTMLButtonElement;
  private readonly bailianRegionSelect = document.getElementById(
    'stt-bailian-region'
  ) as HTMLSelectElement;
  private readonly bailianModelInput = document.getElementById(
    'stt-bailian-model'
  ) as HTMLInputElement;
  private readonly bailianHotwordsCheckbox = document.getElementById(
    'stt-bailian-hotwords'
  ) as HTMLInputElement;
  private readonly bailianRegionHint = document.getElementById(
    'stt-bailian-region-hint'
  ) as HTMLSpanElement;

  // Soniox
  private readonly panelSoniox = document.getElementById('stt-panel-soniox') as HTMLDivElement;
  private readonly sonioxKeyInput = document.getElementById('stt-soniox-key') as HTMLInputElement;
  private readonly sonioxKeyHint = document.getElementById(
    'stt-soniox-key-hint'
  ) as HTMLSpanElement;
  private readonly btnToggleSonioxKey = document.getElementById(
    'btn-toggle-soniox-key'
  ) as HTMLButtonElement;
  private readonly btnClearSonioxKey = document.getElementById(
    'btn-clear-soniox-key'
  ) as HTMLButtonElement;
  private readonly sonioxModelInput = document.getElementById(
    'stt-soniox-model'
  ) as HTMLInputElement;
  private readonly sonioxProxyInput = document.getElementById(
    'stt-soniox-proxy'
  ) as HTMLInputElement;

  // Local offline
  private readonly panelLocal = document.getElementById('stt-panel-local') as HTMLDivElement;
  private readonly localBaseUrlInput = document.getElementById(
    'stt-local-base-url'
  ) as HTMLInputElement;
  private readonly localEndpointInput = document.getElementById(
    'stt-local-endpoint'
  ) as HTMLInputElement;
  private readonly localModelInput = document.getElementById('stt-local-model') as HTMLInputElement;
  private readonly localLangSelect = document.getElementById('stt-local-lang') as HTMLSelectElement;

  private pendingClearBailianKey = false;
  private pendingClearSonioxKey = false;
  private bailianKeyConfigured = false;
  private sonioxKeyConfigured = false;
  private detectedBailianRegion = '';
  private desiredMicDeviceId = '';

  constructor(options: SttPanelControllerOptions) {
    this.desktop = options.desktop;
    this.setFeedback = options.setFeedback;
    this.bindEvents();
    this.syncProviderPanels();
  }

  private bindEvents(): void {
    this.providerSelect.addEventListener('change', () => this.syncProviderPanels());

    this.btnToggleBailianKey.addEventListener('click', () => {
      const isPwd = this.bailianKeyInput.type === 'password';
      this.bailianKeyInput.type = isPwd ? 'text' : 'password';
      this.btnToggleBailianKey.textContent = isPwd ? '隐藏' : '显示';
    });
    this.btnClearBailianKey.addEventListener('click', () => {
      this.pendingClearBailianKey = true;
      this.bailianKeyInput.value = '';
      this.bailianKeyHint.textContent = '（点保存后将清空已存密钥）';
    });
    this.bailianKeyInput.addEventListener('input', () => {
      if (this.bailianKeyInput.value.trim()) this.pendingClearBailianKey = false;
    });

    this.btnToggleSonioxKey.addEventListener('click', () => {
      const isPwd = this.sonioxKeyInput.type === 'password';
      this.sonioxKeyInput.type = isPwd ? 'text' : 'password';
      this.btnToggleSonioxKey.textContent = isPwd ? '隐藏' : '显示';
    });
    this.btnClearSonioxKey.addEventListener('click', () => {
      this.pendingClearSonioxKey = true;
      this.sonioxKeyInput.value = '';
      this.sonioxKeyHint.textContent = '（点保存后将清空已存密钥）';
    });
    this.sonioxKeyInput.addEventListener('input', () => {
      if (this.sonioxKeyInput.value.trim()) this.pendingClearSonioxKey = false;
    });

    this.btnRefreshMics.addEventListener('click', () => {
      void this.refreshMicDevices(true);
    });

    this.btnTestStt.addEventListener('click', async () => {
      if (!this.desktop) return;
      this.btnTestStt.disabled = true;
      this.btnTestStt.textContent = '正在探活测试…';
      try {
        const res = await this.desktop.testSttSettings(this.collectPayload());
        if (res.detected_region && this.providerSelect.value === 'bailian') {
          this.detectedBailianRegion = res.detected_region;
          this.bailianRegionHint.textContent = `已探活地域：${res.detected_region}`;
        }
        this.setFeedback(formatSttTestFeedback(res), res.ok ? 'ok' : 'err');
      } finally {
        this.btnTestStt.disabled = false;
        this.btnTestStt.textContent = '测试语音识别连通性';
      }
    });
  }

  syncProviderPanels(): void {
    const engine = normalizeSttEngineChoice(this.providerSelect.value);
    this.panelBailian.classList.toggle('hidden', engine !== 'bailian');
    this.panelSoniox.classList.toggle('hidden', engine !== 'soniox');
    this.panelLocal.classList.toggle('hidden', engine !== 'local_offline');
  }

  async refreshMicDevices(showFeedback = false): Promise<void> {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) {
      return;
    }
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const audioInputs = devices.filter((d) => d.kind === 'audioinput');
      const selected = this.micSelect.value || this.desiredMicDeviceId;

      this.micSelect.innerHTML = '';
      const defOpt = document.createElement('option');
      defOpt.value = '';
      defOpt.textContent = '系统默认麦克风';
      this.micSelect.appendChild(defOpt);

      let idx = 1;
      for (const dev of audioInputs) {
        if (!dev.deviceId || dev.deviceId === 'default' || dev.deviceId === 'communications') {
          continue;
        }
        const opt = document.createElement('option');
        opt.value = dev.deviceId;
        opt.textContent = dev.label || `麦克风设备 ${idx}`;
        this.micSelect.appendChild(opt);
        idx += 1;
      }

      if (selected && Array.from(this.micSelect.options).some((o) => o.value === selected)) {
        this.micSelect.value = selected;
      } else {
        this.micSelect.value = '';
      }

      if (showFeedback) {
        this.setFeedback(`已刷新麦克风列表，共检测到 ${idx - 1} 个可选输入设备。`, 'ok');
      }
    } catch {
      if (showFeedback) {
        this.setFeedback('暂时无法枚举麦克风设备，将沿用系统默认麦克风。', 'err');
      }
    }
  }

  renderView(view: SttSettingsView): void {
    if (!view) return;
    this.pendingClearBailianKey = false;
    this.pendingClearSonioxKey = false;
    this.bailianKeyInput.value = '';
    this.sonioxKeyInput.value = '';

    this.enabledCheckbox.checked = Boolean(view.enabled);
    this.modeSelect.value = view.mode === 'ptt' ? 'ptt' : 'auto';
    this.providerSelect.value = normalizeSttEngineChoice(view.provider);
    this.pttHotkeyInput.value = view.ptt_hotkey || 'Alt+V';
    this.pauseCompanionCheckbox.checked = view.pause_in_companion_game !== false;
    this.desiredMicDeviceId = view.mic_device_id || '';

    const bailian = view.bailian;
    if (bailian) {
      this.bailianKeyConfigured = Boolean(bailian.api_key_configured);
      this.bailianKeyHint.textContent = this.bailianKeyConfigured ? '已保存密钥' : '';
      const rawReg = (bailian.region || 'auto').toLowerCase();
      this.bailianRegionSelect.value =
        rawReg === 'cn-beijing' || rawReg === 'beijing'
          ? 'beijing'
          : rawReg === 'ap-southeast-1' || rawReg === 'singapore'
            ? 'singapore'
            : 'auto';
      this.bailianModelInput.value = bailian.model || 'qwen-audio-3.1-asr-flash-streaming';
      this.bailianHotwordsCheckbox.checked = bailian.hotwords_enabled !== false;
      this.detectedBailianRegion = bailian.detected_region || '';
      this.bailianRegionHint.textContent = this.detectedBailianRegion
        ? `上次探活地域：${this.detectedBailianRegion}`
        : '';
    }

    const soniox = view.soniox;
    if (soniox) {
      this.sonioxKeyConfigured = Boolean(soniox.api_key_configured);
      this.sonioxKeyHint.textContent = this.sonioxKeyConfigured ? '已保存密钥' : '';
      this.sonioxModelInput.value = soniox.model || 'stt-rt-v6';
      this.sonioxProxyInput.value = soniox.proxy_url || '';
    }

    const local = view.local_offline;
    if (local) {
      this.localBaseUrlInput.value = local.base_url || 'http://127.0.0.1:9890';
      this.localEndpointInput.value = local.endpoint || '/v1/audio/transcriptions';
      this.localModelInput.value = local.model || 'sensevoice-small';
      this.localLangSelect.value = local.language || 'auto';
    }

    this.syncProviderPanels();
    void this.refreshMicDevices(false);
  }

  collectPayload(): SttSettingsData {
    const provider = normalizeSttEngineChoice(this.providerSelect.value);
    const mode: SttMode = this.modeSelect.value === 'ptt' ? 'ptt' : 'auto';
    return {
      enabled: this.enabledCheckbox.checked,
      mode,
      ptt_hotkey: this.pttHotkeyInput.value.trim() || 'Alt+V',
      mic_device_id: this.micSelect.value || '',
      pause_in_companion_game: this.pauseCompanionCheckbox.checked,
      provider,
      bailian: {
        api_key_configured: this.bailianKeyConfigured,
        api_key: this.bailianKeyInput.value.trim(),
        clear_api_key: this.pendingClearBailianKey,
        region: this.bailianRegionSelect.value || 'auto',
        detected_region: this.detectedBailianRegion,
        model: this.bailianModelInput.value.trim() || 'qwen-audio-3.1-asr-flash-streaming',
        hotwords_enabled: this.bailianHotwordsCheckbox.checked
      },
      soniox: {
        api_key_configured: this.sonioxKeyConfigured,
        api_key: this.sonioxKeyInput.value.trim(),
        clear_api_key: this.pendingClearSonioxKey,
        model: this.sonioxModelInput.value.trim() || 'stt-rt-v6',
        proxy_url: this.sonioxProxyInput.value.trim()
      },
      local_offline: {
        base_url: this.localBaseUrlInput.value.trim() || 'http://127.0.0.1:9890',
        endpoint: this.localEndpointInput.value.trim() || '/v1/audio/transcriptions',
        model: this.localModelInput.value.trim() || 'sensevoice-small',
        language: this.localLangSelect.value || 'auto'
      }
    };
  }
}
