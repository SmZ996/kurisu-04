import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  isSensitiveLocalFilePath,
  readLocalFilesAsAttachments
} from '../src/main/passiveInput';

const DESKTOP_ROOT = path.resolve(__dirname, '..');

describe('P0 + P2 Electron Desktop Security Hardening', () => {
  it('enforces strict Content-Security-Policy with wasm-unsafe-eval across all 5 HTML windows', () => {
    const htmlFiles = ['index.html', 'input.html', 'settings.html', 'notebook.html', 'snip.html'];
    for (const file of htmlFiles) {
      const content = fs.readFileSync(path.resolve(DESKTOP_ROOT, file), 'utf8');
      expect(content, `${file} missing CSP meta tag`).toContain(
        'http-equiv="Content-Security-Policy"'
      );
      expect(content, `${file} must allow Cubism WebAssembly`).toContain(
        "script-src 'self' 'wasm-unsafe-eval'"
      );
      expect(content, `${file} must forbid unsafe-eval`).not.toContain("script-src 'self' 'unsafe-eval'");
      expect(content, `${file} must restrict connect-src to localhost 127.0.0.1`).toContain(
        'http://127.0.0.1:* ws://127.0.0.1:*'
      );
      expect(content).toContain("object-src 'none'");
      expect(content).toContain("base-uri 'none'");
    }
  });

  it('enables sandbox: true on every BrowserWindow and eliminates sandbox: false in main/index.ts', () => {
    const mainSource = fs.readFileSync(
      path.resolve(DESKTOP_ROOT, 'src/main/index.ts'),
      'utf8'
    );
    expect(mainSource).not.toContain('sandbox: false');
    const sandboxTrueMatches = mainSource.match(/sandbox:\s*true/g) ?? [];
    expect(sandboxTrueMatches.length).toBeGreaterThanOrEqual(5);
    expect(mainSource).toContain('isTrustedIpcSender');
    expect(mainSource).toContain('X-Kurisu-Token');
  });

  it('keeps preload script self-contained for Electron sandbox: true and gates dropped file paths', () => {
    const preloadTs = fs.readFileSync(
      path.resolve(DESKTOP_ROOT, 'src/preload/index.ts'),
      'utf8'
    );
    expect(preloadTs).toContain('authorizedDroppedPaths');
    expect(preloadTs).toContain('filterAuthorizedDroppedPaths');

    const compiledPreload = path.resolve(DESKTOP_ROOT, 'dist/preload/index.js');
    if (fs.existsSync(compiledPreload)) {
      const compiledJs = fs
        .readFileSync(compiledPreload, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .replace(/^\s*\/\/.*$/gm, '');
      // Sandboxed preload must NOT require("../shared/...") from disk
      expect(compiledJs).not.toMatch(/require\(["']\.\./);
    }
  });

  it('blocks sensitive credential & key files in readLocalFilesAsAttachments while allowing normal files', () => {
    expect(isSensitiveLocalFilePath('e:/Makise Kurisu/config/settings.toml')).toBe(true);
    expect(isSensitiveLocalFilePath('e:/Makise Kurisu/config/persona.custom.json')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/.env')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/.env.production')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/.ssh/id_rsa')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/.ssh/id_ed25519')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/server.key')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/cert.pem')).toBe(true);
    expect(isSensitiveLocalFilePath('C:/Users/demo/secrets.kdbx')).toBe(true);

    // Safe templates & ordinary user files remain allowed
    expect(isSensitiveLocalFilePath('C:/Users/demo/.env.example')).toBe(false);
    expect(isSensitiveLocalFilePath('e:/Makise Kurisu/config/settings.example.toml')).toBe(false);
    expect(isSensitiveLocalFilePath('C:/Users/demo/notes.md')).toBe(false);

    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kurisu-sec-test-'));
    try {
      const secretFile = path.join(tmpDir, 'settings.toml');
      const envFile = path.join(tmpDir, '.env');
      const safeFile = path.join(tmpDir, 'hello.md');
      fs.writeFileSync(secretFile, 'api_key = "sk-should-never-be-read"\n', 'utf8');
      fs.writeFileSync(envFile, 'OPENAI_API_KEY=sk-secret\n', 'utf8');
      fs.writeFileSync(safeFile, '# Lab Note\nEl Psy Kongroo\n', 'utf8');

      const res = readLocalFilesAsAttachments([secretFile, envFile, safeFile]);
      expect(res.attachments).toHaveLength(1);
      expect(res.attachments[0].name).toBe('hello.md');
      expect(res.attachments[0].data).toContain('El Psy Kongroo');
      expect(res.warnings.some((w) => w.includes('settings.toml'))).toBe(true);
      expect(res.warnings.some((w) => w.includes('.env'))).toBe(true);
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
