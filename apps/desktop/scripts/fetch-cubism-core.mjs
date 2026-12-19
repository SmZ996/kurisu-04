#!/usr/bin/env node
/**
 * Fetches and verifies the official Live2D Cubism Web Core (Cubism 5.x)
 * into apps/desktop/public/vendor/live2dcubismcore.min.js.
 *
 * Also performs a real load check against assets/model/Kurisu04/Kurisu04.moc3
 * to guarantee MOC3 version 5 compatibility before Electron runs.
 */

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const desktopRoot = path.resolve(__dirname, '..');
const repoRoot = path.resolve(desktopRoot, '../..');

const CORE_URL = 'https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js';
const TARGET_PATH = path.resolve(desktopRoot, 'public/vendor/live2dcubismcore.min.js');
const MOC3_PATH = path.resolve(repoRoot, 'assets/model/Kurisu04/Kurisu04.moc3');

async function downloadCore() {
  fs.mkdirSync(path.dirname(TARGET_PATH), { recursive: true });
  console.log(`[fetch-cubism-core] Downloading ${CORE_URL} ...`);
  const res = await fetch(CORE_URL);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} ${res.statusText} while downloading Cubism Core`);
  }
  const buf = Buffer.from(await res.arrayBuffer());
  if (buf.byteLength < 50_000) {
    throw new Error(`Downloaded file too small (${buf.byteLength} bytes); refusing to save.`);
  }
  fs.writeFileSync(TARGET_PATH, buf);
  console.log(`[fetch-cubism-core] Saved ${buf.byteLength} bytes -> ${TARGET_PATH}`);
}

async function verifyCoreAndMoc3() {
  if (!fs.existsSync(TARGET_PATH)) {
    throw new Error(`Missing ${TARGET_PATH}`);
  }
  const coreCode = fs.readFileSync(TARGET_PATH, 'utf8');
  const sandbox = {
    console,
    Math,
    Date,
    ArrayBuffer,
    Uint8Array,
    Int8Array,
    Uint16Array,
    Int16Array,
    Uint32Array,
    Int32Array,
    Float32Array,
    Float64Array,
    DataView,
    TextDecoder,
    TextEncoder,
    WebAssembly,
    setTimeout,
    clearTimeout,
    atob: globalThis.atob,
    btoa: globalThis.btoa,
    URL: globalThis.URL,
    document: { currentScript: null },
    location: { href: 'http://localhost/' },
    navigator: { userAgent: 'node' },
    performance: globalThis.performance
  };
  sandbox.self = sandbox;
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;

  const ctx = vm.createContext(sandbox);
  vm.runInContext(coreCode, ctx, { filename: 'live2dcubismcore.min.js' });

  const core = ctx.Live2DCubismCore;
  if (!core || !core.Version || !core.Moc || !core.Model) {
    throw new Error('Live2DCubismCore global object not found after evaluating script.');
  }

  // Emscripten WASM initializes asynchronously on microtasks/timers.
  let rawVersion = 0;
  for (let attempt = 0; attempt < 40; attempt += 1) {
    try {
      rawVersion = core.Version.csmGetVersion();
      if (rawVersion > 0) break;
    } catch {
      // Wait for WASM runtime initialization
    }
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  if (!rawVersion) {
    throw new Error('Timed out waiting for Live2DCubismCore WASM runtime initialization.');
  }
  const major = (rawVersion >> 24) & 0xff;
  const minor = (rawVersion >> 16) & 0xff;
  const patch = rawVersion & 0xffff;
  const latestMocVersion = core.Version.csmGetLatestMocVersion();

  console.log(
    `[fetch-cubism-core] Live2DCubismCore version=${major}.${minor}.${patch}, latestMocVersion=${latestMocVersion}`
  );

  if (latestMocVersion < 5) {
    throw new Error(
      `Cubism Core only supports up to MOC3 v${latestMocVersion}, but Kurisu04.moc3 requires MOC3 v5!`
    );
  }

  if (fs.existsSync(MOC3_PATH)) {
    const mocBuf = fs.readFileSync(MOC3_PATH);
    const arrayBuffer = mocBuf.buffer.slice(mocBuf.byteOffset, mocBuf.byteOffset + mocBuf.byteLength);
    const moc = core.Moc.fromArrayBuffer(arrayBuffer);
    if (!moc) {
      throw new Error('Live2DCubismCore.Moc.fromArrayBuffer returned null for Kurisu04.moc3');
    }
    const mocVersion = core.Version.csmGetMocVersion(moc, arrayBuffer);
    const model = core.Model.fromMoc(moc);
    if (!model) {
      moc.release();
      throw new Error('Live2DCubismCore.Model.fromMoc returned null for Kurisu04.moc3');
    }
    console.log(
      `[fetch-cubism-core] Verified Kurisu04.moc3: mocVersion=${mocVersion}, params=${model.parameters.count}, parts=${model.parts.count}, drawables=${model.drawables.count}`
    );
    if (typeof model.release === 'function') model.release();
    else if (typeof model._release === 'function') model._release();
    if (typeof moc.release === 'function') moc.release();
    else if (typeof moc._release === 'function') moc._release();
  } else {
    console.warn(`[fetch-cubism-core] Warning: ${MOC3_PATH} not found; skipped real MOC3 load check.`);
  }
}

async function main() {
  const force = process.argv.includes('--force');
  if (force || !fs.existsSync(TARGET_PATH)) {
    await downloadCore();
  } else {
    console.log(`[fetch-cubism-core] Found existing ${TARGET_PATH}, verifying...`);
  }
  await verifyCoreAndMoc3();
  console.log('[fetch-cubism-core] OK: Cubism 5 Core ready.');
}

main().catch((err) => {
  console.error('[fetch-cubism-core] FAILED:', err);
  process.exit(1);
});
