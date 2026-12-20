import './snip.css';
import type { KurisuDesktopBridge, SnipCropRect, SnipInitPayload } from '../../shared/ipc';
import { t, type SupportedLocale } from '../../shared/i18n';

declare global {
  interface Window {
    kurisuDesktop?: KurisuDesktopBridge;
  }
}

function initSnipOverlay(): void {
  const desktop = window.kurisuDesktop;
  const canvas = document.getElementById('snip-canvas') as HTMLCanvasElement;
  const hintEl = document.getElementById('snip-hint') as HTMLDivElement | null;
  const sizeBadge = document.getElementById('snip-size') as HTMLDivElement;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  function applyLocale(locale: SupportedLocale): void {
    document.title = t(locale, 'snip.title');
    if (hintEl) {
      hintEl.textContent = t(locale, 'snip.hint');
    }
  }

  if (desktop) {
    void desktop.getLocaleSettings().then((v) => applyLocale(v.locale));
    desktop.onLocaleChanged((v) => applyLocale(v.locale));
  }

  let bgImage: HTMLImageElement | null = null;
  let screenWidth = window.innerWidth;
  let screenHeight = window.innerHeight;
  let dragging = false;
  let startX = 0;
  let startY = 0;
  let curX = 0;
  let curY = 0;

  function getSelectionRect(): SnipCropRect {
    const x = Math.min(startX, curX);
    const y = Math.min(startY, curY);
    const width = Math.abs(curX - startX);
    const height = Math.abs(curY - startY);
    return { x, y, width, height };
  }

  function redraw(): void {
    const dpr = window.devicePixelRatio || 1;
    const w = window.innerWidth;
    const h = window.innerHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }

    ctx!.save();
    ctx!.scale(dpr, dpr);
    ctx!.clearRect(0, 0, w, h);

    if (bgImage) {
      ctx!.drawImage(bgImage, 0, 0, w, h);
    }

    // Dim entire screen
    ctx!.fillStyle = 'rgba(10, 12, 18, 0.48)';
    ctx!.fillRect(0, 0, w, h);

    if (dragging) {
      const rect = getSelectionRect();
      if (rect.width > 2 && rect.height > 2) {
        // Reveal crisp bright area inside selection
        ctx!.save();
        ctx!.beginPath();
        ctx!.rect(rect.x, rect.y, rect.width, rect.height);
        ctx!.clip();
        if (bgImage) {
          ctx!.drawImage(bgImage, 0, 0, w, h);
        }
        ctx!.restore();

        // Amadeus warm crimson border
        ctx!.strokeStyle = '#e57368';
        ctx!.lineWidth = 2;
        ctx!.strokeRect(rect.x + 1, rect.y + 1, Math.max(0, rect.width - 2), Math.max(0, rect.height - 2));

        sizeBadge.textContent = `${Math.round(rect.width)} × ${Math.round(rect.height)}`;
        sizeBadge.style.left = `${Math.min(w - 96, Math.max(8, rect.x))}px`;
        sizeBadge.style.top = `${rect.y > 32 ? rect.y - 28 : rect.y + 8}px`;
        sizeBadge.classList.remove('hidden');
      }
    } else {
      sizeBadge.classList.add('hidden');
    }

    ctx!.restore();
  }

  function cancel(): void {
    desktop?.completeSnipSelection(null);
  }

  canvas.addEventListener('pointerdown', (e) => {
    if (e.button === 2) {
      cancel();
      return;
    }
    if (e.button !== 0) return;
    dragging = true;
    startX = e.clientX;
    startY = e.clientY;
    curX = e.clientX;
    curY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
    redraw();
  });

  canvas.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    curX = e.clientX;
    curY = e.clientY;
    redraw();
  });

  canvas.addEventListener('pointerup', (e) => {
    if (!dragging || e.button !== 0) return;
    dragging = false;
    if (canvas.hasPointerCapture(e.pointerId)) {
      canvas.releasePointerCapture(e.pointerId);
    }
    const rect = getSelectionRect();
    if (rect.width >= 8 && rect.height >= 8) {
      desktop?.completeSnipSelection(rect);
    } else {
      redraw();
    }
  });

  canvas.addEventListener('dblclick', () => {
    desktop?.completeSnipSelection({
      x: 0,
      y: 0,
      width: screenWidth,
      height: screenHeight
    });
  });

  canvas.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    cancel();
  });

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      cancel();
    }
  });

  if (desktop) {
    desktop.onSnipInit((payload: SnipInitPayload) => {
      screenWidth = payload.screenWidth;
      screenHeight = payload.screenHeight;
      const img = new Image();
      img.onload = () => {
        bgImage = img;
        redraw();
      };
      img.src = payload.previewDataUrl;
    });
  }
}

initSnipOverlay();
