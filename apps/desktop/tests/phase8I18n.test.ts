import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  ALL_I18N_KEYS,
  getMessages,
  normalizeLocalePreference,
  resolveSystemLocale,
  t,
  type SupportedLocale
} from '../src/shared/i18n';
import {
  formatArtifactKindBadge,
  formatHistorySourceChip
} from '../src/renderer/notebook/notebookHelpers';
import {
  filterPresetsForTray,
  formatShortPersonaLabel,
  type TrayPersonaSummary
} from '../src/shared/ipc';

describe('Phase 8: Trilingual i18n dictionary & locale resolution', () => {
  it('resolves OS locale strings cleanly to zh-CN / ja / en', () => {
    expect(resolveSystemLocale('zh-CN')).toBe('zh-CN');
    expect(resolveSystemLocale('zh-TW')).toBe('zh-CN');
    expect(resolveSystemLocale('ja-JP')).toBe('ja');
    expect(resolveSystemLocale('ja')).toBe('ja');
    expect(resolveSystemLocale('en-US')).toBe('en');
    expect(resolveSystemLocale('de-DE')).toBe('en');
    expect(resolveSystemLocale('')).toBe('en');
    expect(resolveSystemLocale(undefined)).toBe('en');

    expect(normalizeLocalePreference('auto')).toBe('auto');
    expect(normalizeLocalePreference('zh-CN')).toBe('zh-CN');
    expect(normalizeLocalePreference('en')).toBe('en');
    expect(normalizeLocalePreference('ja')).toBe('ja');
    expect(normalizeLocalePreference('unknown')).toBe('auto');
  });

  it('guarantees 100% key parity and non-empty values across zh-CN, en, and ja', () => {
    const locales: SupportedLocale[] = ['zh-CN', 'en', 'ja'];
    expect(ALL_I18N_KEYS.length).toBeGreaterThan(80);

    for (const loc of locales) {
      const dict = getMessages(loc);
      expect(Object.keys(dict).sort()).toEqual([...ALL_I18N_KEYS].sort());
      for (const key of ALL_I18N_KEYS) {
        expect(typeof dict[key]).toBe('string');
        expect(dict[key].trim().length).toBeGreaterThan(0);
      }
    }
  });

  it('interpolates {param} placeholders cleanly in all three languages', () => {
    expect(t('zh-CN', 'nb.todo.count', { pending: 2, total: 5 })).toBe('2 项待办 / 共 5 项');
    expect(t('en', 'nb.todo.count', { pending: 2, total: 5 })).toBe('2 open / 5 total');
    expect(t('ja', 'nb.todo.count', { pending: 2, total: 5 })).toBe('未完了 2 件 / 全 5 件');

    expect(t('en', 'task.generatedPrefix', { kind: 'MCP Report', title: 'Vault Sync' })).toBe(
      'MCP Report ready: Vault Sync'
    );
    expect(t('ja', 'task.generatedPrefix', { kind: 'MCP レポート', title: 'ノート同期' })).toBe(
      'MCP レポートを作成：ノート同期'
    );
  });

  it('localizes notebook source chips and artifact badges across zh-CN / en / ja', () => {
    expect(formatHistorySourceChip('voice', 'zh-CN')).toEqual({ icon: '🎙️', label: '语音' });
    expect(formatHistorySourceChip('voice', 'en')).toEqual({ icon: '🎙️', label: 'Voice' });
    expect(formatHistorySourceChip('voice', 'ja')).toEqual({ icon: '🎙️', label: '音声' });

    expect(formatArtifactKindBadge('mcp_result', 'zh-CN')).toBe('MCP 报告');
    expect(formatArtifactKindBadge('mcp_result', 'en')).toBe('MCP Report');
    expect(formatArtifactKindBadge('mcp_result', 'ja')).toBe('MCP レポート');
  });
});

describe('Phase 8: Trilingual open-source README cross-links & attribution', () => {
  const repoRoot = path.resolve(__dirname, '../../..');

  it('verifies README.md (EN), README.zh-CN.md, and README.ja.md exist with cross-links and attribution', () => {
    const enDoc = fs.readFileSync(path.join(repoRoot, 'README.md'), 'utf8');
    const zhDoc = fs.readFileSync(path.join(repoRoot, 'README.zh-CN.md'), 'utf8');
    const jaDoc = fs.readFileSync(path.join(repoRoot, 'README.ja.md'), 'utf8');

    expect(enDoc.split('\n')[0]).toContain('./README.zh-CN.md');
    expect(enDoc.split('\n')[0]).toContain('./README.ja.md');
    expect(enDoc).toContain('@linaqruf_');
    expect(enDoc).toMatch(/v2\.[01]/u);

    expect(zhDoc.split('\n')[0]).toContain('./README.md');
    expect(zhDoc.split('\n')[0]).toContain('./README.ja.md');
    expect(zhDoc).toContain('@linaqruf_');
    expect(zhDoc).toMatch(/v2\.[01]/u);

    expect(jaDoc.split('\n')[0]).toContain('./README.md');
    expect(jaDoc.split('\n')[0]).toContain('./README.zh-CN.md');
    expect(jaDoc).toContain('@linaqruf_');
    expect(jaDoc).toMatch(/v2\.[01]/u);
  });

  it('validates 24 trilingual worldline presets and filters Tray submenu cleanly per locale', () => {
    const rawJson = JSON.parse(
      fs.readFileSync(path.join(repoRoot, 'config/persona.default.json'), 'utf8')
    ) as { active_preset_id: string; presets: TrayPersonaSummary[] };

    expect(rawJson.presets.length).toBe(24);
    const withCustom: TrayPersonaSummary[] = [
      ...rawJson.presets,
      { id: 'custom_my_kurisu', name: '我的私藏红莉栖', builtin: false, locale: 'zh-CN' }
    ];

    const zhTray = filterPresetsForTray(withCustom, 'zh-CN', 'kurisu_amadeus_ghost');
    expect(zhTray.builtinForLocale.length).toBe(8);
    expect(zhTray.builtinForLocale.map((p) => p.id)).toContain('kurisu_amadeus_default');
    expect(zhTray.builtinForLocale.map((p) => p.id)).toContain('kurisu_amadeus_ghost');
    expect(zhTray.builtinForLocale.map((p) => p.id)).toContain('kurisu_steins_gate');
    expect(zhTray.customPresets.map((p) => p.id)).toEqual(['custom_my_kurisu']);

    const enTray = filterPresetsForTray(withCustom, 'en', 'kurisu_steins_gate_en');
    expect(enTray.builtinForLocale.length).toBe(8);
    expect(enTray.builtinForLocale.every((p) => p.locale === 'en')).toBe(true);

    const jaTray = filterPresetsForTray(withCustom, 'ja', 'kurisu_at_channel_ja');
    expect(jaTray.builtinForLocale.length).toBe(8);
    expect(jaTray.builtinForLocale.every((p) => p.locale === 'ja')).toBe(true);

    expect(formatShortPersonaLabel('牧濑红莉栖 · Amadeus（电子幽灵）')).toBe('Amadeus（电子幽灵）');
    expect(formatShortPersonaLabel('Makise Kurisu · Steins;Gate 1.048596 (Beloved)')).toBe(
      'Steins;Gate 1.048596 …'
    );
  });
});
