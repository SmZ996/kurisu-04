/**
 * Three-Layer Live2D Animation State Machine for Kurisu 04:
 *   Layer 0 (Base): Idle/Breathe loop + Auto EyeBlink + Global Gaze LookAt + Physics
 *   Layer 1 (Expression): 10 .exp3.json expressions with smooth FadeIn / FadeOut blending
 *   Layer 2 (Action): 26 .motion3.json motions with exact protocol_constants fade_in_time / fade_out_time
 */

import {
  MOTION_FILES,
  type ExpressionName,
  type MotionName
} from '../../shared/protocol';
import type { ParameterStore } from './physics3';

export interface Exp3Json {
  Type: string;
  FadeInTime?: number;
  FadeOutTime?: number;
  Parameters: Array<{
    Id: string;
    Value: number;
    Blend?: 'Add' | 'Multiply' | 'Overwrite';
  }>;
}

export interface Motion3Curve {
  Target: 'Parameter' | 'PartOpacity' | 'Model';
  Id: string;
  FadeInTime?: number;
  FadeOutTime?: number;
  Segments: number[];
}

export interface Motion3Json {
  Version: number;
  Meta: {
    Duration: number;
    Fps: number;
    Loop?: boolean;
    FadeInTime?: number;
    FadeOutTime?: number;
  };
  Curves: Motion3Curve[];
}

export interface PartOpacityStore {
  getPartOpacity(id: string): number;
  setPartOpacity(id: string, opacity: number): void;
}

interface ParsedSegment {
  t0: number;
  v0: number;
  t1: number;
  v1: number;
  kind: 0 | 1 | 2 | 3; // 0=Linear, 1=Bezier, 2=Stepped, 3=InverseStepped
  cx1?: number;
  cy1?: number;
  cx2?: number;
  cy2?: number;
}

interface ParsedCurve {
  target: 'Parameter' | 'PartOpacity' | 'Model';
  id: string;
  fadeInTime?: number;
  fadeOutTime?: number;
  segments: ParsedSegment[];
}

export interface ParsedMotion {
  name: MotionName;
  duration: number;
  loop: boolean;
  fadeInTime: number;
  fadeOutTime: number;
  curves: ParsedCurve[];
}

interface ActiveExpressionEntry {
  name: ExpressionName;
  data: Exp3Json;
  fadeInTime: number;
  fadeOutTime: number;
  elapsed: number;
  fadeOutElapsed: number;
  fadingOut: boolean;
  weight: number;
}

interface ActiveMotionEntry {
  motion: ParsedMotion;
  elapsed: number;
  fadeInTime: number;
  fadeOutTime: number;
  interruptedAt: number | null;
  weight: number;
  finished: boolean;
}

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

function easeSine(t: number): number {
  const c = clamp(t, 0, 1);
  return 0.5 - 0.5 * Math.cos(c * Math.PI);
}

export function parseMotion3(name: MotionName, json: Motion3Json): ParsedMotion {
  const meta = MOTION_FILES[name];
  const fadeInTime = meta ? meta.fade_in_time : (json.Meta.FadeInTime ?? 0.14);
  const fadeOutTime = meta ? meta.fade_out_time : (json.Meta.FadeOutTime ?? 0.23);

  const curves: ParsedCurve[] = json.Curves.map((curve) => {
    const segs = curve.Segments;
    const parsed: ParsedSegment[] = [];
    if (segs.length >= 2) {
      let idx = 0;
      let t0 = segs[idx++];
      let v0 = segs[idx++];
      while (idx < segs.length) {
        const kind = segs[idx++] as 0 | 1 | 2 | 3;
        if (kind === 0 || kind === 2 || kind === 3) {
          if (idx + 1 >= segs.length) break;
          const t1 = segs[idx++];
          const v1 = segs[idx++];
          parsed.push({ t0, v0, t1, v1, kind });
          t0 = t1;
          v0 = v1;
        } else if (kind === 1) {
          if (idx + 5 >= segs.length) break;
          const cx1 = segs[idx++];
          const cy1 = segs[idx++];
          const cx2 = segs[idx++];
          const cy2 = segs[idx++];
          const t1 = segs[idx++];
          const v1 = segs[idx++];
          parsed.push({ t0, v0, t1, v1, kind, cx1, cy1, cx2, cy2 });
          t0 = t1;
          v0 = v1;
        } else {
          break;
        }
      }
    }
    return {
      target: curve.Target,
      id: curve.Id,
      fadeInTime: curve.FadeInTime,
      fadeOutTime: curve.FadeOutTime,
      segments: parsed
    };
  });

  return {
    name,
    duration: Math.max(0.05, json.Meta.Duration || 1.0),
    loop: Boolean(json.Meta.Loop) || name === 'Breathe',
    fadeInTime,
    fadeOutTime,
    curves
  };
}

export function evaluateCurve(curve: ParsedCurve, time: number): number | null {
  const segs = curve.segments;
  if (segs.length === 0) return null;
  if (time <= segs[0].t0) return segs[0].v0;
  const last = segs[segs.length - 1];
  if (time >= last.t1) return last.v1;

  // Binary search for segment containing `time`
  let lo = 0;
  let hi = segs.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const s = segs[mid];
    if (time < s.t0) {
      hi = mid - 1;
    } else if (time > s.t1) {
      lo = mid + 1;
    } else {
      const span = s.t1 - s.t0;
      const u = span > 1e-6 ? clamp((time - s.t0) / span, 0, 1) : 1;
      if (s.kind === 0) {
        return s.v0 + (s.v1 - s.v0) * u;
      }
      if (s.kind === 2) {
        return s.v0;
      }
      if (s.kind === 3) {
        return s.v1;
      }
      // Cubic Bezier (restricted: uniform parameterization in u)
      const inv = 1 - u;
      const cy1 = s.cy1 ?? s.v0;
      const cy2 = s.cy2 ?? s.v1;
      return (
        inv * inv * inv * s.v0 +
        3 * inv * inv * u * cy1 +
        3 * inv * u * u * cy2 +
        u * u * u * s.v1
      );
    }
  }
  return last.v1;
}

export class ThreeLayerAnimationMachine {
  private readonly expressions = new Map<ExpressionName, Exp3Json>();
  private readonly motions = new Map<MotionName, ParsedMotion>();

  // Layer 0 state: Idle/Breathe + Auto Blink + Gaze LookAt
  private idleMotion: ParsedMotion | null = null;
  private idleElapsed = 0;
  private breathClock = 0;

  private blinkTimer = 2.8;
  private blinkPhase: 'open' | 'closing' | 'closed' | 'opening' = 'open';
  private blinkPhaseElapsed = 0;
  private blinkOpenness = 1.0;

  private targetGazeX = 0;
  private targetGazeY = 0;
  private currentGazeX = 0;
  private currentGazeY = 0;

  // Layer 1 state: Expression stack (active + fading out)
  private expressionStack: ActiveExpressionEntry[] = [];
  private currentExpressionName: ExpressionName | null = null;

  // Layer 2 state: Action motion stack (active + interrupted fading out)
  private motionStack: ActiveMotionEntry[] = [];
  private currentMotionName: MotionName | null = null;

  // LipSync override (Phase 3 ready)
  private mouthOpenY = 0;
  private mouthSyncActive = false;

  registerExpression(name: ExpressionName, json: Exp3Json): void {
    this.expressions.set(name, json);
  }

  registerMotion(name: MotionName, json: Motion3Json): void {
    const parsed = parseMotion3(name, json);
    this.motions.set(name, parsed);
    if (name === 'Breathe') {
      this.idleMotion = parsed;
    }
  }

  get loadedExpressionCount(): number {
    return this.expressions.size;
  }

  get loadedMotionCount(): number {
    return this.motions.size;
  }

  get activeExpression(): ExpressionName | null {
    return this.currentExpressionName;
  }

  get activeMotion(): MotionName | null {
    return this.currentMotionName;
  }

  setGazeTarget(normX: number, normY: number): void {
    this.targetGazeX = clamp(normX, -1, 1);
    this.targetGazeY = clamp(normY, -1, 1);
  }

  setMouthOpenY(value: number, active: boolean): void {
    this.mouthOpenY = clamp(value, 0, 1);
    this.mouthSyncActive = active;
  }

  setExpression(name: ExpressionName): boolean {
    const data = this.expressions.get(name);
    if (!data) return false;

    for (const entry of this.expressionStack) {
      if (!entry.fadingOut) {
        entry.fadingOut = true;
        entry.fadeOutElapsed = 0;
      }
    }

    this.expressionStack.push({
      name,
      data,
      fadeInTime: Math.max(0.05, data.FadeInTime ?? 0.25),
      fadeOutTime: Math.max(0.05, data.FadeOutTime ?? 0.35),
      elapsed: 0,
      fadeOutElapsed: 0,
      fadingOut: false,
      weight: 0
    });
    this.currentExpressionName = name;
    return true;
  }

  clearExpression(): void {
    for (const entry of this.expressionStack) {
      if (!entry.fadingOut) {
        entry.fadingOut = true;
        entry.fadeOutElapsed = 0;
      }
    }
    this.currentExpressionName = null;
  }

  playMotion(name: MotionName): boolean {
    const motion = this.motions.get(name);
    if (!motion) return false;

    // Breathe belongs to Layer 0 idle loop; still allow explicit trigger as a gentle reset
    if (name === 'Breathe') {
      this.idleMotion = motion;
      this.idleElapsed = 0;
      return true;
    }

    // Smoothly interrupt any currently playing action motion using its fade_out_time
    for (const entry of this.motionStack) {
      if (entry.interruptedAt === null) {
        entry.interruptedAt = entry.elapsed;
      }
    }

    this.motionStack.push({
      motion,
      elapsed: 0,
      fadeInTime: motion.fadeInTime,
      fadeOutTime: motion.fadeOutTime,
      interruptedAt: null,
      weight: 0,
      finished: false
    });
    this.currentMotionName = name;
    return true;
  }

  /**
   * Updates all three layers in order onto the model parameter store.
   * Caller should invoke Physics3Engine.evaluate() right after this, then model.update().
   */
  update(
    params: ParameterStore,
    parts: PartOpacityStore | null,
    deltaTimeSeconds: number,
    resetToDefaults: () => void
  ): void {
    const dt = clamp(Number.isFinite(deltaTimeSeconds) ? deltaTimeSeconds : 0, 0, 0.1);

    // 0. Start each frame from model default parameter pose
    resetToDefaults();

    // 1. Layer 0: Base Idle (Breathe) + Procedural Breath + Gaze LookAt
    this.updateLayer0Base(params, parts, dt);

    // 2. Layer 2: Action Motions (with exact fade_in_time / fade_out_time)
    this.updateLayer2Motions(params, parts, dt);

    // 3. Layer 1: Expressions (Add / Multiply / Overwrite blended smoothly)
    this.updateLayer1Expressions(params, dt);

    // 4. Auto EyeBlink (multiplicative so smile/wink expressions remain intact)
    this.updateEyeBlink(params, dt);

    // 5. LipSync override (Phase 3 ready)
    if (this.mouthSyncActive) {
      params.setValue('ParamMouthOpenY', this.mouthOpenY);
    }
  }

  private updateLayer0Base(
    params: ParameterStore,
    parts: PartOpacityStore | null,
    dt: number
  ): void {
    this.breathClock += dt;

    if (this.idleMotion) {
      this.idleElapsed = (this.idleElapsed + dt) % this.idleMotion.duration;
      this.applyMotionCurves(this.idleMotion, this.idleElapsed, 1.0, params, parts);
    }

    // Gentle fallback breathing curve on ParamBreath
    const breathWave = 0.5 + 0.5 * Math.sin((this.breathClock * 2 * Math.PI) / 3.4);
    const currentBreath = params.getValue('ParamBreath');
    params.setValue('ParamBreath', clamp(currentBreath * 0.4 + breathWave * 0.6, 0, 1));

    // Smoothly damp global cursor gaze toward target
    const smooth = 1 - Math.exp(-dt * 8.0);
    this.currentGazeX += (this.targetGazeX - this.currentGazeX) * smooth;
    this.currentGazeY += (this.targetGazeY - this.currentGazeY) * smooth;

    this.addParameter(params, 'ParamAngleX', this.currentGazeX * 18.0);
    this.addParameter(params, 'ParamAngleY', this.currentGazeY * 14.0);
    this.addParameter(params, 'ParamAngleZ', this.currentGazeX * this.currentGazeY * -6.0);
    this.addParameter(params, 'ParamBodyAngleX', this.currentGazeX * 5.0);
    this.addParameter(params, 'ParamEyeBallX', this.currentGazeX * 0.85);
    this.addParameter(params, 'ParamEyeBallY', this.currentGazeY * 0.75);
  }

  private updateLayer1Expressions(params: ParameterStore, dt: number): void {
    for (const entry of this.expressionStack) {
      entry.elapsed += dt;
      const inW = entry.fadeInTime > 0 ? easeSine(entry.elapsed / entry.fadeInTime) : 1;
      if (entry.fadingOut) {
        entry.fadeOutElapsed += dt;
        const outW =
          entry.fadeOutTime > 0 ? 1 - easeSine(entry.fadeOutElapsed / entry.fadeOutTime) : 0;
        entry.weight = inW * outW;
      } else {
        entry.weight = inW;
      }

      if (entry.weight <= 0.0001) continue;

      for (const p of entry.data.Parameters) {
        const cur = params.getValue(p.Id);
        const blend = p.Blend ?? 'Add';
        let next = cur;
        if (blend === 'Add') {
          next = cur + p.Value * entry.weight;
        } else if (blend === 'Multiply') {
          next = cur * (1 + (p.Value - 1) * entry.weight);
        } else {
          // Overwrite blended by weight
          next = cur * (1 - entry.weight) + p.Value * entry.weight;
        }
        params.setValue(p.Id, clamp(next, params.getMin(p.Id), params.getMax(p.Id)));
      }
    }

    this.expressionStack = this.expressionStack.filter(
      (entry) => !(entry.fadingOut && entry.fadeOutElapsed >= entry.fadeOutTime)
    );
  }

  private updateLayer2Motions(
    params: ParameterStore,
    parts: PartOpacityStore | null,
    dt: number
  ): void {
    for (const entry of this.motionStack) {
      entry.elapsed += dt;
      const { motion } = entry;
      const inW = entry.fadeInTime > 0 ? easeSine(entry.elapsed / entry.fadeInTime) : 1;

      let outW = 1;
      if (entry.interruptedAt !== null) {
        const sinceInterrupt = entry.elapsed - entry.interruptedAt;
        outW =
          entry.fadeOutTime > 0 ? 1 - easeSine(sinceInterrupt / entry.fadeOutTime) : 0;
        if (sinceInterrupt >= entry.fadeOutTime) {
          entry.finished = true;
        }
      } else if (!motion.loop) {
        const remaining = motion.duration - entry.elapsed;
        if (remaining <= 0) {
          outW = 0;
          entry.finished = true;
        } else if (entry.fadeOutTime > 0 && remaining < entry.fadeOutTime) {
          outW = easeSine(remaining / entry.fadeOutTime);
        }
      }

      entry.weight = clamp(inW * outW, 0, 1);
      if (entry.weight > 0.0001) {
        const sampleTime = motion.loop
          ? entry.elapsed % motion.duration
          : Math.min(entry.elapsed, motion.duration);
        this.applyMotionCurves(motion, sampleTime, entry.weight, params, parts);
      }
    }

    this.motionStack = this.motionStack.filter((e) => !e.finished);
    const active = this.motionStack.find((e) => e.interruptedAt === null);
    this.currentMotionName = active ? active.motion.name : null;
  }

  private applyMotionCurves(
    motion: ParsedMotion,
    time: number,
    weight: number,
    params: ParameterStore,
    parts: PartOpacityStore | null
  ): void {
    for (const curve of motion.curves) {
      const val = evaluateCurve(curve, time);
      if (val === null) continue;

      if (curve.target === 'Parameter') {
        const cur = params.getValue(curve.id);
        const blended = cur * (1 - weight) + val * weight;
        params.setValue(curve.id, clamp(blended, params.getMin(curve.id), params.getMax(curve.id)));
      } else if (curve.target === 'PartOpacity' && parts) {
        const cur = parts.getPartOpacity(curve.id);
        parts.setPartOpacity(curve.id, clamp(cur * (1 - weight) + val * weight, 0, 1));
      }
    }
  }

  private updateEyeBlink(params: ParameterStore, dt: number): void {
    const closingDur = 0.08;
    const closedDur = 0.045;
    const openingDur = 0.13;

    if (this.blinkPhase === 'open') {
      this.blinkTimer -= dt;
      this.blinkOpenness = 1.0;
      if (this.blinkTimer <= 0) {
        this.blinkPhase = 'closing';
        this.blinkPhaseElapsed = 0;
      }
    } else if (this.blinkPhase === 'closing') {
      this.blinkPhaseElapsed += dt;
      this.blinkOpenness = 1 - easeSine(this.blinkPhaseElapsed / closingDur);
      if (this.blinkPhaseElapsed >= closingDur) {
        this.blinkPhase = 'closed';
        this.blinkPhaseElapsed = 0;
        this.blinkOpenness = 0;
      }
    } else if (this.blinkPhase === 'closed') {
      this.blinkPhaseElapsed += dt;
      this.blinkOpenness = 0;
      if (this.blinkPhaseElapsed >= closedDur) {
        this.blinkPhase = 'opening';
        this.blinkPhaseElapsed = 0;
      }
    } else if (this.blinkPhase === 'opening') {
      this.blinkPhaseElapsed += dt;
      this.blinkOpenness = easeSine(this.blinkPhaseElapsed / openingDur);
      if (this.blinkPhaseElapsed >= openingDur) {
        this.blinkPhase = 'open';
        this.blinkPhaseElapsed = 0;
        this.blinkOpenness = 1.0;
        this.blinkTimer = 2.4 + Math.random() * 3.6;
      }
    }

    if (this.blinkOpenness < 0.999) {
      const l = params.getValue('ParamEyeLOpen');
      const r = params.getValue('ParamEyeROpen');
      params.setValue('ParamEyeLOpen', l * this.blinkOpenness);
      params.setValue('ParamEyeROpen', r * this.blinkOpenness);
    }
  }

  private addParameter(params: ParameterStore, id: string, delta: number): void {
    const cur = params.getValue(id);
    params.setValue(id, clamp(cur + delta, params.getMin(id), params.getMax(id)));
  }
}
