import './settings.css';
import { MemoryTabController } from './memoryTab';
import { SttPanelController } from './sttPanel';
import { ToolsTabController } from './toolsTab';
import { McpPanelController } from './mcpPanel';
import { applySettingsLocale } from './settingsI18n';
import {
  formatLocaleDisplayName,
  normalizeLocalePreference,
  t,
  type LocalePreference,
  type SupportedLocale
} from '../../shared/i18n';
import type {
  AudioSettingsSavePayload,
  AudioSettingsView,
  KurisuDesktopBridge,
  LlmSettingsSavePayload,
  LlmSettingsView,
  LlmSlotName,
  PersonaPreset,
  PersonaSettingsView,
  ProviderKindOption,
  SettingsTabName,
  SlotSourceOption
} from '../../shared/ipc';

declare global {
  interface Window {
    kurisuDesktop?: KurisuDesktopBridge;
  }
}

const SLOTS: LlmSlotName[] = [
  'persona_replyer',
  'visual_mind',
  'fast_gate',
  'tool_planner',
  'memory_archivist'
];

const CUSTOM_SENTINEL = '__custom__';
const desktop = window.kurisuDesktop;

// Header & Tabs
const tabBtnPersona = document.getElementById('tab-btn-persona') as HTMLButtonElement;
const tabBtnApi = document.getElementById('tab-btn-api') as HTMLButtonElement;
const tabBtnAudio = document.getElementById('tab-btn-audio') as HTMLButtonElement;
const tabBtnMemory = document.getElementById('tab-btn-memory') as HTMLButtonElement;
const tabBtnTools = document.getElementById('tab-btn-tools') as HTMLButtonElement;
const panePersona = document.getElementById('pane-persona') as HTMLDivElement;
const paneApi = document.getElementById('pane-api') as HTMLDivElement;
const paneAudio = document.getElementById('pane-audio') as HTMLDivElement;
const paneMemory = document.getElementById('pane-memory') as HTMLDivElement;
const paneTools = document.getElementById('pane-tools') as HTMLDivElement;
const closeBtn = document.getElementById('close-btn') as HTMLButtonElement;
const cancelBtn = document.getElementById('cancel-btn') as HTMLButtonElement;
const saveBtn = document.getElementById('save-btn') as HTMLButtonElement;
const feedbackMsg = document.getElementById('feedback-msg') as HTMLSpanElement;
const localeSelect = document.getElementById('settings-locale-select') as HTMLSelectElement | null;

let currentLocale: SupportedLocale = 'zh-CN';
let currentLocalePref: LocalePreference = 'auto';

const urlTabParam = new URLSearchParams(window.location.search).get('tab');
let activeTab: SettingsTabName =
  urlTabParam === 'api' ||
  urlTabParam === 'audio' ||
  urlTabParam === 'memory' ||
  urlTabParam === 'tools'
    ? urlTabParam
    : 'persona';

// ==================== Persona Tab Elements ====================
const personaPresetSelect = document.getElementById('persona-preset-select') as HTMLSelectElement;
const btnShowSaveAs = document.getElementById('btn-show-saveas') as HTMLButtonElement;
const btnImportPersona = document.getElementById('btn-import-persona') as HTMLButtonElement;
const btnExportPersona = document.getElementById('btn-export-persona') as HTMLButtonElement;
const btnDeletePersona = document.getElementById('btn-delete-persona') as HTMLButtonElement;
const btnResetPersona = document.getElementById('btn-reset-persona') as HTMLButtonElement;
const fileImportPersona = document.getElementById('file-import-persona') as HTMLInputElement;

const saveAsBar = document.getElementById('saveas-inline-bar') as HTMLDivElement;
const saveAsNameInput = document.getElementById('saveas-name-input') as HTMLInputElement;
const btnConfirmSaveAs = document.getElementById('btn-confirm-saveas') as HTMLButtonElement;
const btnCancelSaveAs = document.getElementById('btn-cancel-saveas') as HTMLButtonElement;

const pCharacterName = document.getElementById('p-character-name') as HTMLInputElement;
const pUserAddress = document.getElementById('p-user-address') as HTMLInputElement;
const pIdentity = document.getElementById('p-identity') as HTMLTextAreaElement;
const pBehavior = document.getElementById('p-behavior') as HTMLTextAreaElement;
const pExpression = document.getElementById('p-expression') as HTMLTextAreaElement;
const pExamples = document.getElementById('p-examples') as HTMLTextAreaElement;
const pSceneDaily = document.getElementById('p-scene-daily') as HTMLTextAreaElement;
const pSceneVisual = document.getElementById('p-scene-visual') as HTMLTextAreaElement;
const pSceneGame = document.getElementById('p-scene-game') as HTMLTextAreaElement;
const pConfirmTmpl = document.getElementById('p-confirm-tmpl') as HTMLInputElement;
const pErrorReply = document.getElementById('p-error-reply') as HTMLInputElement;
const pMissingKey = document.getElementById('p-missing-key') as HTMLInputElement;
const pProtocolPreview = document.getElementById('p-protocol-preview') as HTMLPreElement;

let loadedPresets: PersonaPreset[] = [];
let currentPresetId = 'kurisu_amadeus_default';

// ==================== API Tab Elements ====================
const memoryBadge = document.getElementById('memory-badge') as HTMLDivElement;
const memoryBadgeText = document.getElementById('memory-badge-text') as HTMLSpanElement;

const primaryKind = document.getElementById('primary-kind') as HTMLSelectElement;
const primaryUrl = document.getElementById('primary-url') as HTMLInputElement;
const primaryKey = document.getElementById('primary-key') as HTMLInputElement;
const primaryKeyHint = document.getElementById('primary-key-hint') as HTMLSpanElement;
const toggleKeyVisBtn = document.getElementById('toggle-key-vis') as HTMLButtonElement;
const connectModelsBtn = document.getElementById('connect-models-btn') as HTMLButtonElement;
const modelsCountBadge = document.getElementById('models-count-badge') as HTMLSpanElement;

const primaryModelSelect = document.getElementById('primary-model-select') as HTMLSelectElement;
const primaryModelCustom = document.getElementById('primary-model-custom') as HTMLInputElement;
const testPrimaryBtn = document.getElementById('test-primary-btn') as HTMLButtonElement;
const clearSlotsBtn = document.getElementById('clear-slots-btn') as HTMLButtonElement;

const secondaryDetails = document.getElementById('secondary-details') as HTMLDetailsElement;
const secondaryEnabled = document.getElementById('secondary-enabled') as HTMLInputElement;
const secondaryKind = document.getElementById('secondary-kind') as HTMLSelectElement;
const secondaryUrl = document.getElementById('secondary-url') as HTMLInputElement;
const secondaryKey = document.getElementById('secondary-key') as HTMLInputElement;
const secondaryKeyHint = document.getElementById('secondary-key-hint') as HTMLSpanElement;
const connectSecondaryBtn = document.getElementById('connect-secondary-btn') as HTMLButtonElement;

let primaryDiscoveredModels: string[] = [];
let secondaryDiscoveredModels: string[] = [];

// ==================== Audio (TTS & STT) Tab Elements ====================
const audioStatusBadge = document.getElementById('audio-status-badge') as HTMLDivElement;
const audioStatusText = document.getElementById('audio-status-text') as HTMLSpanElement;
const btnTestDemoVoice = document.getElementById('btn-test-demo-voice') as HTMLButtonElement;
const ttsEnabledCheckbox = document.getElementById('tts-enabled') as HTMLInputElement;
const ttsEngineSelect = document.getElementById('tts-engine-select') as HTMLSelectElement;
const ttsVoiceLangSelect = document.getElementById('tts-voice-lang') as HTMLSelectElement;
const ttsTimeoutInput = document.getElementById('tts-timeout-sec') as HTMLInputElement;
const ttsShowBubbleCheckbox = document.getElementById('tts-show-bubble') as HTMLInputElement;

const fishConfigPanel = document.getElementById('fish-config-panel') as HTMLElement;
const btnTestFishVoice = document.getElementById('btn-test-fish-voice') as HTMLButtonElement;
const fishModelSelect = document.getElementById('fish-model-select') as HTMLSelectElement;
const fishBaseUrl = document.getElementById('fish-base-url') as HTMLInputElement;
const fishApiKey = document.getElementById('fish-api-key') as HTMLInputElement;
const fishKeyHint = document.getElementById('fish-key-hint') as HTMLSpanElement;
const btnToggleFishKey = document.getElementById('btn-toggle-fish-key') as HTMLButtonElement;
const btnClearFishKey = document.getElementById('btn-clear-fish-key') as HTMLButtonElement;
const fishReferenceId = document.getElementById('fish-reference-id') as HTMLInputElement;
const fishProxyUrl = document.getElementById('fish-proxy-url') as HTMLInputElement;

const gsvConfigPanel = document.getElementById('gsv-config-panel') as HTMLElement;
const btnTestGsvVoice = document.getElementById('btn-test-gsv-voice') as HTMLButtonElement;
const gsvBaseUrl = document.getElementById('gsv-base-url') as HTMLInputElement;
const gsvRefAudio = document.getElementById('gsv-ref-audio') as HTMLInputElement;
const gsvPromptText = document.getElementById('gsv-prompt-text') as HTMLInputElement;
const gsvPromptLang = document.getElementById('gsv-prompt-lang') as HTMLSelectElement;
const gsvTextLang = document.getElementById('gsv-text-lang') as HTMLSelectElement;
const gsvGptWeights = document.getElementById('gsv-gpt-weights') as HTMLInputElement;
const gsvSovitsWeights = document.getElementById('gsv-sovits-weights') as HTMLInputElement;

const sttEnabledCheckbox = document.getElementById('stt-enabled') as HTMLInputElement;
const sttProviderSelect = document.getElementById('stt-provider-select') as HTMLSelectElement;

let pendingClearFishKey = false;

const memoryTab = new MemoryTabController({
  desktop,
  setFeedback
});

const sttPanel = new SttPanelController({
  desktop,
  setFeedback
});

const toolsTab = new ToolsTabController({
  desktop,
  setFeedback
});

const mcpPanel = new McpPanelController({
  desktop,
  setFeedback
});

function setFeedback(msg: string, tone: 'neutral' | 'ok' | 'err' = 'neutral'): void {
  feedbackMsg.textContent = msg;
  feedbackMsg.className = `feedback-msg${tone === 'ok' ? ' ok' : tone === 'err' ? ' err' : ''}`;
}

function refreshSaveButtonLabel(): void {
  saveBtn.textContent =
    activeTab === 'persona'
      ? t(currentLocale, 'settings.save.persona')
      : activeTab === 'api'
        ? t(currentLocale, 'settings.save.api')
        : activeTab === 'audio'
          ? t(currentLocale, 'settings.save.audio')
          : activeTab === 'tools'
            ? t(currentLocale, 'settings.save.tools')
            : t(currentLocale, 'settings.save.memory');
}

function applyLocaleView(locale: SupportedLocale, pref: LocalePreference): void {
  currentLocale = locale;
  currentLocalePref = pref;
  document.title = t(locale, 'settings.title');
  if (localeSelect) {
    localeSelect.value = pref;
  }
  applySettingsLocale(document, locale);
  refreshSaveButtonLabel();
}

function switchTab(nextTab: SettingsTabName): void {
  activeTab = nextTab;
  const isPersona = nextTab === 'persona';
  const isApi = nextTab === 'api';
  const isAudio = nextTab === 'audio';
  const isMemory = nextTab === 'memory';
  const isTools = nextTab === 'tools';
  tabBtnPersona.classList.toggle('active', isPersona);
  tabBtnApi.classList.toggle('active', isApi);
  tabBtnAudio.classList.toggle('active', isAudio);
  tabBtnMemory.classList.toggle('active', isMemory);
  tabBtnTools.classList.toggle('active', isTools);
  panePersona.classList.toggle('hidden', !isPersona);
  paneApi.classList.toggle('hidden', !isApi);
  paneAudio.classList.toggle('hidden', !isAudio);
  paneMemory.classList.toggle('hidden', !isMemory);
  paneTools.classList.toggle('hidden', !isTools);
  refreshSaveButtonLabel();
  setFeedback('');
  if (isAudio && desktop) {
    void Promise.all([desktop.getAudioSettings(), desktop.getSttSettings()]).then(
      ([audioView, sttView]) => {
        if (audioView && audioView.ok) renderAudioView(audioView);
        if (sttView) sttPanel.renderView(sttView);
      }
    );
  } else if (isMemory && desktop) {
    void memoryTab.refresh(true);
  } else if (isTools && desktop) {
    void toolsTab.refresh(true);
    void mcpPanel.refresh(true);
  }
}

tabBtnPersona.addEventListener('click', () => switchTab('persona'));
tabBtnApi.addEventListener('click', () => switchTab('api'));
tabBtnAudio.addEventListener('click', () => switchTab('audio'));
tabBtnMemory.addEventListener('click', () => switchTab('memory'));
tabBtnTools.addEventListener('click', () => switchTab('tools'));

// ==================== Persona Logic ====================

function populatePersonaForm(preset: PersonaPreset): void {
  currentPresetId = preset.id;
  pCharacterName.value = preset.character_name;
  pUserAddress.value = preset.user_address;
  pIdentity.value = preset.identity_setting;
  pBehavior.value = preset.behavior_style;
  pExpression.value = preset.expression_style;
  pExamples.value = preset.reference_examples;
  pSceneDaily.value = preset.scene_daily_chat;
  pSceneVisual.value = preset.scene_visual_inspect;
  pSceneGame.value = preset.scene_game_companion;
  pConfirmTmpl.value = preset.confirm_prompt_template;
  pErrorReply.value = preset.upstream_error_reply;
  pMissingKey.value = preset.missing_key_reply;

  btnDeletePersona.classList.toggle('hidden', preset.builtin);
}

function collectCurrentPersonaFields(overrideId?: string, overrideName?: string): Partial<PersonaPreset> {
  const existing = loadedPresets.find((p) => p.id === currentPresetId);
  return {
    id: overrideId !== undefined ? overrideId : currentPresetId,
    name: overrideName || existing?.name || pCharacterName.value.trim() || '牧濑红莉栖自定义人设',
    locale: existing?.locale || currentLocale,
    worldline_code: overrideId === '' ? '' : existing?.worldline_code || '',
    character_name: pCharacterName.value.trim() || '牧濑红莉栖',
    user_address: pUserAddress.value.trim() || '你',
    identity_setting: pIdentity.value.trim(),
    behavior_style: pBehavior.value.trim(),
    expression_style: pExpression.value.trim(),
    reference_examples: pExamples.value.trim(),
    scene_daily_chat: pSceneDaily.value.trim(),
    scene_visual_inspect: pSceneVisual.value.trim(),
    scene_game_companion: pSceneGame.value.trim(),
    confirm_prompt_template: pConfirmTmpl.value.trim(),
    upstream_error_reply: pErrorReply.value.trim(),
    missing_key_reply: pMissingKey.value.trim(),
    greeting_text: overrideId === '' ? '' : existing?.greeting_text || '',
    greeting_ja: overrideId === '' ? '' : existing?.greeting_ja || '',
    greeting_expression: existing?.greeting_expression || 'calm',
    greeting_motion: existing?.greeting_motion || 'nod'
  };
}

function formatPresetOptionText(p: PersonaPreset): string {
  const wlPrefix = p.worldline_code ? `[${p.worldline_code}] ` : '';
  if (!p.builtin) {
    return `${wlPrefix}${p.name}（${t(currentLocale, 'tray.persona.customTag')}）`;
  }
  return `${wlPrefix}${p.name}`;
}

function renderPersonaView(view: PersonaSettingsView): void {
  if (!view.ok) {
    setFeedback(view.error || '读取人设失败', 'err');
    return;
  }
  loadedPresets = view.presets;
  pProtocolPreview.textContent = view.live2d_protocol_preview;

  personaPresetSelect.textContent = '';
  const primaryList: PersonaPreset[] = [];
  const otherLocaleList: PersonaPreset[] = [];
  for (const p of loadedPresets) {
    if (!p.builtin || (p.locale || 'zh-CN') === currentLocale) {
      primaryList.push(p);
    } else {
      otherLocaleList.push(p);
    }
  }

  for (const p of primaryList) {
    const opt = document.createElement('option');
    opt.value = p.id;
    opt.textContent = formatPresetOptionText(p);
    personaPresetSelect.appendChild(opt);
  }

  if (otherLocaleList.length > 0) {
    const group = document.createElement('optgroup');
    group.label = t(currentLocale, 'settings.persona.otherLocalesGroup');
    for (const p of otherLocaleList) {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = formatPresetOptionText(p);
      group.appendChild(opt);
    }
    personaPresetSelect.appendChild(group);
  }

  const active =
    loadedPresets.find((p) => p.id === view.active_preset_id) || loadedPresets[0];
  if (active) {
    personaPresetSelect.value = active.id;
    populatePersonaForm(active);
  }
}

personaPresetSelect.addEventListener('change', async () => {
  const selectedId = personaPresetSelect.value;
  const target = loadedPresets.find((p) => p.id === selectedId);
  if (!target) return;
  populatePersonaForm(target);
  if (desktop) {
    const view = await desktop.savePersonaSettings({
      action: 'select_preset',
      preset_id: selectedId
    });
    if (view.ok) {
      renderPersonaView(view);
      setFeedback(`已切换当前激活人设为「${target.name}」！`, 'ok');
    }
  }
});

btnShowSaveAs.addEventListener('click', () => {
  saveAsBar.classList.remove('hidden');
  saveAsNameInput.value = `${pCharacterName.value.trim() || '牧濑红莉栖'} · 我的调校版`;
  saveAsNameInput.focus();
  saveAsNameInput.select();
});

btnCancelSaveAs.addEventListener('click', () => {
  saveAsBar.classList.add('hidden');
});

btnConfirmSaveAs.addEventListener('click', async () => {
  if (!desktop) return;
  const newName = saveAsNameInput.value.trim();
  if (!newName) {
    setFeedback('请先输入新预设名称。', 'err');
    return;
  }
  const newPreset = collectCurrentPersonaFields('', newName);
  const view = await desktop.savePersonaSettings({
    action: 'save_preset',
    preset: newPreset
  });
  if (view.ok) {
    saveAsBar.classList.add('hidden');
    renderPersonaView(view);
    setFeedback(`已另存并激活新预设：「${newName}」！`, 'ok');
  } else {
    setFeedback(view.error || '新建预设失败', 'err');
  }
});

btnDeletePersona.addEventListener('click', async () => {
  if (!desktop) return;
  const target = loadedPresets.find((p) => p.id === currentPresetId);
  if (!target || target.builtin) return;
  const view = await desktop.savePersonaSettings({
    action: 'delete_preset',
    preset_id: currentPresetId
  });
  if (view.ok) {
    renderPersonaView(view);
    setFeedback(`已删除自定义预设「${target.name}」。`, 'ok');
  } else {
    setFeedback(view.error || '删除失败', 'err');
  }
});

btnResetPersona.addEventListener('click', async () => {
  if (!desktop) return;
  const view = await desktop.resetPersonaSettings();
  if (view.ok) {
    renderPersonaView(view);
    setFeedback('已恢复官方精调默认人设并立即生效！', 'ok');
  } else {
    setFeedback(view.error || '恢复默认失败', 'err');
  }
});

btnExportPersona.addEventListener('click', () => {
  const data = collectCurrentPersonaFields();
  const exportObj = {
    schema: 'kurisu04.persona.v1',
    preset: { ...data, builtin: false }
  };
  const blob = new Blob([JSON.stringify(exportObj, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  const safeName = (data.name || 'kurisu_persona').replace(/[\\/:*?"<>|\s]+/g, '_');
  a.href = url;
  a.download = `${safeName}.persona.json`;
  a.click();
  URL.revokeObjectURL(url);
  setFeedback(`已导出人设文件：${safeName}.persona.json（不含任何 API 密钥，可安全分享）`, 'ok');
});

btnImportPersona.addEventListener('click', () => {
  fileImportPersona.value = '';
  fileImportPersona.click();
});

fileImportPersona.addEventListener('change', async () => {
  if (!desktop || !fileImportPersona.files?.length) return;
  const file = fileImportPersona.files[0];
  try {
    const rawText = await file.text();
    const parsed = JSON.parse(rawText);
    const rawPreset = parsed.preset && typeof parsed.preset === 'object' ? parsed.preset : parsed;
    if (!rawPreset || typeof rawPreset !== 'object' || !rawPreset.identity_setting) {
      setFeedback('导入失败：JSON 文件中未找到有效的人设字段 (identity_setting)。', 'err');
      return;
    }
    const importPayload: Partial<PersonaPreset> = {
      ...rawPreset,
      id: '',
      builtin: false,
      name: String(rawPreset.name || file.name.replace(/\.json$/i, ''))
    };
    const view = await desktop.savePersonaSettings({
      action: 'import_preset',
      preset: importPayload
    });
    if (view.ok) {
      renderPersonaView(view);
      setFeedback(`成功导入并启用人设：「${importPayload.name}」！`, 'ok');
    } else {
      setFeedback(view.error || '导入失败', 'err');
    }
  } catch (err) {
    setFeedback(`解析导入 JSON 失败：${err instanceof Error ? err.message : String(err)}`, 'err');
  }
});

// ==================== API & Model Division Logic ====================

function getEffectivePrimaryModel(): string {
  const custom = primaryModelCustom.value.trim();
  if (custom) return custom;
  return primaryModelSelect.value.trim();
}

function rebuildPrimaryModelSelect(selectedModel?: string): void {
  const current = (selectedModel ?? getEffectivePrimaryModel()).trim();
  primaryModelSelect.innerHTML = '';

  if (primaryDiscoveredModels.length === 0) {
    const opt = document.createElement('option');
    opt.value = current;
    opt.textContent = current
      ? `${current}（尚未连接刷新列表）`
      : '（请点上方「连接并获取模型」，或在右侧手输）';
    primaryModelSelect.appendChild(opt);
    primaryModelCustom.value = current;
    modelsCountBadge.classList.add('hidden');
  } else {
    modelsCountBadge.textContent = `已获取 ${primaryDiscoveredModels.length} 个可用模型`;
    modelsCountBadge.classList.remove('hidden');

    for (const m of primaryDiscoveredModels) {
      const opt = document.createElement('option');
      opt.value = m;
      opt.textContent = m;
      primaryModelSelect.appendChild(opt);
    }

    if (current && primaryDiscoveredModels.includes(current)) {
      primaryModelSelect.value = current;
      primaryModelCustom.value = '';
    } else if (!current && primaryDiscoveredModels.length > 0) {
      primaryModelSelect.value = primaryDiscoveredModels[0];
      primaryModelCustom.value = '';
    } else {
      const customOpt = document.createElement('option');
      customOpt.value = current;
      customOpt.textContent = `${current}（手动指定）`;
      primaryModelSelect.appendChild(customOpt);
      primaryModelSelect.value = current;
      primaryModelCustom.value = current;
    }
  }

  refreshAllSlotDropdownLabels();
}

function rebuildSlotSelect(row: HTMLDivElement, desiredModel?: string): void {
  const srcSel = row.querySelector<HTMLSelectElement>('.slot-source')!;
  const modSel = row.querySelector<HTMLSelectElement>('.slot-model-select')!;
  const modCustom = row.querySelector<HTMLInputElement>('.slot-model-custom')!;

  const currentVal =
    desiredModel !== undefined
      ? desiredModel.trim()
      : modSel.value === CUSTOM_SENTINEL
        ? modCustom.value.trim()
        : modSel.value.trim();

  const pool =
    srcSel.value === 'secondary' && secondaryDiscoveredModels.length > 0
      ? secondaryDiscoveredModels
      : primaryDiscoveredModels;

  const mainModel = getEffectivePrimaryModel();
  modSel.innerHTML = '';

  const followOpt = document.createElement('option');
  followOpt.value = '';
  followOpt.textContent = mainModel
    ? `由主模型 (${mainModel}) 包揽`
    : '由主模型包揽（默认）';
  modSel.appendChild(followOpt);

  for (const m of pool) {
    const opt = document.createElement('option');
    opt.value = m;
    opt.textContent = m;
    modSel.appendChild(opt);
  }

  const customOpt = document.createElement('option');
  customOpt.value = CUSTOM_SENTINEL;
  customOpt.textContent = '手动输入模型名…';
  modSel.appendChild(customOpt);

  if (!currentVal) {
    modSel.value = '';
    modCustom.value = '';
    modCustom.classList.add('hidden');
  } else if (pool.includes(currentVal)) {
    modSel.value = currentVal;
    modCustom.value = '';
    modCustom.classList.add('hidden');
  } else {
    modSel.value = CUSTOM_SENTINEL;
    modCustom.value = currentVal;
    modCustom.classList.remove('hidden');
  }
}

function refreshAllSlotDropdownLabels(): void {
  for (const slot of SLOTS) {
    const row = document.querySelector<HTMLDivElement>(`.slot-row[data-slot="${slot}"]`);
    if (row) rebuildSlotSelect(row);
  }
}

function renderLlmView(view: LlmSettingsView): void {
  if (!view.ok) {
    setFeedback(view.error || '读取 API 配置失败', 'err');
    return;
  }

  if (view.memory.bge_m3_detected && view.memory.memory_active) {
    memoryBadge.className = 'status-badge active';
    const detail = view.memory.embedding_detail ? ` (${view.memory.embedding_detail})` : '';
    memoryBadgeText.textContent = `本机 bge-m3 已装配${detail} · 长期记忆已开启（已存 ${view.memory.facts} 条事实 / ${view.memory.episodes} 段情景）`;
  } else {
    memoryBadge.className = 'status-badge inactive';
    memoryBadgeText.textContent = '本机未检测到 bge-m3 · 记忆功能默认不启动（当前仅进行实时吐槽）';
  }

  primaryKind.value = view.primary.kind;
  primaryUrl.value = view.primary.base_url;
  primaryKey.value = '';
  primaryKeyHint.textContent = view.primary.has_api_key
    ? `已存密钥：${view.primary.api_key_masked}（不改可留空）`
    : '尚未保存密钥';

  secondaryEnabled.checked = view.secondary.enabled;
  secondaryKind.value = view.secondary.kind;
  secondaryUrl.value = view.secondary.base_url;
  secondaryKey.value = '';
  secondaryKeyHint.textContent = view.secondary.has_api_key
    ? `已存密钥：${view.secondary.api_key_masked}`
    : '';
  if (view.secondary.enabled) {
    secondaryDetails.open = true;
  }

  rebuildPrimaryModelSelect(view.primary.model);

  for (const slot of SLOTS) {
    const row = document.querySelector<HTMLDivElement>(`.slot-row[data-slot="${slot}"]`);
    if (!row) continue;
    const ov = view.slot_overrides[slot] || { source: 'primary', model: '' };
    const srcSel = row.querySelector<HTMLSelectElement>('.slot-source')!;
    srcSel.value = ov.source;
    rebuildSlotSelect(row, ov.model);
  }
}

async function fetchModelsForSource(source: SlotSourceOption, silent = false): Promise<void> {
  if (!desktop) return;
  const isSecondary = source === 'secondary';
  const btn = isSecondary ? connectSecondaryBtn : connectModelsBtn;
  const kind = (isSecondary ? secondaryKind.value : primaryKind.value) as ProviderKindOption;
  const baseUrl = (isSecondary ? secondaryUrl.value : primaryUrl.value).trim();
  const typedKey = (isSecondary ? secondaryKey.value : primaryKey.value).trim();

  btn.disabled = true;
  if (!silent) {
    setFeedback('正在连接接口并拉取可调用的模型清单…');
  }
  try {
    const res = await desktop.listLlmModels({
      source,
      kind,
      base_url: baseUrl,
      api_key: typedKey || undefined
    });
    if (res.ok) {
      if (isSecondary) {
        secondaryDiscoveredModels = res.models;
        refreshAllSlotDropdownLabels();
      } else {
        const keepCurrent = getEffectivePrimaryModel();
        primaryDiscoveredModels = res.models;
        rebuildPrimaryModelSelect(keepCurrent);
      }
      if (!silent) {
        setFeedback(
          `连接成功 (${res.latency_ms}ms) · 已加载 ${res.models.length} 个可调用模型！`,
          'ok'
        );
      }
    } else if (!silent) {
      setFeedback(`获取模型未通过：${res.error}`, 'err');
    }
  } finally {
    btn.disabled = false;
  }
}

function collectApiSavePayload(): LlmSettingsSavePayload {
  const slotOverrides = {} as Record<LlmSlotName, { source: SlotSourceOption; model: string }>;
  for (const slot of SLOTS) {
    const row = document.querySelector<HTMLDivElement>(`.slot-row[data-slot="${slot}"]`)!;
    const src = (row.querySelector<HTMLSelectElement>('.slot-source')?.value ||
      'primary') as SlotSourceOption;
    const modSel = row.querySelector<HTMLSelectElement>('.slot-model-select')!;
    const modCustom = row.querySelector<HTMLInputElement>('.slot-model-custom')!;
    const mod =
      modSel.value === CUSTOM_SENTINEL ? modCustom.value.trim() : modSel.value.trim();
    slotOverrides[slot] = { source: src, model: mod };
  }

  return {
    primary: {
      kind: primaryKind.value as ProviderKindOption,
      base_url: primaryUrl.value.trim(),
      model: getEffectivePrimaryModel(),
      api_key: primaryKey.value.trim() || undefined
    },
    secondary: {
      enabled: secondaryEnabled.checked,
      kind: secondaryKind.value as ProviderKindOption,
      base_url: secondaryUrl.value.trim(),
      api_key: secondaryKey.value.trim() || undefined
    },
    slot_overrides: slotOverrides
  };
}

document.querySelectorAll<HTMLButtonElement>('.api-preset-chip').forEach((btn) => {
  btn.addEventListener('click', () => {
    const preset = btn.dataset.preset;
    primaryDiscoveredModels = [];
    if (preset === 'openai') {
      primaryKind.value = 'openai_compatible';
      primaryUrl.value = 'https://api.openai.com/v1';
      primaryKey.focus();
      setFeedback('已填入 OpenAI 标准接口格式，填入 API Key 后点「连接并获取模型」。');
    } else if (preset === 'deepseek') {
      primaryKind.value = 'openai_compatible';
      primaryUrl.value = 'https://api.deepseek.com/v1';
      primaryKey.focus();
      setFeedback('已填入 DeepSeek 官方接口地址，填入 API Key 后点「连接并获取模型」。');
    } else if (preset === 'gemini') {
      primaryKind.value = 'gemini';
      primaryUrl.value = 'https://generativelanguage.googleapis.com/v1beta';
      primaryKey.focus();
      setFeedback('已填入 Google Gemini 官方地址，填入 API Key 后点「连接并获取模型」。');
    }
    rebuildPrimaryModelSelect('');
  });
});

primaryModelSelect.addEventListener('change', () => {
  if (primaryModelSelect.value) {
    primaryModelCustom.value = '';
  }
  refreshAllSlotDropdownLabels();
});

primaryModelCustom.addEventListener('input', () => {
  refreshAllSlotDropdownLabels();
});

for (const slot of SLOTS) {
  const row = document.querySelector<HTMLDivElement>(`.slot-row[data-slot="${slot}"]`);
  if (!row) continue;
  const srcSel = row.querySelector<HTMLSelectElement>('.slot-source')!;
  const modSel = row.querySelector<HTMLSelectElement>('.slot-model-select')!;
  const modCustom = row.querySelector<HTMLInputElement>('.slot-model-custom')!;

  srcSel.addEventListener('change', () => rebuildSlotSelect(row, ''));
  modSel.addEventListener('change', () => {
    if (modSel.value === CUSTOM_SENTINEL) {
      modCustom.classList.remove('hidden');
      modCustom.focus();
    } else {
      modCustom.value = '';
      modCustom.classList.add('hidden');
    }
  });
}

connectModelsBtn.addEventListener('click', () => {
  void fetchModelsForSource('primary', false);
});

connectSecondaryBtn.addEventListener('click', () => {
  void fetchModelsForSource('secondary', false);
});

toggleKeyVisBtn.addEventListener('click', () => {
  const isPwd = primaryKey.type === 'password';
  primaryKey.type = isPwd ? 'text' : 'password';
  toggleKeyVisBtn.textContent = isPwd ? '隐藏' : '显示';
});

clearSlotsBtn.addEventListener('click', () => {
  for (const slot of SLOTS) {
    const row = document.querySelector<HTMLDivElement>(`.slot-row[data-slot="${slot}"]`);
    if (!row) continue;
    const srcSel = row.querySelector<HTMLSelectElement>('.slot-source')!;
    srcSel.value = 'primary';
    rebuildSlotSelect(row, '');
  }
  setFeedback('已重置所有角色分工为「由主模型包揽」，点保存即可生效。');
});

testPrimaryBtn.addEventListener('click', async () => {
  if (!desktop) return;
  const model = getEffectivePrimaryModel();
  if (!model) {
    setFeedback('请先选择或输入主模型名称后再测试对话连通。', 'err');
    return;
  }
  testPrimaryBtn.disabled = true;
  setFeedback(`正在用 ${model} 发送对话连通测试…`);
  try {
    const res = await desktop.testLlmSettings({
      source: 'primary',
      kind: primaryKind.value as ProviderKindOption,
      base_url: primaryUrl.value.trim(),
      model,
      api_key: primaryKey.value.trim() || undefined
    });
    if (res.ok) {
      setFeedback(
        `对话测试通过 (${res.latency_ms}ms) · ${model} 返回：「${res.reply_preview}」`,
        'ok'
      );
    } else {
      setFeedback(`对话测试未通过：${res.error}`, 'err');
    }
  } finally {
    testPrimaryBtn.disabled = false;
  }
});

// ==================== Audio (TTS & STT) Logic ====================

function syncAudioEngineVisibility(): void {
  const isFish = ttsEngineSelect.value !== 'gpt_sovits';
  fishConfigPanel.classList.toggle('hidden', !isFish);
  gsvConfigPanel.classList.toggle('hidden', isFish);

  if (ttsEnabledCheckbox.checked) {
    audioStatusBadge.className = 'status-badge active';
    const langTag = ttsVoiceLangSelect.value === 'zh' ? '中文配音' : '日语原声 + 中文字幕';
    const engineLabel = isFish
      ? `Fish Audio (${fishModelSelect.value || 's2.1-pro-free'})`
      : `GPT-SoVITS (${gsvBaseUrl.value.trim() || 'http://127.0.0.1:9880'})`;
    audioStatusText.textContent = `已启用红莉栖语音 · ${langTag} · ${engineLabel}`;
  } else {
    audioStatusBadge.className = 'status-badge';
    audioStatusText.textContent = '当前为纯气泡字幕模式（0 显存占用 · 不发送任何语音请求）';
  }
}

function renderAudioView(view: AudioSettingsView): void {
  if (!view || !view.ok) {
    if (view?.error) setFeedback(view.error, 'err');
    return;
  }
  pendingClearFishKey = false;
  fishApiKey.value = '';

  const tts = view.tts;
  ttsEnabledCheckbox.checked = Boolean(tts.enabled);
  ttsEngineSelect.value = tts.preferred_engine === 'gpt_sovits' ? 'gpt_sovits' : 'fish_audio';
  ttsVoiceLangSelect.value = tts.voice_language === 'zh' ? 'zh' : 'ja';
  ttsTimeoutInput.value = String(tts.first_chunk_timeout_sec ?? 6.0);
  ttsShowBubbleCheckbox.checked = Boolean(tts.show_bubble_with_voice);

  const fish = tts.fish_audio;
  fishBaseUrl.value = fish.base_url || 'https://api.fish.audio/v1/tts';
  fishModelSelect.value = fish.model || 's2.1-pro-free';
  fishReferenceId.value = fish.reference_id || '';
  fishProxyUrl.value = fish.proxy_url || '';
  if (fish.has_api_key) {
    fishKeyHint.textContent = fish.api_key_from_env
      ? `已从系统环境变量读取 (${fish.api_key_masked})`
      : `已保存密钥 (${fish.api_key_masked})`;
  } else {
    fishKeyHint.textContent = '';
  }

  const gsv = tts.gpt_sovits;
  gsvBaseUrl.value = gsv.base_url || 'http://127.0.0.1:9880';
  gsvRefAudio.value = gsv.default_ref_audio_path || '';
  gsvPromptText.value = gsv.default_prompt_text || '';
  gsvPromptLang.value = gsv.prompt_lang || 'ja';
  gsvTextLang.value = gsv.text_lang || 'zh';
  gsvGptWeights.value = gsv.gpt_weights_path || '';
  gsvSovitsWeights.value = gsv.sovits_weights_path || '';

  const stt = view.stt;
  sttEnabledCheckbox.checked = Boolean(stt.enabled);
  if (stt.provider && stt.provider !== 'disabled') {
    sttProviderSelect.value = stt.provider;
  }

  syncAudioEngineVisibility();
}

function collectAudioSavePayload(): AudioSettingsSavePayload {
  const timeoutParsed = Number.parseFloat(ttsTimeoutInput.value);
  return {
    tts: {
      enabled: ttsEnabledCheckbox.checked,
      preferred_engine: ttsEngineSelect.value === 'gpt_sovits' ? 'gpt_sovits' : 'fish_audio',
      voice_language: ttsVoiceLangSelect.value === 'zh' ? 'zh' : 'ja',
      show_bubble_with_voice: ttsShowBubbleCheckbox.checked,
      first_chunk_timeout_sec: Number.isFinite(timeoutParsed) ? timeoutParsed : 4.0,
      fish_audio: {
        base_url: fishBaseUrl.value.trim() || 'https://api.fish.audio/v1/tts',
        model: fishModelSelect.value || 's2.1-pro-free',
        reference_id: fishReferenceId.value.trim(),
        proxy_url: fishProxyUrl.value.trim(),
        api_key: fishApiKey.value.trim() || undefined,
        clear_api_key: pendingClearFishKey || undefined
      },
      gpt_sovits: {
        base_url: gsvBaseUrl.value.trim() || 'http://127.0.0.1:9880',
        default_ref_audio_path: gsvRefAudio.value.trim(),
        default_prompt_text: gsvPromptText.value.trim(),
        prompt_lang: gsvPromptLang.value || 'ja',
        text_lang: gsvTextLang.value || 'zh',
        gpt_weights_path: gsvGptWeights.value.trim(),
        sovits_weights_path: gsvSovitsWeights.value.trim()
      }
    },
    stt: {
      enabled: sttEnabledCheckbox.checked,
      provider: sttProviderSelect.value || 'openai_compatible'
    }
  };
}

ttsEnabledCheckbox.addEventListener('change', syncAudioEngineVisibility);
ttsEngineSelect.addEventListener('change', syncAudioEngineVisibility);
ttsVoiceLangSelect.addEventListener('change', syncAudioEngineVisibility);
fishModelSelect.addEventListener('change', syncAudioEngineVisibility);

btnToggleFishKey.addEventListener('click', () => {
  const isPwd = fishApiKey.type === 'password';
  fishApiKey.type = isPwd ? 'text' : 'password';
  btnToggleFishKey.textContent = isPwd ? '隐藏' : '显示';
});

btnClearFishKey.addEventListener('click', () => {
  pendingClearFishKey = true;
  fishApiKey.value = '';
  fishKeyHint.textContent = '（点保存后将清空已存密钥）';
  setFeedback('已标记清空 Fish Audio 密钥，点击右下角保存即可生效。');
});

fishApiKey.addEventListener('input', () => {
  if (fishApiKey.value.trim()) {
    pendingClearFishKey = false;
  }
});

document.querySelectorAll<HTMLButtonElement>('.fish-voice-chip').forEach((chip) => {
  chip.addEventListener('click', () => {
    const ref = chip.dataset.ref || '';
    if (!ref) return;
    fishReferenceId.value = ref;
    setFeedback(`已填入红莉栖音色「${chip.textContent?.trim()}」(${ref.slice(0, 8)}…)，可点右上角测试发声或直接保存！`);
  });
});

btnTestDemoVoice.addEventListener('click', async () => {
  if (!desktop) return;
  btnTestDemoVoice.disabled = true;
  setFeedback('正在合成离线语调测试音并驱动桌面红莉栖口型…');
  try {
    const res = await desktop.testAudioSettings({
      engine: 'demo',
      broadcast_to_pet: true
    });
    if (res.ok) {
      setFeedback(res.detail || '离线发声与口型测试已推送至桌面红莉栖！', 'ok');
    } else {
      setFeedback(`测试未通过：${res.error}`, 'err');
    }
  } finally {
    btnTestDemoVoice.disabled = false;
  }
});

btnTestFishVoice.addEventListener('click', async () => {
  if (!desktop) return;
  btnTestFishVoice.disabled = true;
  setFeedback('正在用当前 Fish Audio 参数试合成测试语音…');
  try {
    const res = await desktop.testAudioSettings({
      engine: 'fish_audio',
      voice_language: ttsVoiceLangSelect.value === 'zh' ? 'zh' : 'ja',
      broadcast_to_pet: true,
      fish_audio: {
        base_url: fishBaseUrl.value.trim(),
        api_key: fishApiKey.value.trim() || undefined,
        model: fishModelSelect.value,
        reference_id: fishReferenceId.value.trim(),
        proxy_url: fishProxyUrl.value.trim()
      }
    });
    if (res.ok) {
      setFeedback(`${res.detail} · 已同步让桌面红莉栖开口试播！`, 'ok');
    } else {
      setFeedback(`Fish Audio 测试未通过：${res.error}`, 'err');
    }
  } finally {
    btnTestFishVoice.disabled = false;
  }
});

btnTestGsvVoice.addEventListener('click', async () => {
  if (!desktop) return;
  btnTestGsvVoice.disabled = true;
  setFeedback('正在连接本机 / 局域网 GPT-SoVITS 服务试合成…');
  try {
    const res = await desktop.testAudioSettings({
      engine: 'gpt_sovits',
      voice_language: ttsVoiceLangSelect.value === 'zh' ? 'zh' : 'ja',
      broadcast_to_pet: true,
      gpt_sovits: {
        base_url: gsvBaseUrl.value.trim(),
        default_ref_audio_path: gsvRefAudio.value.trim(),
        default_prompt_text: gsvPromptText.value.trim(),
        prompt_lang: gsvPromptLang.value,
        text_lang: gsvTextLang.value
      }
    });
    if (res.ok) {
      setFeedback(`${res.detail} · 已同步让桌面红莉栖开口试播！`, 'ok');
    } else {
      setFeedback(`GPT-SoVITS 测试结果：${res.error}`, 'err');
    }
  } finally {
    btnTestGsvVoice.disabled = false;
  }
});

// ==================== Unified Save & Close ====================

saveBtn.addEventListener('click', async () => {
  if (!desktop) return;
  saveBtn.disabled = true;
  try {
    if (activeTab === 'persona') {
      setFeedback('正在保存人设与情境提示词…');
      const view = await desktop.savePersonaSettings({
        action: 'save_preset',
        preset: collectCurrentPersonaFields()
      });
      if (view.ok) {
        renderPersonaView(view);
        setFeedback('人设与情境提示词已热更新生效！下一句话就会按新人设回应。', 'ok');
      } else {
        setFeedback(view.error || '保存人设失败', 'err');
      }
    } else if (activeTab === 'audio') {
      setFeedback('正在保存语音与听觉设置并同步桌面托盘…');
      // Sequential save prevents concurrent read-modify-write collisions on config/settings.toml
      const view = await desktop.saveAudioSettings(collectAudioSavePayload());
      const sttView = await desktop.saveSttSettings(sttPanel.collectPayload());
      if (view.ok && sttView.ok !== false) {
        renderAudioView(view);
        sttPanel.renderView(sttView);
        const modeDesc = view.tts.enabled
          ? `语音朗读：${view.tts.mode === 'gpt_sovits' ? 'GPT-SoVITS' : 'Fish Audio'}`
          : '语音朗读：纯气泡';
        const sttDesc = sttView.enabled
          ? `语音听写：${sttView.mode === 'ptt' ? '按键说话' : '自动识别'}`
          : '语音听写：关闭';
        setFeedback(`已生效！${modeDesc} · ${sttDesc}`, 'ok');
      } else {
        setFeedback(
          view.error || sttView.error || '保存语音与听觉设置失败',
          'err'
        );
      }
    } else if (activeTab === 'memory') {
      setFeedback('正在刷新记忆列表…');
      await memoryTab.refresh(false);
    } else if (activeTab === 'tools') {
      setFeedback('正在保存实用工具、安全护栏与 MCP 扩展坞设置…');
      // Sequential save prevents concurrent read-modify-write collisions on config/settings.toml
      const view = await desktop.saveToolsSettings(toolsTab.collectPayload());
      const mcpView = await desktop.saveMcpSettings(mcpPanel.collectPayload());
      if (view && view.ok !== false && mcpView && mcpView.ok !== false) {
        toolsTab.renderView(view, true);
        mcpPanel.renderView(mcpView, true);
        setFeedback('实用工具、安全护栏与 MCP 扩展坞设置已保存并立即生效！', 'ok');
      } else {
        setFeedback(
          view?.error || mcpView?.error || '保存实用工具或 MCP 扩展坞设置失败',
          'err'
        );
      }
    } else {
      const model = getEffectivePrimaryModel();
      if (!primaryUrl.value.trim() || !model) {
        setFeedback('请填写主接口地址 (Base URL) 并选择/输入主模型名称。', 'err');
        return;
      }
      setFeedback('正在保存 API 配置并立即热生效…');
      const view = await desktop.saveLlmSettings(collectApiSavePayload());
      if (view.ok) {
        renderLlmView(view);
        setFeedback(`API 配置已生效！当前主模型：${model}`, 'ok');
      } else {
        setFeedback(view.error || '保存 API 配置失败', 'err');
      }
    }
  } finally {
    saveBtn.disabled = false;
  }
});

function closeSelf(): void {
  desktop?.closeSettingsWindow();
}

closeBtn.addEventListener('click', closeSelf);
cancelBtn.addEventListener('click', closeSelf);
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    closeSelf();
  }
});

async function init(): Promise<void> {
  switchTab(activeTab);
  if (!desktop) {
    setFeedback('当前不在 Electron 桌面环境中，仅供静态预览。', 'err');
    return;
  }

  desktop.onSettingsSwitchTab((tab) => {
    switchTab(tab);
  });

  desktop.onLocaleChanged((locView) => {
    applyLocaleView(locView.locale, locView.preference);
    void desktop.getPersonaSettings().then((pv) => renderPersonaView(pv));
  });

  desktop.onPersonaChanged?.((pv) => {
    if (pv && pv.ok) {
      renderPersonaView(pv);
    }
  });

  if (localeSelect) {
    localeSelect.addEventListener('change', async () => {
      const nextPref = normalizeLocalePreference(localeSelect.value);
      const res = await desktop.setLocalePreference(nextPref, true);
      applyLocaleView(res.locale, res.preference);
      // Automatically reload Tab 1 persona list so synced EN/JA/ZH official preset appears immediately
      const pv = await desktop.getPersonaSettings();
      renderPersonaView(pv);
      setFeedback(
        t(res.locale, 'settings.langSwitched', { lang: formatLocaleDisplayName(res.locale) }),
        'ok'
      );
    });
  }

  const [personaView, llmView, audioView, sttView, memoryView, toolsView, mcpView, localeView] =
    await Promise.all([
      desktop.getPersonaSettings(),
      desktop.getLlmSettings(),
      desktop.getAudioSettings(),
      desktop.getSttSettings(),
      desktop.getMemories(),
      desktop.getToolsSettings(),
      desktop.getMcpSettings(),
      desktop.getLocaleSettings()
    ]);
  applyLocaleView(localeView.locale, localeView.preference);
  renderPersonaView(personaView);
  renderLlmView(llmView);
  renderAudioView(audioView);
  sttPanel.renderView(sttView);
  memoryTab.renderView(memoryView);
  toolsTab.renderView(toolsView, true);
  mcpPanel.renderView(mcpView, true);

  if (llmView.ok && llmView.primary.base_url && llmView.primary.has_api_key) {
    await fetchModelsForSource('primary', true);
  }
}

void init();
