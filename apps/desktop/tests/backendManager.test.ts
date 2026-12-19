import http from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { PythonBackendManager } from '../src/main/backendManager';

function startMockHealthServer(): Promise<{ url: string; close: () => Promise<void> }> {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      if (req.url === '/health') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ status: 'ok' }));
        return;
      }
      res.writeHead(404);
      res.end();
    });
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address() as AddressInfo;
      resolve({
        url: `http://127.0.0.1:${addr.port}/health`,
        close: () =>
          new Promise((resClose) => {
            server.close(() => resClose());
          })
      });
    });
  });
}

describe('PythonBackendManager', () => {
  it('reuses an already-running external backend and never kills it on stop()', async () => {
    const srv = await startMockHealthServer();
    try {
      const statuses: string[] = [];
      const mgr = new PythonBackendManager({
        repoRoot: path.resolve(__dirname, '../../..'),
        healthUrl: srv.url,
        probeTimeoutMs: 500,
        onStatusChange: (s) => statuses.push(s)
      });

      const status = await mgr.ensureStarted();
      expect(status).toBe('external');
      expect(mgr.hasManagedProcess()).toBe(false);
      expect(mgr.getManagedPid()).toBeNull();
      expect(statuses).toEqual(['starting', 'external']);

      await mgr.stop();
      // External server must still respond healthy after manager stop()
      expect(await mgr.probeHealth()).toBe(true);
    } finally {
      await srv.close();
    }
  });

  it('reports disconnected gracefully when backend is offline and python candidates are missing', async () => {
    const mgr = new PythonBackendManager({
      repoRoot: path.resolve(__dirname, '../../..'),
      healthUrl: 'http://127.0.0.1:1/health',
      pythonCandidates: ['Z:\\__nonexistent__\\python.exe'],
      probeTimeoutMs: 200
    });

    const status = await mgr.ensureStarted();
    expect(status).toBe('disconnected');
    expect(mgr.hasManagedProcess()).toBe(false);
    expect(mgr.getLastError()).toContain('Python executable not found');
  });
});
