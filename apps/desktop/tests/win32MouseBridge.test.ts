import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { Win32MouseBridge } from '../src/main/win32MouseBridge';

const REPO_ROOT = path.resolve(__dirname, '../../..');

describe('Win32MouseBridge', () => {
  it('stays inert when explicitly disabled (smoke/headless fallback)', async () => {
    const bridge = new Win32MouseBridge(REPO_ROOT, false);
    expect(bridge.isReady()).toBe(false);
    bridge.setTargetHwnd(0);
    bridge.syncIgnoreMouse(true);
    expect(await bridge.ping()).toBe(false);
    bridge.dispose();
    expect(bridge.isReady()).toBe(false);
  });

  it.skipIf(process.platform !== 'win32')(
    'completes READY handshake, responds to PING/PONG while polling GetAsyncKeyState, and disposes cleanly',
    async () => {
      let readyCallbackFired = false;
      const bridge = new Win32MouseBridge(REPO_ROOT, true, {
        onReady: () => {
          readyCallbackFired = true;
        }
      });
      try {
        const deadline = Date.now() + 2500;
        while (!bridge.isReady() && Date.now() < deadline) {
          await new Promise((r) => setTimeout(r, 20));
        }
        expect(bridge.isReady()).toBe(true);
        expect(readyCallbackFired).toBe(true);

        // Safe invalid HWND (0) and ignore sync must not crash background polling loop
        bridge.setTargetHwnd(0);
        bridge.syncIgnoreMouse(false);
        expect(await bridge.ping()).toBe(true);
      } finally {
        bridge.dispose();
        expect(bridge.isReady()).toBe(false);
      }
    }
  );
});
