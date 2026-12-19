/**
 * TypeScript bindings for the official Live2D Cubism Web Core (Cubism 5.x).
 * Loaded via <script src="./vendor/live2dcubismcore.min.js"></script>.
 */

export interface CubismCanvasInfo {
  readonly CanvasWidth: number;
  readonly CanvasHeight: number;
  readonly CanvasOriginX: number;
  readonly CanvasOriginY: number;
  readonly PixelsPerUnit: number;
}

export interface CubismParameters {
  readonly count: number;
  readonly ids: string[];
  readonly types?: Int32Array;
  readonly minimumValues: Float32Array;
  readonly maximumValues: Float32Array;
  readonly defaultValues: Float32Array;
  readonly values: Float32Array;
}

export interface CubismParts {
  readonly count: number;
  readonly ids: string[];
  readonly opacities: Float32Array;
  readonly parentIndices: Int32Array;
}

export interface CubismDrawables {
  readonly count: number;
  readonly ids: string[];
  readonly constantFlags: Uint8Array;
  readonly dynamicFlags: Uint8Array;
  readonly textureIndices: Int32Array;
  readonly drawOrders: Int32Array;
  readonly renderOrders: Int32Array;
  readonly opacities: Float32Array;
  readonly maskCounts: Int32Array;
  readonly masks: Int32Array[];
  readonly vertexCounts: Int32Array;
  readonly vertexPositions: Float32Array[];
  readonly vertexUvs: Float32Array[];
  readonly indexCounts: Int32Array;
  readonly indices: Uint16Array[];
  readonly multiplyColors?: Float32Array;
  readonly screenColors?: Float32Array;
}

export interface CubismMoc {
  release?: () => void;
  _release?: () => void;
}

export interface CubismModel {
  readonly canvasinfo: CubismCanvasInfo;
  readonly parameters: CubismParameters;
  readonly parts: CubismParts;
  readonly drawables: CubismDrawables;
  update(): void;
  release?: () => void;
  _release?: () => void;
}

export interface Live2DCubismCoreGlobal {
  Version: {
    csmGetVersion(): number;
    csmGetLatestMocVersion(): number;
    csmGetMocVersion(moc: CubismMoc, buffer: ArrayBuffer): number;
  };
  Moc: {
    fromArrayBuffer(buffer: ArrayBuffer): CubismMoc | null;
  };
  Model: {
    fromMoc(moc: CubismMoc): CubismModel | null;
  };
  Utils?: {
    hasBlendAdditiveBit(flags: number): boolean;
    hasBlendMultiplicativeBit(flags: number): boolean;
    hasIsDoubleSidedBit(flags: number): boolean;
    hasIsInvertedMaskBit(flags: number): boolean;
    hasIsVisibleBit(flags: number): boolean;
  };
}

// Constant flag bitmasks defined by Live2D Cubism Core spec
export const CSM_BLEND_ADDITIVE = 1 << 0;
export const CSM_BLEND_MULTIPLICATIVE = 1 << 1;
export const CSM_IS_DOUBLE_SIDED = 1 << 2;
export const CSM_IS_INVERTED_MASK = 1 << 3;

// Dynamic flag bitmasks defined by Live2D Cubism Core spec
export const CSM_IS_VISIBLE = 1 << 0;

declare global {
  interface Window {
    Live2DCubismCore?: Live2DCubismCoreGlobal;
  }
}

export interface CubismCoreInfo {
  core: Live2DCubismCoreGlobal;
  versionString: string;
  latestMocVersion: number;
}

export async function waitForCubism5Core(timeoutMs = 5000): Promise<CubismCoreInfo> {
  const start = performance.now();
  while (performance.now() - start < timeoutMs) {
    const core = window.Live2DCubismCore;
    if (core && core.Version && core.Moc && core.Model) {
      try {
        const raw = core.Version.csmGetVersion();
        if (raw > 0) {
          const major = (raw >> 24) & 0xff;
          const minor = (raw >> 16) & 0xff;
          const patch = raw & 0xffff;
          const latestMocVersion = core.Version.csmGetLatestMocVersion();
          if (latestMocVersion < 5) {
            throw new Error(
              `Live2DCubismCore (${major}.${minor}.${patch}) only supports MOC3 v${latestMocVersion}; Kurisu04 requires MOC3 v5.`
            );
          }
          return {
            core,
            versionString: `${major}.${minor}.${patch}`,
            latestMocVersion
          };
        }
      } catch (err) {
        if (err instanceof Error && err.message.includes('Kurisu04 requires MOC3 v5')) {
          throw err;
        }
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  throw new Error(
    'Timed out waiting for Live2DCubismCore (Cubism 5). Run `npm run fetch:cubism` in apps/desktop first.'
  );
}
