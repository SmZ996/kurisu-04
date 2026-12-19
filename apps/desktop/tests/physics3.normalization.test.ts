import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  Physics3Engine,
  type ParameterStore,
  type Physics3Json
} from '../src/renderer/live2d/physics3';

const REPO_ROOT = path.resolve(__dirname, '../../..');
const PHYSICS_PATH = path.resolve(REPO_ROOT, 'assets/model/Kurisu04/Kurisu04.physics3.json');

class MockParameterStore implements ParameterStore {
  private readonly values = new Map<string, number>();

  getValue(id: string): number {
    return this.values.get(id) ?? 0;
  }

  setValue(id: string, value: number): void {
    this.values.set(id, value);
  }

  getMin(id: string): number {
    return id.includes('Angle') ? -30 : -10;
  }

  getMax(id: string): number {
    return id.includes('Angle') ? 30 : 10;
  }

  getDefault(): number {
    return 0;
  }
}

describe('Physics3Engine 30/60fps Normalization (Kurisu04.physics3.json)', () => {
  const physicsJson = JSON.parse(fs.readFileSync(PHYSICS_PATH, 'utf8')) as Physics3Json;

  it('loads all 15 physics chains with 30fps baseline', () => {
    const engine = new Physics3Engine(physicsJson);
    expect(engine.baseFps).toBe(30);
    expect(engine.chainCount).toBe(15);
  });

  it('produces identical hair/cloth physics outputs at 30fps and 60fps over 1.0s', () => {
    const engine30 = new Physics3Engine(physicsJson);
    const engine60 = new Physics3Engine(physicsJson);
    const store30 = new MockParameterStore();
    const store60 = new MockParameterStore();

    const outputIds = physicsJson.PhysicsSettings.flatMap((s) =>
      s.Output.map((o) => o.Destination.Id)
    );

    // Drive both engines with the exact same piecewise-constant 30Hz input signal for 1.0 second
    for (let tick30 = 0; tick30 < 30; tick30 += 1) {
      const t = tick30 / 30;
      const angleX = Math.sin(t * Math.PI * 2) * 24;
      const angleY = Math.cos(t * Math.PI * 2) * 12;

      store30.setValue('ParamAngleX', angleX);
      store30.setValue('ParamAngleY', angleY);
      engine30.evaluate(store30, 1 / 30);

      // Two 60fps frames per single 30fps interval
      store60.setValue('ParamAngleX', angleX);
      store60.setValue('ParamAngleY', angleY);
      engine60.evaluate(store60, 1 / 60);
      engine60.evaluate(store60, 1 / 60);
    }

    let maxDiff = 0;
    let nonZeroOutputs = 0;
    for (const id of outputIds) {
      const v30 = store30.getValue(id);
      const v60 = store60.getValue(id);
      if (Math.abs(v30) > 1e-4) nonZeroOutputs += 1;
      maxDiff = Math.max(maxDiff, Math.abs(v30 - v60));
    }

    expect(nonZeroOutputs).toBeGreaterThan(0);
    expect(maxDiff).toBeLessThan(1e-4);
  });
});
