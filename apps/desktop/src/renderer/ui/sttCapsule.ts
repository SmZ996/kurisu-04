/**
 * Non-focus-stealing, click-through auditory status capsule displayed cleanly below the bubble.
 * Shows "倾听中…" / live streaming STT transcript and auto-fades when idle.
 * Strictly uses textContent (zero innerHTML with untrusted text) and never intercepts mouse events.
 */

export class SttCapsule {
  private readonly root: HTMLDivElement;
  private readonly dotEl: HTMLSpanElement;
  private readonly labelEl: HTMLSpanElement;
  private hideTimer: number | null = null;

  constructor(container: HTMLElement) {
    this.root = document.createElement('div');
    this.root.className = 'kurisu-stt-capsule hidden';
    this.root.setAttribute('role', 'status');
    this.root.setAttribute('aria-live', 'polite');

    this.dotEl = document.createElement('span');
    this.dotEl.className = 'stt-capsule-dot';

    this.labelEl = document.createElement('span');
    this.labelEl.className = 'stt-capsule-text';

    this.root.append(this.dotEl, this.labelEl);
    container.appendChild(this.root);
  }

  showListening(label = '倾听中…'): void {
    this.clearHideTimer();
    this.root.className = 'kurisu-stt-capsule listening';
    this.labelEl.textContent = label;
  }

  showTranscript(text: string, isFinal: boolean): void {
    this.clearHideTimer();
    const cleaned = text.trim();
    if (!cleaned) {
      if (isFinal) this.scheduleHide(600);
      return;
    }
    this.root.className = `kurisu-stt-capsule ${isFinal ? 'final' : 'recognizing'}`;
    this.labelEl.textContent = cleaned;
    if (isFinal) {
      this.scheduleHide(1400);
    }
  }

  showNotice(text: string, durationMs = 2400): void {
    this.clearHideTimer();
    this.root.className = 'kurisu-stt-capsule notice';
    this.labelEl.textContent = text;
    this.scheduleHide(durationMs);
  }

  hide(): void {
    this.clearHideTimer();
    this.root.className = 'kurisu-stt-capsule hidden';
    this.labelEl.textContent = '';
  }

  private scheduleHide(ms: number): void {
    this.clearHideTimer();
    this.hideTimer = window.setTimeout(() => {
      this.hideTimer = null;
      this.hide();
    }, ms);
  }

  private clearHideTimer(): void {
    if (this.hideTimer !== null) {
      clearTimeout(this.hideTimer);
      this.hideTimer = null;
    }
  }

  dispose(): void {
    this.clearHideTimer();
    this.root.remove();
  }
}
