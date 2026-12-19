import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  EXPRESSION_FILES,
  EXPRESSION_LIST,
  MOTION_FILES,
  MOTION_LIST
} from '../src/shared/protocol';
import {
  ThreeLayerAnimationMachine,
  parseMotion3,
  type Exp3Json,
  type Motion3Json
} from '../src/renderer/live2d/animationMachine';
import type { ParameterStore } from '../src/renderer/live2d/physics3';

const REPO_ROOT = path.resolve(__dirname, '../../..');
const MODEL_ROOT = path.resolve(REPO_ROOT, 'assets/model/Kurisu04');

class SimpleParamStore implements ParameterStore {
  private readonly values = new Map<string, number>();

  reset(): void {
    this.values.clear();
    this.values.set('ParamEyeLOpen', 1);
    this.values.set('ParamEyeROpen', 1);
  }

  getValue(id: string): number {
    return this.values.get(id) ?? 0;
  }

  setValue(id: string, value: number): void {
    this.values.set(id, value);
  }

  getMin(id: string): number {
    if (id.includes('Angle')) return -30;
    return -10;
  }

  getMax(id: string): number {
    if (id.includes('Angle')) return 30;
    return 10;
  }

  getDefault(id: string): number {
    return id === 'ParamEyeLOpen' || id === 'ParamEyeROpen' ? 1 : 0;
  }
}

describe('ThreeLayerAnimationMachine (Kurisu04 Assets)', () => {
  it('loads all 10 expressions & 26 motions with exact protocol_constants fade timings', () => {
    const machine = new ThreeLayerAnimationMachine();

    for (const exp of EXPRESSION_LIST) {
      const json = JSON.parse(
        fs.readFileSync(path.resolve(MODEL_ROOT, EXPRESSION_FILES[exp]), 'utf8')
      ) as Exp3Json;
      machine.registerExpression(exp, json);
    }

    for (const mot of MOTION_LIST) {
      const meta = MOTION_FILES[mot];
      const json = JSON.parse(
        fs.readFileSync(path.resolve(MODEL_ROOT, meta.file), 'utf8')
      ) as Motion3Json;
      const parsed = parseMotion3(mot, json);
      expect(parsed.fadeInTime).toBe(meta.fade_in_time);
      expect(parsed.fadeOutTime).toBe(meta.fade_out_time);
      machine.registerMotion(mot, json);
    }

    expect(machine.loadedExpressionCount).toBe(10);
    expect(machine.loadedMotionCount).toBe(26);

    const store = new SimpleParamStore();
    machine.setGazeTarget(0.8, -0.5);
    machine.setExpression('pleased');
    machine.playMotion('nod');

    // Step 0.4s at 60fps
    for (let i = 0; i < 24; i += 1) {
      machine.update(store, null, 1 / 60, () => store.reset());
    }

    // Gaze lookAt applied on Layer 0
    expect(store.getValue('ParamEyeBallX')).toBeGreaterThan(0.2);
    // Expression pleased applied on Layer 1 (ParamMouthForm ~ 0.83)
    expect(store.getValue('ParamMouthForm')).toBeGreaterThan(0.5);
    // Motion nod active on Layer 2
    expect(machine.activeMotion).toBe('nod');
  });
});
