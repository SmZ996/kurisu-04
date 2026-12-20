/**
 * Lightweight, non-focus-stealing confirmation bar for fullscreen game / focus mode prompts.
 * Displays [F8] Yes / [F9] No hints, a live countdown bar, and emits user.confirm_reply
 * either via global F8/F9 shortcut or mouse click.
 */

import type { AssistantConfirmPromptMessage, ConfirmChoice } from '../../shared/protocol';
import { t, type SupportedLocale } from '../../shared/i18n';

export interface ConfirmBarOptions {
  container: HTMLElement;
  onReply: (promptId: string, choice: ConfirmChoice, rememberForApp: boolean) => void;
  onShortcutsActiveChange: (active: boolean, promptId?: string) => void;
}

export const TOOL_CONFIRM_PROMPT_PREFIX = 'tool_confirm_';
export const DEFAULT_REMEMBER_LABEL = '记住该应用的偏好';
export const TOOL_CONFIRM_REMEMBER_LABEL = '本次运行对该目录免重复确认';

export function isToolConfirmPromptId(promptId: string): boolean {
  return typeof promptId === 'string' && promptId.startsWith(TOOL_CONFIRM_PROMPT_PREFIX);
}

export class ConfirmBar {
  private readonly root: HTMLDivElement;
  private readonly appTagEl: HTMLSpanElement;
  private readonly textEl: HTMLDivElement;
  private readonly yesBtn: HTMLButtonElement;
  private readonly noBtn: HTMLButtonElement;
  private readonly rememberCheckbox: HTMLInputElement;
  private readonly rememberLabelEl: HTMLSpanElement;
  private readonly progressFillEl: HTMLDivElement;

  private readonly onReply: ConfirmBarOptions['onReply'];
  private readonly onShortcutsActiveChange: ConfirmBarOptions['onShortcutsActiveChange'];

  private activePrompt: AssistantConfirmPromptMessage['payload'] | null = null;
  private toolConfirmMode = false;
  private locale: SupportedLocale = 'zh-CN';
  private countdownTimer: number | null = null;
  private expiresAt = 0;

  constructor(options: ConfirmBarOptions) {
    this.onReply = options.onReply;
    this.onShortcutsActiveChange = options.onShortcutsActiveChange;

    this.root = document.createElement('div');
    this.root.className = 'kurisu-confirm hidden interactive-zone';

    const header = document.createElement('div');
    header.className = 'kurisu-confirm-header';
    this.appTagEl = document.createElement('span');
    this.appTagEl.className = 'kurisu-confirm-app';
    header.appendChild(this.appTagEl);

    this.textEl = document.createElement('div');
    this.textEl.className = 'kurisu-confirm-text';

    const actions = document.createElement('div');
    actions.className = 'kurisu-confirm-actions';

    this.yesBtn = document.createElement('button');
    this.yesBtn.type = 'button';
    this.yesBtn.className = 'kurisu-confirm-btn yes';
    this.yesBtn.addEventListener('click', () => this.resolve('yes'));

    this.noBtn = document.createElement('button');
    this.noBtn.type = 'button';
    this.noBtn.className = 'kurisu-confirm-btn no';
    this.noBtn.addEventListener('click', () => this.resolve('no'));

    actions.appendChild(this.yesBtn);
    actions.appendChild(this.noBtn);

    const footer = document.createElement('label');
    footer.className = 'kurisu-confirm-remember';
    this.rememberCheckbox = document.createElement('input');
    this.rememberCheckbox.type = 'checkbox';
    this.rememberLabelEl = document.createElement('span');
    this.rememberLabelEl.textContent = DEFAULT_REMEMBER_LABEL;
    footer.appendChild(this.rememberCheckbox);
    footer.appendChild(this.rememberLabelEl);

    const progressTrack = document.createElement('div');
    progressTrack.className = 'kurisu-confirm-progress';
    this.progressFillEl = document.createElement('div');
    this.progressFillEl.className = 'kurisu-confirm-progress-fill';
    progressTrack.appendChild(this.progressFillEl);

    this.root.appendChild(header);
    this.root.appendChild(this.textEl);
    this.root.appendChild(actions);
    this.root.appendChild(footer);
    this.root.appendChild(progressTrack);
    options.container.appendChild(this.root);
  }

  setLocale(locale: SupportedLocale): void {
    this.locale = locale;
    this.rememberLabelEl.textContent = this.toolConfirmMode
      ? t(this.locale, 'confirm.rememberTool')
      : t(this.locale, 'confirm.rememberApp');
    if (this.activePrompt && !this.activePrompt.app_name) {
      this.appTagEl.textContent = this.toolConfirmMode
        ? t(this.locale, 'confirm.toolApp')
        : t(this.locale, 'confirm.defaultApp');
    }
  }

  isVisible(): boolean {
    return this.activePrompt !== null;
  }

  isToolConfirmMode(): boolean {
    return this.toolConfirmMode;
  }

  containsPoint(clientX: number, clientY: number): boolean {
    if (!this.activePrompt) return false;
    const rect = this.root.getBoundingClientRect();
    return (
      clientX >= rect.left &&
      clientX <= rect.right &&
      clientY >= rect.top &&
      clientY <= rect.bottom
    );
  }

  show(payload: AssistantConfirmPromptMessage['payload']): void {
    this.clearTimer();
    this.activePrompt = payload;
    this.toolConfirmMode = isToolConfirmPromptId(payload.prompt_id);
    if (this.toolConfirmMode) {
      this.root.classList.add('tool-confirm');
      this.appTagEl.textContent = payload.app_name || t(this.locale, 'confirm.toolApp');
      this.rememberLabelEl.textContent = t(this.locale, 'confirm.rememberTool');
    } else {
      this.root.classList.remove('tool-confirm');
      this.appTagEl.textContent = payload.app_name || t(this.locale, 'confirm.defaultApp');
      this.rememberLabelEl.textContent = t(this.locale, 'confirm.rememberApp');
    }
    this.textEl.textContent = payload.text;
    this.yesBtn.textContent = payload.yes_label;
    this.noBtn.textContent = payload.no_label;
    this.rememberCheckbox.checked = false;
    this.progressFillEl.style.width = '100%';
    this.root.classList.remove('hidden');

    this.onShortcutsActiveChange(true, payload.prompt_id);

    const totalMs = Math.max(1000, payload.timeout_sec * 1000);
    this.expiresAt = Date.now() + totalMs;

    this.countdownTimer = window.setInterval(() => {
      if (!this.activePrompt) {
        this.clearTimer();
        return;
      }
      const remaining = Math.max(0, this.expiresAt - Date.now());
      const ratio = remaining / totalMs;
      this.progressFillEl.style.width = `${(ratio * 100).toFixed(1)}%`;
      if (remaining <= 0) {
        this.resolve(this.activePrompt.default_choice);
      }
    }, 100);
  }

  resolveFromShortcut(choice: ConfirmChoice): void {
    if (!this.activePrompt) return;
    this.resolve(choice);
  }

  private resolve(choice: ConfirmChoice): void {
    const prompt = this.activePrompt;
    if (!prompt) return;
    const remember = this.rememberCheckbox.checked;

    this.clearTimer();
    this.activePrompt = null;
    this.toolConfirmMode = false;
    this.root.classList.remove('tool-confirm');
    this.root.classList.add('hidden');
    this.onShortcutsActiveChange(false, prompt.prompt_id);
    this.onReply(prompt.prompt_id, choice, remember);
  }

  dismiss(): void {
    if (!this.activePrompt) return;
    const promptId = this.activePrompt.prompt_id;
    this.clearTimer();
    this.activePrompt = null;
    this.toolConfirmMode = false;
    this.root.classList.remove('tool-confirm');
    this.root.classList.add('hidden');
    this.onShortcutsActiveChange(false, promptId);
  }

  private clearTimer(): void {
    if (this.countdownTimer !== null) {
      clearInterval(this.countdownTimer);
      this.countdownTimer = null;
    }
  }

  dispose(): void {
    this.dismiss();
    this.root.remove();
  }
}
