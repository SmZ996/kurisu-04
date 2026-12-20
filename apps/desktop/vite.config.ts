import { defineConfig } from 'vite';
import path from 'node:path';

export default defineConfig({
  root: __dirname,
  base: './',
  publicDir: path.resolve(__dirname, 'public'),
  resolve: {
    alias: {
      '@shared': path.resolve(__dirname, 'src/shared'),
      '@repo-shared': path.resolve(__dirname, '../../shared')
    }
  },
  build: {
    outDir: path.resolve(__dirname, 'dist/renderer'),
    emptyOutDir: true,
    target: 'es2022',
    sourcemap: true,
    rollupOptions: {
      input: {
        main: path.resolve(__dirname, 'index.html'),
        input: path.resolve(__dirname, 'input.html'),
        snip: path.resolve(__dirname, 'snip.html'),
        settings: path.resolve(__dirname, 'settings.html'),
        notebook: path.resolve(__dirname, 'notebook.html')
      }
    }
  },
  server: {
    port: 5173,
    strictPort: true,
    fs: {
      allow: [path.resolve(__dirname, '../..')]
    }
  }
});
