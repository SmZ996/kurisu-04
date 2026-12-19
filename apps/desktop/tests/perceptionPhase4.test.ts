import fs from 'node:fs';
import path from 'node:path';
import Ajv2020 from 'ajv/dist/2020';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { buildSystemToggleMessage } from '../src/shared/protocol';
import {
  applyManualExitCompanion,
  applyManualWakeRestore,
  applyServerAssistantStatusToSlice,
  shouldEmitProactiveScreenToggle,
  type PerceptionStateSlice
} from '../src/shared/perceptionState';
import { ConfirmBar } from '../src/renderer/ui/confirmBar';
import { StreamingVoicePlayer, generateMockSpeechWav } from '../src/renderer/audio/voicePlayer';

const REPO_ROOT = path.resolve(__dirname, '../../..');
const SCHEMA_PATH = path.resolve(REPO_ROOT, 'shared/ws-protocol.schema.json');
const schema = JSON.parse(fs.readFileSync(SCHEMA_PATH, 'utf8'));
const ajv = new Ajv2020({ allErrors: true, strict: false });
const validate = ajv.compile(schema);

class FakeElement {
  className = '';
  textContent = '';
  type = '';
  checked = false;
  style: Record<string, string> = {};
  children: FakeElement[] = [];
  private classes = new Set<string>();
  private listeners = new Map<string, Array<() => void>>();

  classList = {
    add: (...names: string[]) => {
      for (const n of names) this.classes.add(n);
    },
    remove: (...names: string[]) => {
      for (const n of names) this.classes.delete(n);
    },
    contains: (name: string) => this.classes.has(name)
  };

  appendChild(child: FakeElement): FakeElement {
    this.children.push(child);
    return child;
  }

  addEventListener(event: string, cb: () => void): void {
    const arr = this.listeners.get(event) ?? [];
    arr.push(cb);
    this.listeners.set(event, arr);
  }

  click(): void {
    for (const cb of this.listeners.get('click') ?? []) cb();
  }

  getBoundingClientRect(): { left: number; right: number; top: number; bottom: number } {
    return { left: 0, right: 200, top: 0, bottom: 100 };
  }

  remove(): void {
    this.children = [];
  }
}

describe('WP-4.2 Frontend Perception, Companion/Hibernate State & F8/F9 Lifecycle', () => {
  afterEach(() => {
    vi.useRealTimers();
    delete (globalThis as Record<string, unknown>).document;
    delete (globalThis as Record<string, unknown>).window;
  });

  it('validates system.toggle(proactive_screen: true/false) against ws-protocol.schema.json (Ajv Draft 2020-12)', () => {
    const onMsg = buildSystemToggleMessage({ target: 'proactive_screen', value: true });
    const offMsg = buildSystemToggleMessage({ target: 'proactive_screen', value: false });

    expect(validate(onMsg), JSON.stringify(validate.errors)).toBe(true);
    expect(validate(offMsg), JSON.stringify(validate.errors)).toBe(true);

    // Reject non-boolean values
    const invalidStr = {
      type: 'system.toggle',
      payload: { target: 'proactive_screen', value: 'true' }
    };
    const invalidNull = {
      type: 'system.toggle',
      payload: { target: 'proactive_screen', value: null }
    };
    expect(validate(invalidStr)).toBe(false);
    expect(validate(invalidNull)).toBe(false);
  });

  it('transitions hibernated/companionMode cleanly without ever clobbering manual lockedClickThrough', () => {
    const initial: PerceptionStateSlice = {
      proactiveScreen: false,
      companionMode: false,
      companionClickThrough: false,
      hibernated: false,
      lockedClickThrough: true, // User manually enabled click-through lock
      lastChangeOrigin: 'init'
    };

    const inCompanion = applyServerAssistantStatusToSlice(initial, 'companion_game');
    expect(inCompanion.companionMode).toBe(true);
    expect(inCompanion.companionClickThrough).toBe(true);
    expect(inCompanion.hibernated).toBe(false);
    expect(inCompanion.lockedClickThrough).toBe(true);

    const exitedCompanion = applyManualExitCompanion(inCompanion);
    expect(exitedCompanion.companionMode).toBe(false);
    expect(exitedCompanion.companionClickThrough).toBe(false);
    expect(exitedCompanion.lockedClickThrough).toBe(true); // Manual lock preserved!

    const hibernated = applyServerAssistantStatusToSlice(exitedCompanion, 'hibernated');
    expect(hibernated.hibernated).toBe(true);
    expect(hibernated.companionMode).toBe(false);
    expect(hibernated.lockedClickThrough).toBe(true);

    const woken = applyManualWakeRestore(hibernated);
    expect(woken.hibernated).toBe(false);
    expect(woken.companionMode).toBe(false);
    expect(woken.companionClickThrough).toBe(false);
    expect(woken.lockedClickThrough).toBe(true); // Manual lock still preserved!
  });

  it('prevents server-originated echo loops on proactiveScreen toggle', () => {
    expect(
      shouldEmitProactiveScreenToggle(
        { proactiveScreen: false },
        { proactiveScreen: true, lastChangeOrigin: 'user' }
      )
    ).toBe(true);

    expect(
      shouldEmitProactiveScreenToggle(
        { proactiveScreen: false },
        { proactiveScreen: true, lastChangeOrigin: 'server' }
      )
    ).toBe(false);

    expect(
      shouldEmitProactiveScreenToggle(
        { proactiveScreen: true },
        { proactiveScreen: true, lastChangeOrigin: 'user' }
      )
    ).toBe(false);
  });

  it('registers F8/F9 confirm shortcuts only while ConfirmBar is visible and immediately releases on reply or timeout', () => {
    vi.useFakeTimers();

    const fakeDoc = {
      createElement: () => new FakeElement()
    };
    (globalThis as Record<string, unknown>).document = fakeDoc;
    (globalThis as Record<string, unknown>).window = globalThis;

    const container = new FakeElement();
    const shortcutEvents: Array<{ active: boolean; promptId?: string }> = [];
    const replies: Array<{ promptId: string; choice: string; remember: boolean }> = [];

    const bar = new ConfirmBar({
      container: container as unknown as HTMLElement,
      onReply: (promptId, choice, remember) => {
        replies.push({ promptId, choice, remember });
      },
      onShortcutsActiveChange: (active, promptId) => {
        shortcutEvents.push({ active, promptId });
      }
    });

    // 1. Show -> activates F8/F9; resolve via shortcut -> immediately releases F8/F9
    bar.show({
      prompt_id: 'p-game-1',
      app_name: 'ELDEN RING',
      text: '要一起玩吗？',
      yes_label: '[F8] 一起玩',
      no_label: '[F9] 先去休息',
      timeout_sec: 15,
      default_choice: 'no'
    });
    expect(bar.isVisible()).toBe(true);
    expect(shortcutEvents).toEqual([{ active: true, promptId: 'p-game-1' }]);

    bar.resolveFromShortcut('yes');
    expect(bar.isVisible()).toBe(false);
    expect(shortcutEvents).toEqual([
      { active: true, promptId: 'p-game-1' },
      { active: false, promptId: 'p-game-1' }
    ]);
    expect(replies).toEqual([{ promptId: 'p-game-1', choice: 'yes', remember: false }]);

    // 2. Show -> timeout expires -> auto-resolves default_choice & immediately releases F8/F9
    bar.show({
      prompt_id: 'p-game-2',
      app_name: 'Cyberpunk 2077',
      text: '要陪玩吗？',
      yes_label: '[F8] 一起玩',
      no_label: '[F9] 先去休息',
      timeout_sec: 2,
      default_choice: 'no'
    });
    expect(bar.isVisible()).toBe(true);
    vi.advanceTimersByTime(2200);
    expect(bar.isVisible()).toBe(false);
    expect(shortcutEvents[shortcutEvents.length - 1]).toEqual({
      active: false,
      promptId: 'p-game-2'
    });
    expect(replies[replies.length - 1]).toEqual({
      promptId: 'p-game-2',
      choice: 'no',
      remember: false
    });

    bar.dispose();
  });

  it('tracks active/pending farewell speech on StreamingVoicePlayer for graceful pre-hibernate drain', async () => {
    const presented: string[] = [];
    const player = new StreamingVoicePlayer({
      onChunkPresent: (c) => presented.push(c.textChunk ?? '')
    });
    expect(player.hasActiveOrPendingSpeech()).toBe(false);

    const wav = generateMockSpeechWav(0.25);
    player.enqueue({
      utteranceId: 'farewell-1',
      audioB64: wav.audioB64,
      audioMime: wav.audioMime,
      mouthEnvelope: wav.mouthEnvelope,
      textChunk: '了解，那我就先安静退下。',
      isFinal: true
    });
    // Headless Vitest has no window.AudioContext, so drainQueue synchronously presents once & settles cleanly
    await Promise.resolve();
    expect(presented).toEqual(['了解，那我就先安静退下。']);
    expect(player.hasActiveOrPendingSpeech()).toBe(false);
    player.dispose();
  });
});
