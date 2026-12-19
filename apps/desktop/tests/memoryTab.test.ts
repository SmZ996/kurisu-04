import { describe, expect, it } from 'vitest';
import type {
  MemoryListView,
  MemoryMutatePayload,
  SettingsTabName
} from '../src/shared/ipc';
import {
  FACT_TOPIC_LABELS,
  filterMemoryView,
  formatDraftStatusText,
  formatRetentionPercent,
  formatUnixTimestamp,
  shouldShowWakeButton
} from '../src/renderer/settings/memoryTab';

describe('WP-4.4 Tab 4 Memory & Impression helpers and contracts', () => {
  const sampleView: Pick<MemoryListView, 'facts' | 'episodes' | 'profile'> = {
    facts: [
      {
        id: 1,
        content: '正在开发 Kurisu04 桌面助手项目',
        topic: 'project',
        strength: 1.0,
        retention: 0.92,
        frozen: false,
        reinforce_count: 3,
        created_ts: 1700000000,
        last_reinforced_ts: 1700050000,
        has_vector: true
      },
      {
        id: 2,
        content: '熬夜写代码时喜欢喝冰 Dr Pepper',
        topic: 'preference',
        strength: 0.4,
        retention: 0.08,
        frozen: true,
        reinforce_count: 1,
        created_ts: 1699000000,
        last_reinforced_ts: 1699000000,
        has_vector: false
      }
    ],
    episodes: [
      {
        id: 10,
        summary: '一起调试了 Electron 无边框透明窗口并成功消除白边',
        importance: 0.8,
        strength: 0.9,
        retention: 0.72,
        frozen: false,
        reinforce_count: 2,
        created_ts: 1700010000,
        last_reinforced_ts: 1700010000,
        has_vector: true
      }
    ],
    profile: [
      {
        key: '饮料偏好',
        value: 'Dr Pepper',
        evidence: '用户在对话中多次提到',
        source_episode_id: 10,
        updated_ts: 1700020000
      }
    ]
  };

  it('filters facts, episodes, and profile by Chinese/English keywords and topic labels', () => {
    const byDrPepper = filterMemoryView(sampleView, 'dr pepper');
    expect(byDrPepper.facts.map((f) => f.id)).toEqual([2]);
    expect(byDrPepper.episodes).toHaveLength(0);
    expect(byDrPepper.profile.map((p) => p.key)).toEqual(['饮料偏好']);

    const byTopicCn = filterMemoryView(sampleView, '项目进展');
    expect(byTopicCn.facts.map((f) => f.id)).toEqual([1]);

    const byEmpty = filterMemoryView(sampleView, '   ');
    expect(byEmpty.facts).toHaveLength(2);
    expect(byEmpty.episodes).toHaveLength(1);
    expect(byEmpty.profile).toHaveLength(1);
  });

  it('formats retention percent, wake-button visibility, draft status, and timestamps safely', () => {
    expect(formatRetentionPercent(0.924)).toBe(92);
    expect(formatRetentionPercent(1.35)).toBe(100);
    expect(formatRetentionPercent(-0.2)).toBe(0);

    expect(shouldShowWakeButton(false, 0.92)).toBe(false);
    expect(shouldShowWakeButton(false, 0.72)).toBe(true);
    expect(shouldShowWakeButton(true, 0.95)).toBe(true);

    expect(formatDraftStatusText(5, 12, 180)).toBe(
      '当前对话草稿：5 轮待归档（满 12 轮或静默 3 分钟自动入库）'
    );

    expect(formatUnixTimestamp(0)).toBe('未知时间');
    expect(formatUnixTimestamp(1700000000)).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    expect(Object.keys(FACT_TOPIC_LABELS)).toEqual([
      'project',
      'preference',
      'habit',
      'general'
    ]);
  });

  it('supports memory tab name and all 13 locked MemoryMutatePayload actions', () => {
    const tabs: SettingsTabName[] = ['persona', 'api', 'audio', 'memory'];
    expect(tabs).toContain('memory');

    const payloads: MemoryMutatePayload[] = [
      { action: 'archive_now' },
      { action: 'add_fact', content: '测试事实', topic: 'general' },
      { action: 'update_fact', id: 1, content: '修改事实', topic: 'project' },
      { action: 'wake_fact', id: 1 },
      { action: 'delete_fact', id: 1 },
      { action: 'add_episode', summary: '测试经历', importance: 0.7 },
      { action: 'update_episode', id: 10, summary: '修改经历', importance: 0.9 },
      { action: 'wake_episode', id: 10 },
      { action: 'delete_episode', id: 10 },
      {
        action: 'upsert_profile',
        key: '称呼',
        value: '助手',
        evidence: '用户手动设定',
        old_key: '旧称呼'
      },
      { action: 'delete_profile', key: '称呼' },
      { action: 'import_bundle', bundle: { facts: [], episodes: [], profile: [] }, merge: true },
      { action: 'clear_all' }
    ];

    expect(payloads).toHaveLength(13);
    expect(new Set(payloads.map((p) => p.action)).size).toBe(13);
  });
});
