/**
 * Pure state-transition helpers for Phase 4 passive/proactive perception,
 * companion_game mode, and hibernation wake/restore flows.
 *
 * Kept framework-agnostic so both Electron main/renderer and Vitest unit tests
 * share the exact same invariants (especially never clobbering manual lockedClickThrough).
 */

import type { DesktopStateSnapshot } from './ipc';
import type { AssistantStatus } from './protocol';

export type PerceptionStateSlice = Pick<
  DesktopStateSnapshot,
  | 'proactiveScreen'
  | 'companionMode'
  | 'companionClickThrough'
  | 'hibernated'
  | 'lockedClickThrough'
  | 'lastChangeOrigin'
>;

export function applyServerAssistantStatusToSlice(
  current: PerceptionStateSlice,
  status: AssistantStatus
): PerceptionStateSlice {
  if (status === 'companion_game') {
    return {
      ...current,
      hibernated: false,
      companionMode: true,
      companionClickThrough: true,
      lastChangeOrigin: 'server'
    };
  }
  if (status === 'hibernated') {
    return {
      ...current,
      hibernated: true,
      companionMode: false,
      companionClickThrough: false,
      lastChangeOrigin: 'server'
    };
  }
  if (status === 'idle') {
    return {
      ...current,
      hibernated: false,
      companionMode: false,
      companionClickThrough: false,
      lastChangeOrigin: 'server'
    };
  }
  return {
    ...current,
    hibernated: false,
    lastChangeOrigin: 'server'
  };
}

/**
 * Manual wake from hibernation (Ctrl+Alt+K / Tray double-click / Tray menu).
 * Restores visibility and clears companion click-through while preserving user's manual lockedClickThrough.
 */
export function applyManualWakeRestore(current: PerceptionStateSlice): PerceptionStateSlice {
  return {
    ...current,
    hibernated: false,
    companionMode: false,
    companionClickThrough: false,
    lastChangeOrigin: 'user'
  };
}

/**
 * Manual exit from game companion mode via Tray menu.
 * Clears companion click-through while strictly preserving user's manual lockedClickThrough.
 */
export function applyManualExitCompanion(current: PerceptionStateSlice): PerceptionStateSlice {
  return {
    ...current,
    companionMode: false,
    companionClickThrough: false,
    lastChangeOrigin: 'user'
  };
}

/**
 * Guard against server-originated echo loops: only user-initiated changes emit WS system.toggle.
 */
export function shouldEmitProactiveScreenToggle(
  prev: Pick<DesktopStateSnapshot, 'proactiveScreen'>,
  next: Pick<DesktopStateSnapshot, 'proactiveScreen' | 'lastChangeOrigin'>
): boolean {
  return next.lastChangeOrigin === 'user' && prev.proactiveScreen !== next.proactiveScreen;
}
