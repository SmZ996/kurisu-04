/**
 * Cubism 3/4/5 Physics3 engine with fixed-timestep (30Hz) accumulator normalization.
 *
 * Guarantees identical hair/clothing physics behavior at 30fps, 60fps, or any arbitrary
 * render refresh rate, preventing 2x speed jitter at 60fps.
 */

export interface Physics3Json {
  Version: number;
  Meta: {
    PhysicsSettingCount: number;
    TotalInputCount: number;
    TotalOutputCount: number;
    VertexCount: number;
    Fps?: number;
    EffectiveForces: {
      Gravity: { X: number; Y: number };
      Wind: { X: number; Y: number };
    };
  };
  PhysicsSettings: PhysicsSettingJson[];
}

export interface PhysicsSettingJson {
  Id: string;
  Input: Array<{
    Source: { Target: string; Id: string };
    Weight: number;
    Type: 'X' | 'Y' | 'Angle';
    Reflect: boolean;
  }>;
  Output: Array<{
    Destination: { Target: string; Id: string };
    VertexIndex: number;
    TranslationScale?: { X: number; Y: number };
    AngleScale?: number;
    Scale: number;
    Weight: number;
    Type: 'X' | 'Y' | 'Angle';
    Reflect: boolean;
  }>;
  Vertices: Array<{
    Position: { X: number; Y: number };
    Mobility: number;
    Delay: number;
    Acceleration: number;
    Radius: number;
  }>;
  Normalization: {
    Position: { Minimum: number; Default: number; Maximum: number };
    Angle: { Minimum: number; Default: number; Maximum: number };
  };
}

export interface ParameterStore {
  getValue(id: string): number;
  setValue(id: string, value: number): void;
  getMin(id: string): number;
  getMax(id: string): number;
  getDefault(id: string): number;
}

interface Vec2 {
  x: number;
  y: number;
}

interface ParticleState {
  initialPosition: Vec2;
  mobility: number;
  delay: number;
  acceleration: number;
  radius: number;
  position: Vec2;
  lastPosition: Vec2;
  lastGravity: Vec2;
  force: Vec2;
  velocity: Vec2;
}

interface RigRuntime {
  setting: PhysicsSettingJson;
  particles: ParticleState[];
  lastOutputValues: number[];
  prevOutputValues: number[];
}

const AIR_RESISTANCE = 5.0;
const MAX_ACCUMULATED_SECONDS = 0.25;

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

function degToRad(deg: number): number {
  return (deg * Math.PI) / 180;
}

function radToDeg(rad: number): number {
  return (rad * 180) / Math.PI;
}

function vecLength(v: Vec2): number {
  return Math.hypot(v.x, v.y);
}

function normalizeVec(v: Vec2): Vec2 {
  const len = Math.hypot(v.x, v.y);
  if (len <= 1e-6) return { x: 0, y: 0 };
  return { x: v.x / len, y: v.y / len };
}

function directionToRadian(from: Vec2, to: Vec2): number {
  const q1 = Math.atan2(to.y, to.x);
  const q2 = Math.atan2(from.y, from.x);
  let ret = q1 - q2;
  while (ret < -Math.PI) ret += Math.PI * 2;
  while (ret > Math.PI) ret -= Math.PI * 2;
  return ret;
}

function normalizeParameterValue(
  value: number,
  minValue: number,
  maxValue: number,
  defaultValue: number,
  normMin: number,
  normMax: number,
  normDefault: number,
  isInverted: boolean
): number {
  const maxV = Math.max(minValue, maxValue);
  const minV = Math.min(minValue, maxValue);
  const clamped = clamp(value, minV, maxV);
  const offset = clamped - defaultValue;
  let result = normDefault;

  if (offset > 0) {
    const denom = maxV - defaultValue;
    if (Math.abs(denom) > 1e-6) {
      result = normDefault + (offset / denom) * (normMax - normDefault);
    }
  } else if (offset < 0) {
    const denom = defaultValue - minV;
    if (Math.abs(denom) > 1e-6) {
      result = normDefault + (offset / denom) * (normDefault - normMin);
    }
  }

  return isInverted ? -result : result;
}

export class Physics3Engine {
  readonly baseFps: number;
  readonly fixedStep: number;
  readonly chainCount: number;

  private readonly gravity: Vec2;
  private readonly wind: Vec2;
  private readonly rigs: RigRuntime[];
  private accumulator = 0;

  constructor(data: Physics3Json) {
    this.baseFps = data.Meta.Fps && data.Meta.Fps > 0 ? data.Meta.Fps : 30;
    this.fixedStep = 1 / this.baseFps;
    this.gravity = {
      x: data.Meta.EffectiveForces?.Gravity?.X ?? 0,
      y: data.Meta.EffectiveForces?.Gravity?.Y ?? -1
    };
    this.wind = {
      x: data.Meta.EffectiveForces?.Wind?.X ?? 0,
      y: data.Meta.EffectiveForces?.Wind?.Y ?? 0
    };

    this.rigs = data.PhysicsSettings.map((setting) => {
      const particles: ParticleState[] = setting.Vertices.map((v) => ({
        initialPosition: { x: v.Position.X, y: v.Position.Y },
        mobility: v.Mobility,
        delay: v.Delay,
        acceleration: v.Acceleration,
        radius: v.Radius,
        position: { x: v.Position.X, y: v.Position.Y },
        lastPosition: { x: v.Position.X, y: v.Position.Y },
        lastGravity: { x: 0, y: 1 },
        force: { x: 0, y: 0 },
        velocity: { x: 0, y: 0 }
      }));

      // Initialize chained positions along initial gravity direction
      for (let i = 1; i < particles.length; i += 1) {
        particles[i].position = {
          x: particles[i - 1].position.x,
          y: particles[i - 1].position.y + particles[i].radius
        };
        particles[i].lastPosition = { ...particles[i].position };
      }

      return {
        setting,
        particles,
        lastOutputValues: new Array<number>(setting.Output.length).fill(0),
        prevOutputValues: new Array<number>(setting.Output.length).fill(0)
      };
    });

    this.chainCount = this.rigs.length;
  }

  reset(): void {
    this.accumulator = 0;
    for (const rig of this.rigs) {
      for (let i = 0; i < rig.particles.length; i += 1) {
        const p = rig.particles[i];
        p.position = { ...p.initialPosition };
        if (i > 0) {
          p.position.x = rig.particles[i - 1].position.x;
          p.position.y = rig.particles[i - 1].position.y + p.radius;
        }
        p.lastPosition = { ...p.position };
        p.lastGravity = { x: 0, y: 1 };
        p.force = { x: 0, y: 0 };
        p.velocity = { x: 0, y: 0 };
      }
      rig.lastOutputValues.fill(0);
      rig.prevOutputValues.fill(0);
    }
  }

  /**
   * Advances physics with a fixed 30Hz step accumulator so 30fps and 60fps
   * produce consistent, non-jittering trajectories.
   */
  evaluate(store: ParameterStore, deltaTimeSeconds: number): void {
    if (!Number.isFinite(deltaTimeSeconds) || deltaTimeSeconds <= 0) {
      return;
    }

    this.accumulator = Math.min(this.accumulator + deltaTimeSeconds, MAX_ACCUMULATED_SECONDS);

    let stepped = false;
    while (this.accumulator + 1e-9 >= this.fixedStep) {
      this.stepFixed(store, this.fixedStep);
      this.accumulator = Math.max(0, this.accumulator - this.fixedStep);
      stepped = true;
    }

    const alpha = clamp(this.accumulator / this.fixedStep, 0, 1);
    this.applyOutputs(store, stepped ? alpha : alpha);
  }

  private stepFixed(store: ParameterStore, dt: number): void {
    const totalGravity = normalizeVec({
      x: this.gravity.x,
      y: -this.gravity.y
    });

    for (const rig of this.rigs) {
      const { setting, particles } = rig;
      if (particles.length < 2) continue;

      for (let i = 0; i < rig.lastOutputValues.length; i += 1) {
        rig.prevOutputValues[i] = rig.lastOutputValues[i];
      }

      let totalTranslationX = 0;
      let totalTranslationY = 0;
      let totalAngle = 0;

      const normPos = setting.Normalization.Position;
      const normAng = setting.Normalization.Angle;

      for (const input of setting.Input) {
        const paramId = input.Source.Id;
        const val = store.getValue(paramId);
        const min = store.getMin(paramId);
        const max = store.getMax(paramId);
        const def = store.getDefault(paramId);
        const weight = input.Weight / 100.0;

        if (input.Type === 'X') {
          totalTranslationX +=
            normalizeParameterValue(
              val,
              min,
              max,
              def,
              normPos.Minimum,
              normPos.Maximum,
              normPos.Default,
              input.Reflect
            ) * weight;
        } else if (input.Type === 'Y') {
          totalTranslationY +=
            normalizeParameterValue(
              val,
              min,
              max,
              def,
              normPos.Minimum,
              normPos.Maximum,
              normPos.Default,
              input.Reflect
            ) * weight;
        } else if (input.Type === 'Angle') {
          totalAngle +=
            normalizeParameterValue(
              val,
              min,
              max,
              def,
              normAng.Minimum,
              normAng.Maximum,
              normAng.Default,
              input.Reflect
            ) * weight;
        }
      }

      const radAngle = degToRad(-totalAngle);
      const cosA = Math.cos(radAngle);
      const sinA = Math.sin(radAngle);
      const rotatedX = totalTranslationX * cosA - totalTranslationY * sinA;
      const rotatedY = totalTranslationX * sinA + totalTranslationY * cosA;

      // Update root anchor particle
      particles[0].position.x = rotatedX;
      particles[0].position.y = rotatedY;

      const currentGravity: Vec2 = {
        x: totalGravity.x * cosA - totalGravity.y * sinA,
        y: totalGravity.x * sinA + totalGravity.y * cosA
      };

      const totalDirection = normalizeVec({
        x: currentGravity.x + this.wind.x,
        y: currentGravity.y + this.wind.y
      });

      for (let i = 1; i < particles.length; i += 1) {
        const p = particles[i];
        const prev = particles[i - 1];

        p.force.x = totalDirection.x * p.acceleration;
        p.force.y = totalDirection.y * p.acceleration;

        p.lastPosition.x = p.position.x;
        p.lastPosition.y = p.position.y;

        const delay = p.delay * dt * 30.0;

        let dirX = p.position.x - prev.position.x;
        let dirY = p.position.y - prev.position.y;

        const rad = directionToRadian(p.lastGravity, currentGravity) / AIR_RESISTANCE;
        const c = Math.cos(rad);
        const s = Math.sin(rad);
        const rotDirX = dirX * c - dirY * s;
        const rotDirY = dirX * s + dirY * c;

        p.position.x = prev.position.x + rotDirX;
        p.position.y = prev.position.y + rotDirY;

        p.position.x += p.velocity.x * delay + p.force.x * delay * delay;
        p.position.y += p.velocity.y * delay + p.force.y * delay * delay;

        const newDir = normalizeVec({
          x: p.position.x - prev.position.x,
          y: p.position.y - prev.position.y
        });

        p.position.x = prev.position.x + newDir.x * p.radius;
        p.position.y = prev.position.y + newDir.y * p.radius;

        if (Math.abs(p.position.x) < 0.001) p.position.x = 0;

        if (delay > 1e-6) {
          p.velocity.x = ((p.position.x - p.lastPosition.x) / delay) * p.mobility;
          p.velocity.y = ((p.position.y - p.lastPosition.y) / delay) * p.mobility;
        }

        p.lastGravity.x = currentGravity.x;
        p.lastGravity.y = currentGravity.y;
      }

      // Compute raw output values for this fixed step
      for (let outIdx = 0; outIdx < setting.Output.length; outIdx += 1) {
        const output = setting.Output[outIdx];
        const vIdx = clamp(output.VertexIndex, 1, particles.length - 1);
        const cur = particles[vIdx];
        const parent = particles[vIdx - 1];

        const diff: Vec2 = {
          x: cur.position.x - parent.position.x,
          y: cur.position.y - parent.position.y
        };

        let rawVal = 0;
        if (output.Type === 'X') {
          rawVal = diff.x;
        } else if (output.Type === 'Y') {
          rawVal = diff.y;
        } else if (output.Type === 'Angle') {
          let parentDir: Vec2;
          if (vIdx >= 2) {
            const grandParent = particles[vIdx - 2];
            parentDir = {
              x: parent.position.x - grandParent.position.x,
              y: parent.position.y - grandParent.position.y
            };
          } else {
            parentDir = { x: 0, y: 1 };
          }
          if (vecLength(parentDir) <= 1e-6) {
            parentDir = { x: 0, y: 1 };
          }
          rawVal = radToDeg(directionToRadian(parentDir, diff));
        }

        if (output.Reflect) {
          rawVal = -rawVal;
        }

        rig.lastOutputValues[outIdx] = rawVal * output.Scale;
      }
    }
  }

  private applyOutputs(store: ParameterStore, alpha: number): void {
    for (const rig of this.rigs) {
      const { setting } = rig;
      for (let i = 0; i < setting.Output.length; i += 1) {
        const output = setting.Output[i];
        const paramId = output.Destination.Id;
        const weight = clamp(output.Weight / 100.0, 0, 1);
        const blendedOutput =
          rig.prevOutputValues[i] + (rig.lastOutputValues[i] - rig.prevOutputValues[i]) * alpha;

        const min = store.getMin(paramId);
        const max = store.getMax(paramId);
        const current = store.getValue(paramId);
        const nextVal = clamp(current * (1 - weight) + blendedOutput * weight, min, max);
        store.setValue(paramId, nextVal);
      }
    }
  }
}
