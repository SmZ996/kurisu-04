/**
 * Pure WebGL2 renderer for Live2D Cubism 5 models.
 *
 * Features:
 * - Premultiplied alpha 4K texture support with mipmaps
 * - Normal / Additive / Multiplicative blend modes
 * - Cubism 4.2/5 MultiplyColor & ScreenColor uniforms
 * - Offscreen Clipping Mask FBO (normal & inverted masks)
 * - Accurate pixel-level Alpha HitTest + normalized character bounding box
 */

import {
  CSM_BLEND_ADDITIVE,
  CSM_BLEND_MULTIPLICATIVE,
  CSM_IS_DOUBLE_SIDED,
  CSM_IS_INVERTED_MASK,
  CSM_IS_VISIBLE,
  type CubismModel
} from './cubismCore';

const VERTEX_SHADER_SRC = `#version 300 es
precision highp float;

layout(location = 0) in vec2 aPosition;
layout(location = 1) in vec2 aTexCoord;

uniform mat4 uProjection;

out vec2 vTexCoord;
out vec2 vClipPos;

void main() {
  vec4 clip = uProjection * vec4(aPosition, 0.0, 1.0);
  gl_Position = clip;
  vTexCoord = vec2(aTexCoord.x, 1.0 - aTexCoord.y);
  vClipPos = clip.xy * 0.5 + 0.5;
}
`;

const FRAGMENT_SHADER_SRC = `#version 300 es
precision highp float;

in vec2 vTexCoord;
in vec2 vClipPos;

uniform sampler2D uMainTex;
uniform sampler2D uMaskTex;
uniform float uOpacity;
uniform int uUseMask;
uniform int uInvertMask;
uniform vec4 uMultiplyColor;
uniform vec4 uScreenColor;

out vec4 outColor;

void main() {
  vec4 tex = texture(uMainTex, vTexCoord);
  // Textures are uploaded with premultiplied alpha; un-premultiply safely for Cubism 5 color ops
  float alpha = tex.a;
  vec3 rgb = alpha > 0.0001 ? (tex.rgb / alpha) : vec3(0.0);

  // Cubism 4.2 / 5 multiplyColor and screenColor
  rgb *= uMultiplyColor.rgb;
  rgb = (rgb + uScreenColor.rgb) - (rgb * uScreenColor.rgb);

  float finalAlpha = alpha * uOpacity;

  if (uUseMask == 1) {
    float maskAlpha = texture(uMaskTex, vClipPos).a;
    float maskFactor = uInvertMask == 1 ? (1.0 - maskAlpha) : maskAlpha;
    finalAlpha *= maskFactor;
  }

  outColor = vec4(rgb * finalAlpha, finalAlpha);
}
`;

const MASK_VERTEX_SHADER_SRC = `#version 300 es
precision highp float;

layout(location = 0) in vec2 aPosition;
layout(location = 1) in vec2 aTexCoord;

uniform mat4 uProjection;

out vec2 vTexCoord;

void main() {
  gl_Position = uProjection * vec4(aPosition, 0.0, 1.0);
  vTexCoord = vec2(aTexCoord.x, 1.0 - aTexCoord.y);
}
`;

const MASK_FRAGMENT_SHADER_SRC = `#version 300 es
precision highp float;

in vec2 vTexCoord;
uniform sampler2D uMainTex;

out vec4 outColor;

void main() {
  float a = texture(uMainTex, vTexCoord).a;
  outColor = vec4(a, a, a, a);
}
`;

export interface CharacterScreenBounds {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  width: number;
  height: number;
  valid: boolean;
}

function compileShader(gl: WebGL2RenderingContext, type: number, src: string): WebGLShader {
  const shader = gl.createShader(type);
  if (!shader) throw new Error('Failed to create WebGL2 shader');
  gl.shaderSource(shader, src);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(shader) || 'Unknown shader error';
    gl.deleteShader(shader);
    throw new Error(`WebGL2 shader compile failed: ${log}`);
  }
  return shader;
}

function createProgram(gl: WebGL2RenderingContext, vsSrc: string, fsSrc: string): WebGLProgram {
  const vs = compileShader(gl, gl.VERTEX_SHADER, vsSrc);
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSrc);
  const prog = gl.createProgram();
  if (!prog) throw new Error('Failed to create WebGL2 program');
  gl.attachShader(prog, vs);
  gl.attachShader(prog, fs);
  gl.linkProgram(prog);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    const log = gl.getProgramInfoLog(prog) || 'Unknown link error';
    gl.deleteProgram(prog);
    throw new Error(`WebGL2 program link failed: ${log}`);
  }
  return prog;
}

export class WebGL2Live2DRenderer {
  private readonly gl: WebGL2RenderingContext;
  private readonly canvas: HTMLCanvasElement;

  private readonly mainProgram: WebGLProgram;
  private readonly maskProgram: WebGLProgram;

  private readonly uMainProj: WebGLUniformLocation;
  private readonly uMainTex: WebGLUniformLocation;
  private readonly uMaskTex: WebGLUniformLocation;
  private readonly uOpacity: WebGLUniformLocation;
  private readonly uUseMask: WebGLUniformLocation;
  private readonly uInvertMask: WebGLUniformLocation;
  private readonly uMultiplyColor: WebGLUniformLocation;
  private readonly uScreenColor: WebGLUniformLocation;

  private readonly uMaskProj: WebGLUniformLocation;
  private readonly uMaskMainTex: WebGLUniformLocation;

  private readonly vao: WebGLVertexArrayObject;
  private readonly posBuffer: WebGLBuffer;
  private readonly uvBuffer: WebGLBuffer;
  private readonly idxBuffer: WebGLBuffer;

  private readonly maskFbo: WebGLFramebuffer;
  private readonly maskTexture: WebGLTexture;
  private maskWidth = 512;
  private maskHeight = 512;

  private readonly textures: WebGLTexture[] = [];
  private readonly sortedIndices: number[] = [];
  private readonly projection = new Float32Array(16);
  private readonly pixelBuf = new Uint8Array(5 * 5 * 4);

  private zoomScale = 1.0;
  private cameraOffsetX = 0.0;
  private cameraOffsetY = -0.06;

  private lastBounds: CharacterScreenBounds = {
    minX: 0,
    maxX: 0,
    minY: 0,
    maxY: 0,
    width: 0,
    height: 0,
    valid: false
  };

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const gl = canvas.getContext('webgl2', {
      alpha: true,
      premultipliedAlpha: true,
      antialias: true,
      preserveDrawingBuffer: true,
      powerPreference: 'high-performance'
    });
    if (!gl) {
      throw new Error('WebGL2 context is unavailable on this machine.');
    }
    this.gl = gl;

    this.mainProgram = createProgram(gl, VERTEX_SHADER_SRC, FRAGMENT_SHADER_SRC);
    this.maskProgram = createProgram(gl, MASK_VERTEX_SHADER_SRC, MASK_FRAGMENT_SHADER_SRC);

    this.uMainProj = gl.getUniformLocation(this.mainProgram, 'uProjection')!;
    this.uMainTex = gl.getUniformLocation(this.mainProgram, 'uMainTex')!;
    this.uMaskTex = gl.getUniformLocation(this.mainProgram, 'uMaskTex')!;
    this.uOpacity = gl.getUniformLocation(this.mainProgram, 'uOpacity')!;
    this.uUseMask = gl.getUniformLocation(this.mainProgram, 'uUseMask')!;
    this.uInvertMask = gl.getUniformLocation(this.mainProgram, 'uInvertMask')!;
    this.uMultiplyColor = gl.getUniformLocation(this.mainProgram, 'uMultiplyColor')!;
    this.uScreenColor = gl.getUniformLocation(this.mainProgram, 'uScreenColor')!;

    this.uMaskProj = gl.getUniformLocation(this.maskProgram, 'uProjection')!;
    this.uMaskMainTex = gl.getUniformLocation(this.maskProgram, 'uMainTex')!;

    const vao = gl.createVertexArray();
    const posBuffer = gl.createBuffer();
    const uvBuffer = gl.createBuffer();
    const idxBuffer = gl.createBuffer();
    if (!vao || !posBuffer || !uvBuffer || !idxBuffer) {
      throw new Error('Failed to allocate WebGL2 buffers');
    }
    this.vao = vao;
    this.posBuffer = posBuffer;
    this.uvBuffer = uvBuffer;
    this.idxBuffer = idxBuffer;

    gl.bindVertexArray(this.vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.posBuffer);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

    gl.bindBuffer(gl.ARRAY_BUFFER, this.uvBuffer);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 0, 0);

    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.idxBuffer);
    gl.bindVertexArray(null);

    // Offscreen clipping mask FBO
    const maskFbo = gl.createFramebuffer();
    const maskTexture = gl.createTexture();
    if (!maskFbo || !maskTexture) {
      throw new Error('Failed to create clipping mask FBO');
    }
    this.maskFbo = maskFbo;
    this.maskTexture = maskTexture;
    this.allocateMaskTarget(512, 512);
  }

  private allocateMaskTarget(width: number, height: number): void {
    const gl = this.gl;
    this.maskWidth = Math.max(64, Math.min(1024, width));
    this.maskHeight = Math.max(64, Math.min(1024, height));

    gl.bindTexture(gl.TEXTURE_2D, this.maskTexture);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      gl.RGBA8,
      this.maskWidth,
      this.maskHeight,
      0,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      null
    );
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

    gl.bindFramebuffer(gl.FRAMEBUFFER, this.maskFbo);
    gl.framebufferTexture2D(
      gl.FRAMEBUFFER,
      gl.COLOR_ATTACHMENT0,
      gl.TEXTURE_2D,
      this.maskTexture,
      0
    );
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  }

  uploadTexture(image: HTMLImageElement | ImageBitmap): number {
    const gl = this.gl;
    const tex = gl.createTexture();
    if (!tex) throw new Error('Failed to create WebGL2 texture');
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.bindTexture(gl.TEXTURE_2D, null);

    this.textures.push(tex);
    return this.textures.length - 1;
  }

  setZoom(scale: number): void {
    this.zoomScale = Math.max(0.45, Math.min(4.5, scale));
    this.clampCamera();
  }

  /**
   * Zooms in/out keeping the exact model point under (cssX, cssY) pinned beneath the cursor.
   */
  zoomAtCssPoint(factor: number, cssX: number, cssY: number): number {
    const oldZoom = this.zoomScale;
    const newZoom = Math.max(0.45, Math.min(4.5, oldZoom * factor));
    const ratio = newZoom / oldZoom;

    const cssW = Math.max(1, this.canvas.clientWidth || this.canvas.width);
    const cssH = Math.max(1, this.canvas.clientHeight || this.canvas.height);
    const cursorNdcX = (cssX / cssW) * 2.0 - 1.0;
    const cursorNdcY = 1.0 - (cssY / cssH) * 2.0;

    this.cameraOffsetX = cursorNdcX - ratio * (cursorNdcX - this.cameraOffsetX);
    this.cameraOffsetY = cursorNdcY - ratio * (cursorNdcY - this.cameraOffsetY);
    this.zoomScale = newZoom;
    this.clampCamera();
    return this.zoomScale;
  }

  getZoom(): number {
    return this.zoomScale;
  }

  setOffset(x: number, y: number): void {
    this.cameraOffsetX = x;
    this.cameraOffsetY = y;
    this.clampCamera();
  }

  /**
   * Pans the camera inside the canvas by CSS pixel deltas (1:1 cursor tracking).
   */
  panByCss(dxCss: number, dyCss: number): void {
    const cssW = Math.max(1, this.canvas.clientWidth || this.canvas.width);
    const cssH = Math.max(1, this.canvas.clientHeight || this.canvas.height);
    this.cameraOffsetX += (dxCss / cssW) * 2.0;
    // Screen Y grows downward; WebGL NDC Y grows upward
    this.cameraOffsetY -= (dyCss / cssH) * 2.0;
    this.clampCamera();
  }

  resetCamera(): void {
    this.zoomScale = 1.0;
    this.cameraOffsetX = 0.0;
    this.cameraOffsetY = -0.06;
  }

  private clampCamera(): void {
    // Allow framing any extremity (hair crown, fingertips, boot soles) up to 4.5x close-up
    // while guaranteeing at least part of Kurisu remains inside the clickable canvas.
    const limitX = 0.45 * this.zoomScale + 0.75;
    const limitY = 1.15 * (0.72 * this.zoomScale) + 0.75;
    this.cameraOffsetX = Math.max(-limitX, Math.min(limitX, this.cameraOffsetX));
    this.cameraOffsetY = Math.max(-limitY, Math.min(limitY, this.cameraOffsetY));
  }

  resize(cssWidth: number, cssHeight: number, dpr: number): void {
    const pixelW = Math.max(1, Math.round(cssWidth * dpr));
    const pixelH = Math.max(1, Math.round(cssHeight * dpr));
    if (this.canvas.width !== pixelW || this.canvas.height !== pixelH) {
      this.canvas.width = pixelW;
      this.canvas.height = pixelH;
      this.allocateMaskTarget(Math.round(pixelW * 0.5), Math.round(pixelH * 0.5));
    }
  }

  private updateProjection(model: CubismModel): void {
    const canvasW = this.canvas.width;
    const canvasH = this.canvas.height;
    const aspect = canvasW / Math.max(1, canvasH);

    const modelW = model.canvasinfo.CanvasWidth / model.canvasinfo.PixelsPerUnit;
    const modelH = model.canvasinfo.CanvasHeight / model.canvasinfo.PixelsPerUnit;

    // Fit full-body model cleanly into viewport height with breathing room for top bubble
    const fitScaleY1x = 1.62 / Math.max(0.1, modelH);
    const fitScaleX1x = 1.85 / Math.max(0.1, modelW);
    const baseScale1x = Math.min(fitScaleY1x, fitScaleX1x * aspect);
    const baseScale = baseScale1x * this.zoomScale;

    const sx = baseScale / aspect;
    const sy = baseScale;

    this.projection.fill(0);
    this.projection[0] = sx;
    this.projection[5] = sy;
    this.projection[10] = 1;
    this.projection[12] = this.cameraOffsetX;
    this.projection[13] = this.cameraOffsetY;
    this.projection[15] = 1;
  }

  render(model: CubismModel): void {
    const gl = this.gl;
    const drawables = model.drawables;
    const count = drawables.count;

    this.updateProjection(model);

    if (this.sortedIndices.length !== count) {
      this.sortedIndices.length = count;
      for (let i = 0; i < count; i += 1) {
        this.sortedIndices[i] = i;
      }
    }
    this.sortedIndices.sort((a, b) => drawables.renderOrders[a] - drawables.renderOrders[b]);

    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.disable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.bindVertexArray(this.vao);

    let minNdcX = Infinity;
    let maxNdcX = -Infinity;
    let minNdcY = Infinity;
    let maxNdcY = -Infinity;

    const sx = this.projection[0];
    const sy = this.projection[5];
    const tx = this.projection[12];
    const ty = this.projection[13];

    for (let s = 0; s < count; s += 1) {
      const idx = this.sortedIndices[s];
      const dynFlags = drawables.dynamicFlags[idx];
      const opacity = drawables.opacities[idx];
      if ((dynFlags & CSM_IS_VISIBLE) === 0 || opacity <= 0.001) continue;

      const indexCount = drawables.indexCounts[idx];
      const vertexCount = drawables.vertexCounts[idx];
      if (indexCount <= 0 || vertexCount <= 0) continue;

      const texIdx = drawables.textureIndices[idx];
      const texture = this.textures[texIdx];
      if (!texture) continue;

      const positions = drawables.vertexPositions[idx];
      // Track visible character screen bounding box (stride 2)
      for (let v = 0; v < positions.length; v += 2) {
        const nx = positions[v] * sx + tx;
        const ny = positions[v + 1] * sy + ty;
        if (nx < minNdcX) minNdcX = nx;
        if (nx > maxNdcX) maxNdcX = nx;
        if (ny < minNdcY) minNdcY = ny;
        if (ny > maxNdcY) maxNdcY = ny;
      }

      const maskCount = drawables.maskCounts[idx];
      const useMask = maskCount > 0;
      if (useMask) {
        this.renderMask(drawables, drawables.masks[idx], maskCount);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      }

      const constFlags = drawables.constantFlags[idx];
      if ((constFlags & CSM_IS_DOUBLE_SIDED) !== 0) {
        gl.disable(gl.CULL_FACE);
      } else {
        gl.enable(gl.CULL_FACE);
        gl.frontFace(gl.CCW);
      }

      // Premultiplied alpha blend modes per Live2D Cubism specification
      if ((constFlags & CSM_BLEND_ADDITIVE) !== 0) {
        gl.blendFuncSeparate(gl.ONE, gl.ONE, gl.ZERO, gl.ONE);
      } else if ((constFlags & CSM_BLEND_MULTIPLICATIVE) !== 0) {
        gl.blendFuncSeparate(gl.DST_COLOR, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE);
      } else {
        gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      }

      gl.useProgram(this.mainProgram);
      gl.uniformMatrix4fv(this.uMainProj, false, this.projection);
      gl.uniform1f(this.uOpacity, opacity);
      gl.uniform1i(this.uUseMask, useMask ? 1 : 0);
      gl.uniform1i(this.uInvertMask, (constFlags & CSM_IS_INVERTED_MASK) !== 0 ? 1 : 0);

      if (drawables.multiplyColors && drawables.multiplyColors.length >= (idx + 1) * 4) {
        const o = idx * 4;
        gl.uniform4f(
          this.uMultiplyColor,
          drawables.multiplyColors[o],
          drawables.multiplyColors[o + 1],
          drawables.multiplyColors[o + 2],
          drawables.multiplyColors[o + 3]
        );
      } else {
        gl.uniform4f(this.uMultiplyColor, 1, 1, 1, 1);
      }

      if (drawables.screenColors && drawables.screenColors.length >= (idx + 1) * 4) {
        const o = idx * 4;
        gl.uniform4f(
          this.uScreenColor,
          drawables.screenColors[o],
          drawables.screenColors[o + 1],
          drawables.screenColors[o + 2],
          drawables.screenColors[o + 3]
        );
      } else {
        gl.uniform4f(this.uScreenColor, 0, 0, 0, 1);
      }

      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.uniform1i(this.uMainTex, 0);

      if (useMask) {
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, this.maskTexture);
        gl.uniform1i(this.uMaskTex, 1);
      }

      gl.bindBuffer(gl.ARRAY_BUFFER, this.posBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, positions, gl.DYNAMIC_DRAW);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.uvBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, drawables.vertexUvs[idx], gl.DYNAMIC_DRAW);

      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.idxBuffer);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, drawables.indices[idx], gl.DYNAMIC_DRAW);

      gl.drawElements(gl.TRIANGLES, indexCount, gl.UNSIGNED_SHORT, 0);
    }

    gl.bindVertexArray(null);

    if (Number.isFinite(minNdcX) && Number.isFinite(maxNdcX)) {
      const cssW = this.canvas.clientWidth || this.canvas.width;
      const cssH = this.canvas.clientHeight || this.canvas.height;
      const minX = ((minNdcX + 1) * 0.5) * cssW;
      const maxX = ((maxNdcX + 1) * 0.5) * cssW;
      // NDC Y is +1 at top, -1 at bottom
      const minY = ((1 - maxNdcY) * 0.5) * cssH;
      const maxY = ((1 - minNdcY) * 0.5) * cssH;
      this.lastBounds = {
        minX,
        maxX,
        minY,
        maxY,
        width: Math.max(0, maxX - minX),
        height: Math.max(0, maxY - minY),
        valid: true
      };
    }
  }

  private renderMask(
    drawables: CubismModel['drawables'],
    maskIds: Int32Array,
    maskCount: number
  ): void {
    const gl = this.gl;
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.maskFbo);
    gl.viewport(0, 0, this.maskWidth, this.maskHeight);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.disable(gl.CULL_FACE);
    gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    gl.useProgram(this.maskProgram);
    gl.uniformMatrix4fv(this.uMaskProj, false, this.projection);

    for (let m = 0; m < maskCount; m += 1) {
      const maskDrawableIdx = maskIds[m];
      if (maskDrawableIdx < 0 || maskDrawableIdx >= drawables.count) continue;
      const indexCount = drawables.indexCounts[maskDrawableIdx];
      if (indexCount <= 0) continue;
      const tex = this.textures[drawables.textureIndices[maskDrawableIdx]];
      if (!tex) continue;

      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.uniform1i(this.uMaskMainTex, 0);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.posBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, drawables.vertexPositions[maskDrawableIdx], gl.DYNAMIC_DRAW);

      gl.bindBuffer(gl.ARRAY_BUFFER, this.uvBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, drawables.vertexUvs[maskDrawableIdx], gl.DYNAMIC_DRAW);

      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.idxBuffer);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, drawables.indices[maskDrawableIdx], gl.DYNAMIC_DRAW);

      gl.drawElements(gl.TRIANGLES, indexCount, gl.UNSIGNED_SHORT, 0);
    }
  }

  getCharacterBounds(): CharacterScreenBounds {
    return this.lastBounds;
  }

  /**
   * Pixel-accurate alpha hit test at CSS coordinates inside the canvas.
   * Fast-rejects points outside the rendered character bounding box before gl.readPixels.
   */
  isPointOpaque(cssX: number, cssY: number, alphaThreshold = 14): boolean {
    const b = this.lastBounds;
    if (!b.valid) return false;
    const pad = 6;
    if (
      cssX < b.minX - pad ||
      cssX > b.maxX + pad ||
      cssY < b.minY - pad ||
      cssY > b.maxY + pad
    ) {
      return false;
    }

    const cssW = this.canvas.clientWidth || 1;
    const cssH = this.canvas.clientHeight || 1;
    const px = Math.round((cssX / cssW) * this.canvas.width);
    const py = Math.round(((cssH - cssY) / cssH) * this.canvas.height);

    if (px < 0 || py < 0 || px >= this.canvas.width || py >= this.canvas.height) {
      return false;
    }

    // Sample a 5x5 pixel neighborhood so thin hair gaps / collar lines never drop drag or double-tap
    const x0 = Math.max(0, px - 2);
    const y0 = Math.max(0, py - 2);
    const w = Math.min(5, this.canvas.width - x0);
    const h = Math.min(5, this.canvas.height - y0);

    this.gl.bindFramebuffer(this.gl.FRAMEBUFFER, null);
    this.gl.readPixels(x0, y0, w, h, this.gl.RGBA, this.gl.UNSIGNED_BYTE, this.pixelBuf);
    const total = w * h;
    for (let i = 0; i < total; i += 1) {
      if (this.pixelBuf[i * 4 + 3] >= alphaThreshold) {
        return true;
      }
    }
    return false;
  }

  dispose(): void {
    const gl = this.gl;
    for (const tex of this.textures) {
      gl.deleteTexture(tex);
    }
    this.textures.length = 0;
    gl.deleteFramebuffer(this.maskFbo);
    gl.deleteTexture(this.maskTexture);
    gl.deleteBuffer(this.posBuffer);
    gl.deleteBuffer(this.uvBuffer);
    gl.deleteBuffer(this.idxBuffer);
    gl.deleteVertexArray(this.vao);
    gl.deleteProgram(this.mainProgram);
    gl.deleteProgram(this.maskProgram);
  }
}
