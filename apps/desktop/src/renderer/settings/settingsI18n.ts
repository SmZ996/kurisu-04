import { applyI18nToDom, type SupportedLocale } from '../../shared/i18n';

/**
 * Exact text lookup map for static controls across all 5 Settings Center tabs
 * so switching between zh-CN / en / ja refreshes every label, section title,
 * and button in-place without recreating DOM nodes or losing event listeners.
 */
const SETTINGS_PHRASE_MAP: Record<string, { en: string; ja: string }> = {
  '人设预设与分享（独立于 API 密钥，可安全导入导出）': {
    en: 'Persona Presets & Sharing (Decoupled from API Keys, Safe to Share)',
    ja: 'ペルソナプリセット共有（APIキー非依存・安全にインポート／エクスポート）'
  },
  '另存为新预设': { en: 'Save As New', ja: '別名で保存' },
  '导入 JSON': { en: 'Import JSON', ja: 'JSON 読込' },
  '导出 JSON': { en: 'Export JSON', ja: 'JSON 書出' },
  '删除当前预设': { en: 'Delete Preset', ja: '現在のプリセット削除' },
  '恢复出厂默认': { en: 'Factory Reset', ja: '初期設定に戻す' },
  '角色核心设定与语言风格（模块化调校）': {
    en: 'Core Identity & Expression Style (Modular Tuning)',
    ja: 'キャラクター基本設定・口調スタイル'
  },
  '角色名称': { en: 'Character Name', ja: 'キャラクター名' },
  '对你的称呼': { en: 'How She Calls You', ja: 'ユーザーへの呼び方' },
  '身份背景与关系设定': { en: 'Identity & Relationship', ja: '身分・関係性の設定' },
  '性格与行为准则': { en: 'Personality & Behavior Rules', ja: '性格・行動方針' },
  '语言与吐槽风格': { en: 'Speech & Banter Style', ja: '口調・ツッコミの傾向' },
  '参考台词样例（帮助大模型抓准语感）': {
    en: 'Reference Dialogue Examples (Few-Shot Tone)',
    ja: '参考セリフ例（口調の基準）'
  },
  '分情境提示词（不同桌面场景下的自然反应）': {
    en: 'Context-Specific Prompts (Natural Reactions by Scenario)',
    ja: 'シーン別プロンプト（状況ごとの自然な反応）'
  },
  '日常聊天引导': { en: 'Daily Chat Guidance', ja: '日常会話ガイド' },
  '截屏 / 画面分析引导': { en: 'Screenshot & Screen Analysis', ja: 'スクショ・画面解析ガイド' },
  '全屏游戏陪玩引导': { en: 'Fullscreen Game Companion', ja: 'ゲーム見守りモードガイド' },
  '接口连接与模型拉取（支持任意 OpenAI / Gemini 协议）': {
    en: 'API Connection & Model Discovery (OpenAI / Gemini Compatible)',
    ja: 'API 接続とモデル取得（OpenAI / Gemini 互換）'
  },
  '主接口协议': { en: 'Primary Protocol', ja: 'メイン API 方式' },
  '主接口地址 (Base URL)': { en: 'Primary Base URL', ja: 'メイン Base URL' },
  '主接口 API Key': { en: 'Primary API Key', ja: 'メイン API Key' },
  '连接并拉取模型': { en: 'Fetch Models', ja: '接続してモデル取得' },
  '主对话模型 (默认统管所有未单独指定的槽位)': {
    en: 'Primary Model (Default for All Unassigned Slots)',
    ja: 'メインモデル（未指定スロットをすべて統括）'
  },
  '测试主接口连通性': { en: 'Test Connection', ja: '接続テスト' },
  '可选：配置第二接口（跨平台混搭时使用，例如 DeepSeek + Gemini 原生）': {
    en: 'Optional: Secondary Provider (Mix Providers, e.g. DeepSeek + Gemini)',
    ja: '任意：サブ API 設定（複数プロバイダー併用時）'
  },
  '启用第二接口': { en: 'Enable Secondary Provider', ja: 'サブ API を有効化' },
  '连接获取模型': { en: 'Fetch Models', ja: 'モデル取得' },
  '语音朗读（TTS · 让红莉栖开口说话并驱动实时口型）': {
    en: 'Voice Synthesis (TTS · Authentic Voice & Real-Time Lip Sync)',
    ja: '音声合成（TTS · 紅莉栖のボイスとリアルタイム口パク）'
  },
  '离线测试桌面发声与口型': { en: 'Offline Lip-Sync Test', ja: 'オフライン発声・口パクテスト' },
  '语音听写与开口打断（STT · 外放抗干扰全双工）': {
    en: 'Speech Recognition & Barge-In (STT · Speaker AEC3 Full-Duplex)',
    ja: '音声認識と割り込み中断（STT · スピーカーAEC3全二重）'
  },
  '测试语音识别连通性': { en: 'Test STT Connection', ja: '音声認識の接続テスト' },
  '立即整理入库': { en: 'Archive Draft Now', ja: '今すぐ記憶へ整理' },
  '导出备份 JSON': { en: 'Export Backup JSON', ja: 'バックアップ書出' },
  '导入备份 JSON': { en: 'Import Backup JSON', ja: 'バックアップ読込' },
  '清空全部': { en: 'Clear All', ja: 'すべて消去' },
  '核心用户画像（Profile）': { en: 'Core User Profile', ja: 'ユーザープロフィール（Profile）' },
  '客观事实记忆（Facts · 重点纠偏区）': {
    en: 'Factual Memories (Facts · Editable)',
    ja: '事実メモリ（Facts · 訂正・調整）'
  },
  '近期情景经历（Episodes）': { en: 'Recent Episodes', ja: '最近のエピソード（Episodes）' },
  '+ 新增画像': { en: '+ Add Profile', ja: '+ プロフィール追加' },
  '+ 手动新增事实': { en: '+ Add Fact', ja: '+ 事実を追加' },
  '+ 手动新增经历': { en: '+ Add Episode', ja: '+ 出来事を追加' },
  '显示': { en: 'Show', ja: '表示' },
  '隐藏': { en: 'Hide', ja: '隠す' },
  '清空': { en: 'Clear', ja: 'クリア' },
  '取消': { en: 'Cancel', ja: 'キャンセル' },
  '确定': { en: 'Confirm', ja: '確定' }
};

export function applySettingsLocale(root: Document, locale: SupportedLocale): void {
  applyI18nToDom(root, locale);

  const candidates = root.querySelectorAll<HTMLElement>(
    '.section-title, .field-label, .secondary-summary, button, .switch-title, .checkbox-line > span'
  );
  candidates.forEach((el) => {
    if (el.hasAttribute('data-i18n')) return;
    if (el.children.length > 0) return;

    let orig = el.getAttribute('data-orig-zh');
    const currentText = (el.textContent || '').trim();
    if (!orig) {
      if (SETTINGS_PHRASE_MAP[currentText]) {
        orig = currentText;
        el.setAttribute('data-orig-zh', orig);
      } else {
        return;
      }
    }

    if (locale === 'zh-CN') {
      el.textContent = orig;
    } else {
      const entry = SETTINGS_PHRASE_MAP[orig];
      if (entry) {
        el.textContent = locale === 'ja' ? entry.ja : entry.en;
      }
    }
  });

  const crossTip = root.getElementById('stt-cross-locale-tip');
  if (crossTip) {
    crossTip.classList.toggle('hidden', locale === 'zh-CN');
  }
}
