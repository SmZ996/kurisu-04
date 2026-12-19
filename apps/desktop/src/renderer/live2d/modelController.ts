/**
 * High-level Live2D Model Controller for Kurisu 04.
 * Coordinates Cubism 5 Core, WebGL2Live2DRenderer, Physics3Engine (30Hz normalized),
 * and ThreeLayerAnimationMachine (Layer 0 Base / Layer 1 Expression / Layer 2 Action).
 */

import {
  EXPRESSION_FILES,
  EXPRESSION_LIST,
  MOTION_FILES,
  MOTION_LIST,
  type ExpressionName,
  type FpsOption,
  type MotionName,
  type TouchArea
} from '../../shared/protocol';
import {
  waitForCubism5Core,
  type CubismMoc,
  type CubismModel
} from './cubismCore';
import {
  Physics3Engine,
  type ParameterStore,
  type Physics3Json
} from './physics3';
import {
  ThreeLayerAnimationMachine,
  type Exp3Json,
  type Motion3Json,
  type PartOpacityStore
} from './animationMachine';
import { WebGL2Live2DRenderer, type CharacterScreenBounds } from './webgl2Renderer';

interface Model3Json {
  Version: number;
  FileReferences: {
    Moc: string;
    Textures: string[];
    Physics?: string;
    Expressions?: Array<{ Name: string; File: string }>;
  };
}

export interface ModelLoadReport {
  coreVersion: string;
  mocVersion: number;
  parameters: number;
  parts: number;
  drawables: number;
  expressionsLoaded: number;
  motionsLoaded: number;
  physicsChains: number;
}

class CubismParameterStore implements ParameterStore, PartOpacityStore {
  private readonly paramIndexMap = new Map<string, number>();
  private readonly partIndexMap = new Map<string, number>();
  private readonly model: CubismModel;

  constructor(model: CubismModel) {
    this.model = model;
    for (let i = 0; i < model.parameters.count; i += 1) {
      this.paramIndexMap.set(model.parameters.ids[i], i);
    }
    for (let i = 0; i < model.parts.count; i += 1) {
      this.partIndexMap.set(model.parts.ids[i], i);
    }
  }

  resetAllToDefaults(): void {
    const p = this.model.parameters;
    for (let i = 0; i < p.count; i += 1) {
      p.values[i] = p.defaultValues[i];
    }
  }

  getValue(id: string): number {
    const idx = this.paramIndexMap.get(id);
    if (idx === undefined) return 0;
    return this.model.parameters.values[idx];
  }

  setValue(id: string, value: number): void {
    const idx = this.paramIndexMap.get(id);
    if (idx === undefined) return;
    const min = this.model.parameters.minimumValues[idx];
    const max = this.model.parameters.maximumValues[idx];
    this.model.parameters.values[idx] = value < min ? min : value > max ? max : value;
  }

  getMin(id: string): number {
    const idx = this.paramIndexMap.get(id);
    return idx === undefined ? -1 : this.model.parameters.minimumValues[idx];
  }

  getMax(id: string): number {
    const idx = this.paramIndexMap.get(id);
    return idx === undefined ? 1 : this.model.parameters.maximumValues[idx];
  }

  getDefault(id: string): number {
    const idx = this.paramIndexMap.get(id);
    return idx === undefined ? 0 : this.model.parameters.defaultValues[idx];
  }

  getPartOpacity(id: string): number {
    const idx = this.partIndexMap.get(id);
    return idx === undefined ? 1 : this.model.parts.opacities[idx];
  }

  setPartOpacity(id: string, opacity: number): void {
    const idx = this.partIndexMap.get(id);
    if (idx === undefined) return;
    this.model.parts.opacities[idx] = opacity < 0 ? 0 : opacity > 1 ? 1 : opacity;
  }
}

async function fetchJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`Failed to fetch JSON ${url}: HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

async function fetchImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Failed to load image: ${url}`));
    img.src = url;
  });
}

export class KurisuModelController {
  private readonly canvas: HTMLCanvasElement;
  private readonly renderer: WebGL2Live2DRenderer;
  private readonly animMachine = new ThreeLayerAnimationMachine();

  private moc: CubismMoc | null = null;
  private model: CubismModel | null = null;
  private store: CubismParameterStore | null = null;
  private physics: Physics3Engine | null = null;

  private targetFps: FpsOption = 60;
  private rafId: number | null = null;
  private paused = false;
  private lastRafTime = 0;
  private lastRenderedTime = 0;
  private measuredFps = 0;
  private fpsFrameCounter = 0;
  private fpsSampleStart = 0;

  private onFrameRendered?: (bounds: CharacterScreenBounds, actualFps: number) => void;
  private mouthOpenProvider: (() => { value: number; active: boolean }) | null = null;
  private hadActiveLipSync = false;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    this.renderer = new WebGL2Live2DRenderer(canvas);
  }

  setFrameCallback(cb: (bounds: CharacterScreenBounds, actualFps: number) => void): void {
    this.onFrameRendered = cb;
  }

  async load(assetBaseUrl: string): Promise<ModelLoadReport> {
    const base = assetBaseUrl.endsWith('/') ? assetBaseUrl : `${assetBaseUrl}/`;
    const coreInfo = await waitForCubism5Core();

    const model3 = await fetchJson<Model3Json>(`${base}Kurisu04.model3.json`);

    // 1. Load & revive MOC3 (version 5)
    const mocRes = await fetch(`${base}${model3.FileReferences.Moc}`);
    if (!mocRes.ok) {
      throw new Error(`Failed to load MOC3: HTTP ${mocRes.status}`);
    }
    const mocBuf = await mocRes.arrayBuffer();
    const moc = coreInfo.core.Moc.fromArrayBuffer(mocBuf);
    if (!moc) {
      throw new Error('Cubism 5 Core failed to revive Kurisu04.moc3');
    }
    const mocVersion = coreInfo.core.Version.csmGetMocVersion(moc, mocBuf);
    const model = coreInfo.core.Model.fromMoc(moc);
    if (!model) {
      moc._release?.();
      throw new Error('Cubism 5 Core failed to instantiate Model from Kurisu04.moc3');
    }

    this.moc = moc;
    this.model = model;
    this.store = new CubismParameterStore(model);

    // 2. Upload 4K textures
    for (const texRel of model3.FileReferences.Textures) {
      const img = await fetchImage(`${base}${texRel}`);
      this.renderer.uploadTexture(img);
    }

    // 3. Load Physics3 (30fps base, 15 chains)
    if (model3.FileReferences.Physics) {
      const physJson = await fetchJson<Physics3Json>(`${base}${model3.FileReferences.Physics}`);
      this.physics = new Physics3Engine(physJson);
    }

    // 4. Load all 10 Expressions
    await Promise.all(
      EXPRESSION_LIST.map(async (expName) => {
        const rel = EXPRESSION_FILES[expName];
        const json = await fetchJson<Exp3Json>(`${base}${rel}`);
        this.animMachine.registerExpression(expName, json);
      })
    );

    // 5. Load all 26 Motions
    await Promise.all(
      MOTION_LIST.map(async (motionName) => {
        const meta = MOTION_FILES[motionName];
        const json = await fetchJson<Motion3Json>(`${base}${meta.file}`);
        this.animMachine.registerMotion(motionName, json);
      })
    );

    // Default calm expression on startup
    this.animMachine.setExpression('calm');

    // Perform an initial synchronous resize + render so bounds and alpha are immediately valid
    this.resize();
    this.stepAndRender(1 / 60);

    return {
      coreVersion: coreInfo.versionString,
      mocVersion,
      parameters: model.parameters.count,
      parts: model.parts.count,
      drawables: model.drawables.count,
      expressionsLoaded: this.animMachine.loadedExpressionCount,
      motionsLoaded: this.animMachine.loadedMotionCount,
      physicsChains: this.physics?.chainCount ?? 0
    };
  }

  resize(): void {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.renderer.resize(this.canvas.clientWidth || window.innerWidth, this.canvas.clientHeight || window.innerHeight, dpr);
  }

  setTargetFps(fps: FpsOption): void {
    this.targetFps = fps;
  }

  getTargetFps(): FpsOption {
    return this.targetFps;
  }

  getMeasuredFps(): number {
    return this.measuredFps;
  }

  setGazeTarget(normX: number, normY: number): void {
    this.animMachine.setGazeTarget(normX, normY);
  }

  setExpression(name: ExpressionName): boolean {
    return this.animMachine.setExpression(name);
  }

  playMotion(name: MotionName): boolean {
    return this.animMachine.playMotion(name);
  }

  setMouthOpenY(value: number, active: boolean): void {
    this.animMachine.setMouthOpenY(value, active);
  }

  /**
   * Registers a per-frame lip-sync provider injected strictly AFTER animMachine.update()
   * and BEFORE model.update() so expression/motion curves never overwrite speaking mouth shapes.
   */
  setMouthOpenProvider(provider: (() => { value: number; active: boolean }) | null): void {
    this.mouthOpenProvider = provider;
    if (!provider) {
      this.hadActiveLipSync = false;
    }
  }

  adjustZoom(deltaFactor: number, anchorCssX?: number, anchorCssY?: number): number {
    if (
      typeof anchorCssX === 'number' &&
      typeof anchorCssY === 'number' &&
      Number.isFinite(anchorCssX) &&
      Number.isFinite(anchorCssY)
    ) {
      return this.renderer.zoomAtCssPoint(deltaFactor, anchorCssX, anchorCssY);
    }
    const next = this.renderer.getZoom() * deltaFactor;
    this.renderer.setZoom(next);
    return this.renderer.getZoom();
  }

  getZoom(): number {
    return this.renderer.getZoom();
  }

  panCameraByCss(dxCss: number, dyCss: number): void {
    this.renderer.panByCss(dxCss, dyCss);
  }

  resetCamera(): void {
    this.renderer.resetCamera();
  }

  /**
   * Returns Kurisu's live rendered eye-level anchor in CSS coordinates so eye gaze
   * remains accurate regardless of zoom level or free camera panning.
   */
  getEyeAnchorCss(): { x: number; y: number } {
    const b = this.renderer.getCharacterBounds();
    if (!b.valid || b.height <= 1) {
      const w = this.canvas.clientWidth || 440;
      const h = this.canvas.clientHeight || 640;
      return { x: w * 0.5, y: h * 0.28 };
    }
    return {
      x: (b.minX + b.maxX) * 0.5,
      y: b.minY + b.height * 0.12
    };
  }

  getCharacterBounds(): CharacterScreenBounds {
    return this.renderer.getCharacterBounds();
  }

  isPointOpaque(cssX: number, cssY: number): boolean {
    return this.renderer.isPointOpaque(cssX, cssY);
  }

  /**
   * Classifies a hit point on the opaque character silhouette into head_pat / nose_boop / body_tap
   * based on Kurisu04 full-body proportions.
   */
  classifyTouchArea(cssX: number, cssY: number): TouchArea {
    const b = this.renderer.getCharacterBounds();
    if (!b.valid || b.height <= 1 || b.width <= 1) {
      return 'body_tap';
    }
    const relY = (cssY - b.minY) / b.height; // 0 = top of hair, 1 = bottom of boots
    const relX = (cssX - b.minX) / b.width;  // 0.5 = horizontal center

    // Top crown / hair area -> head_pat
    if (relY >= 0 && relY <= 0.145 && relX >= 0.25 && relX <= 0.75) {
      return 'head_pat';
    }
    // Central face / nose area -> nose_boop
    if (relY > 0.145 && relY <= 0.245 && relX >= 0.36 && relX <= 0.64) {
      return 'nose_boop';
    }
    return 'body_tap';
  }

  start(): void {
    if (this.rafId !== null) return;
    this.paused = false;
    const now = performance.now();
    this.lastRafTime = now;
    this.lastRenderedTime = now;
    this.fpsSampleStart = now;
    this.fpsFrameCounter = 0;

    const tick = (nowMs: number) => {
      if (this.paused) {
        this.rafId = null;
        return;
      }

      const frameIntervalMs = 1000 / this.targetFps;
      const sinceLastRender = nowMs - this.lastRenderedTime;

      // Allow small 1.2ms jitter tolerance so 60Hz VSync does not skip every other frame
      if (sinceLastRender + 1.2 >= frameIntervalMs) {
        const dtSeconds = Math.min(0.1, Math.max(0.001, (nowMs - this.lastRafTime) / 1000));
        this.lastRafTime = nowMs;
        this.lastRenderedTime = nowMs;

        this.stepAndRender(dtSeconds);

        this.fpsFrameCounter += 1;
        const fpsElapsed = nowMs - this.fpsSampleStart;
        if (fpsElapsed >= 500) {
          this.measuredFps = Math.round((this.fpsFrameCounter * 1000) / fpsElapsed);
          this.fpsFrameCounter = 0;
          this.fpsSampleStart = nowMs;
        }
      }

      this.rafId = requestAnimationFrame(tick);
    };

    this.rafId = requestAnimationFrame(tick);
  }

  pause(): void {
    this.paused = true;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  private stepAndRender(dtSeconds: number): void {
    if (!this.model || !this.store) return;

    this.animMachine.update(
      this.store,
      this.store,
      dtSeconds,
      () => this.store!.resetAllToDefaults()
    );

    if (this.physics) {
      this.physics.evaluate(this.store, dtSeconds);
    }

    // Critical lip-sync injection order: strictly AFTER animMachine.update & physics,
    // and BEFORE model.update() / renderer.render().
    if (this.mouthOpenProvider) {
      const sample = this.mouthOpenProvider();
      if (sample.active) {
        this.hadActiveLipSync = true;
        this.store.setValue('ParamMouthOpenY', sample.value);
      } else if (this.hadActiveLipSync) {
        this.hadActiveLipSync = false;
        this.store.setValue('ParamMouthOpenY', 0);
      }
    }

    this.model.update();
    this.renderer.render(this.model);
    this.onFrameRendered?.(this.renderer.getCharacterBounds(), this.measuredFps);
  }

  dispose(): void {
    this.pause();
    this.renderer.dispose();
    if (this.model) {
      this.model.release?.();
      this.model._release?.();
      this.model = null;
    }
    if (this.moc) {
      this.moc.release?.();
      this.moc._release?.();
      this.moc = null;
    }
  }
}
