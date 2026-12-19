/**
 * Non-focus-stealing streaming subtitle bubble anchored above Kurisu's head.
 * Supports incremental utterance chunks, smooth typewriter reveal, thinking indicator,
 * and automatic fade-out after linger timeout.
 */

export class BubbleOverlay {
  private readonly root: HTMLDivElement;
  private readonly textEl: HTMLDivElement;
  private readonly thinkingEl: HTMLDivElement;

  private activeUtteranceId: string | null = null;
  private fullText = '';
  private revealedCount = 0;
  private typewriterTimer: number | null = null;
  private hideTimer: number | null = null;
  private holdVisible = false;
  private pendingLingerMs = 5200;

  constructor(container: HTMLElement) {
    this.root = document.createElement('div');
    this.root.className = 'kurisu-bubble hidden';
    this.root.setAttribute('role', 'status');
    this.root.setAttribute('aria-live', 'polite');

    this.textEl = document.createElement('div');
    this.textEl.className = 'kurisu-bubble-text';

    this.thinkingEl = document.createElement('div');
    this.thinkingEl.className = 'kurisu-thinking-dots hidden';
    this.thinkingEl.innerHTML = '<span></span><span></span><span></span>';

    const tail = document.createElement('div');
    tail.className = 'kurisu-bubble-tail';

    this.root.appendChild(this.textEl);
    this.root.appendChild(this.thinkingEl);
    this.root.appendChild(tail);
    container.appendChild(this.root);
  }

  showThinking(): void {
    this.clearHideTimer();
    this.stopTypewriter();
    this.activeUtteranceId = null;
    this.fullText = '';
    this.revealedCount = 0;
    this.textEl.textContent = '';
    this.thinkingEl.classList.remove('hidden');
    this.root.classList.remove('hidden');
  }

  pushChunk(utteranceId: string, textChunk: string, isFinal?: boolean): void {
    this.clearHideTimer();
    this.thinkingEl.classList.add('hidden');

    if (this.activeUtteranceId !== utteranceId) {
      this.activeUtteranceId = utteranceId;
      this.fullText = textChunk;
      this.revealedCount = 0;
      this.textEl.textContent = '';
    } else {
      this.fullText += textChunk;
    }

    if (this.fullText.length === 0) {
      if (isFinal) this.scheduleHide(1200);
      return;
    }

    this.root.classList.remove('hidden');
    this.startTypewriter(isFinal ? 5200 : 7500);
  }

  isVisible(): boolean {
    return !this.root.classList.contains('hidden');
  }

  containsPoint(clientX: number, clientY: number): boolean {
    if (!this.isVisible()) return false;
    const rect = this.root.getBoundingClientRect();
    return (
      rect.width > 0 &&
      rect.height > 0 &&
      clientX >= rect.left &&
      clientX <= rect.right &&
      clientY >= rect.top &&
      clientY <= rect.bottom
    );
  }

  /**
   * Keeps the bubble visible while voice audio is still playing for the active utterance.
   * Once released (`hold = false`), schedules normal fade-out if typing has already finished.
   */
  setHoldVisible(hold: boolean): void {
    this.holdVisible = hold;
    if (hold) {
      this.clearHideTimer();
    } else if (this.isVisible() && this.typewriterTimer === null && this.fullText.length > 0) {
      this.scheduleHide(this.pendingLingerMs);
    }
  }

  hide(): void {
    this.holdVisible = false;
    this.clearHideTimer();
    this.stopTypewriter();
    this.root.classList.add('hidden');
  }

  private startTypewriter(lingerAfterDoneMs: number): void {
    this.pendingLingerMs = lingerAfterDoneMs;
    if (this.typewriterTimer !== null) return;
    this.typewriterTimer = window.setInterval(() => {
      if (this.revealedCount < this.fullText.length) {
        const remaining = this.fullText.length - this.revealedCount;
        const step = remaining > 24 ? 2 : 1;
        this.revealedCount = Math.min(this.fullText.length, this.revealedCount + step);
        this.textEl.textContent = this.fullText.slice(0, this.revealedCount);
      } else {
        this.stopTypewriter();
        if (!this.holdVisible) {
          this.scheduleHide(this.pendingLingerMs);
        }
      }
    }, 24);
  }

  private stopTypewriter(): void {
    if (this.typewriterTimer !== null) {
      clearInterval(this.typewriterTimer);
      this.typewriterTimer = null;
    }
  }

  private scheduleHide(delayMs: number): void {
    if (this.holdVisible) return;
    this.clearHideTimer();
    this.hideTimer = window.setTimeout(() => {
      this.hideTimer = null;
      if (!this.holdVisible) {
        this.root.classList.add('hidden');
      }
    }, delayMs);
  }

  private clearHideTimer(): void {
    if (this.hideTimer !== null) {
      clearTimeout(this.hideTimer);
      this.hideTimer = null;
    }
  }

  dispose(): void {
    this.clearHideTimer();
    this.stopTypewriter();
    this.root.remove();
  }
}
