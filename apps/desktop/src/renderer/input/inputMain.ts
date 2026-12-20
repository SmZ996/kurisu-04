import './input.css';
import {
  LONG_PASTE_THRESHOLD_CHARS,
  MAX_TEXT_ATTACHMENT_CHARS,
  toWireAttachment,
  truncateTextSafely,
  type PendingAttachment
} from '../../shared/attachments';
import type { KurisuDesktopBridge } from '../../shared/ipc';
import { t, type SupportedLocale } from '../../shared/i18n';

declare global {
  interface Window {
    kurisuDesktop?: KurisuDesktopBridge;
  }
}

const MAX_ATTACHMENTS = 5;

function initInputWindow(): void {
  const desktop = window.kurisuDesktop;
  const cardEl = document.getElementById('input-card') as HTMLDivElement;
  const stripEl = document.getElementById('attachment-strip') as HTMLDivElement;
  const textarea = document.getElementById('chat-textarea') as HTMLTextAreaElement;
  const btnMicPtt = document.getElementById('btn-mic-ptt') as HTMLButtonElement | null;
  const btnScreenshot = document.getElementById('btn-screenshot') as HTMLButtonElement;
  const btnClipboard = document.getElementById('btn-clipboard') as HTMLButtonElement;
  const btnSend = document.getElementById('btn-send') as HTMLButtonElement;
  const btnCloseInput = document.getElementById('btn-close-input') as HTMLButtonElement | null;
  const btnCancelInput = document.getElementById('btn-cancel-input') as HTMLButtonElement | null;
  const statusHintEl = document.getElementById('status-hint') as HTMLSpanElement;
  const gripEl = document.querySelector('.input-drag-grip') as HTMLSpanElement | null;

  let currentLocale: SupportedLocale = 'zh-CN';
  let attachments: PendingAttachment[] = [];
  let hintTimer: number | null = null;
  let pasteSeq = 0;

  function applyLocale(locale: SupportedLocale): void {
    currentLocale = locale;
    if (gripEl) {
      gripEl.textContent = t(locale, 'input.grip');
      gripEl.title = t(locale, 'input.gripTitle');
    }
    if (btnCloseInput) btnCloseInput.title = t(locale, 'input.closeTitle');
    textarea.placeholder = t(locale, 'input.placeholder');
    if (btnMicPtt) {
      btnMicPtt.textContent = t(locale, 'input.pttBtn');
      btnMicPtt.title = t(locale, 'input.pttTitle');
    }
    btnScreenshot.textContent = t(locale, 'input.screenshot');
    btnClipboard.textContent = t(locale, 'input.clipboard');
    if (btnCancelInput) btnCancelInput.textContent = t(locale, 'input.cancel');
    btnSend.textContent = t(locale, 'input.send');
    renderAttachments();
  }

  if (desktop) {
    void desktop.getLocaleSettings().then((v) => applyLocale(v.locale));
    desktop.onLocaleChanged((v) => applyLocale(v.locale));
  }

  function showHint(text: string): void {
    statusHintEl.textContent = text;
    if (hintTimer !== null) clearTimeout(hintTimer);
    if (text) {
      hintTimer = window.setTimeout(() => {
        statusHintEl.textContent = '';
        hintTimer = null;
      }, 3200);
    }
  }

  function updateSendButtonState(): void {
    const hasText = textarea.value.trim().length > 0;
    const hasDraft = hasText || attachments.length > 0;
    btnSend.disabled = !hasDraft;
    desktop?.setInputDraftActive(hasDraft);
  }

  function renderAttachments(): void {
    stripEl.innerHTML = '';
    if (attachments.length === 0) {
      stripEl.classList.add('hidden');
      updateSendButtonState();
      return;
    }

    stripEl.classList.remove('hidden');
    for (const att of attachments) {
      const chip = document.createElement('div');
      chip.className = 'att-chip';

      if (att.previewUrl) {
        const img = document.createElement('img');
        img.className = 'att-thumb';
        img.src = att.previewUrl;
        img.alt = att.name ?? '图片';
        chip.appendChild(img);
      } else {
        const badge = document.createElement('span');
        badge.className = 'att-kind';
        badge.textContent =
          att.type === 'screenshot' ? '截图' : att.type === 'clipboard' ? '剪贴板' : '文件';
        chip.appendChild(badge);
      }

      const meta = document.createElement('div');
      meta.className = 'att-meta';
      const nameEl = document.createElement('span');
      nameEl.className = 'att-name';
      nameEl.textContent =
        att.name ?? (att.type === 'screenshot' ? '屏幕截图.png' : '附件');
      meta.appendChild(nameEl);

      if (att.summary) {
        const sumEl = document.createElement('span');
        sumEl.className = 'att-summary';
        sumEl.textContent = att.summary;
        meta.appendChild(sumEl);
      }

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'att-remove';
      removeBtn.textContent = '×';
      removeBtn.title = t(currentLocale, 'input.removeAttach');
      removeBtn.addEventListener('click', () => {
        attachments = attachments.filter((item) => item.uid !== att.uid);
        renderAttachments();
        textarea.focus();
      });

      chip.append(meta, removeBtn);
      stripEl.appendChild(chip);
    }

    updateSendButtonState();
  }

  function appendAttachments(incoming: PendingAttachment[], warnings?: string[]): void {
    if (incoming.length > 0) {
      const room = Math.max(0, MAX_ATTACHMENTS - attachments.length);
      if (room === 0) {
        showHint(`最多同时附带 ${MAX_ATTACHMENTS} 个附件`);
      } else {
        attachments = [...attachments, ...incoming.slice(0, room)];
        if (incoming.length > room) {
          showHint(`已达到 ${MAX_ATTACHMENTS} 个附件上限`);
        }
        renderAttachments();
      }
    }
    if (warnings && warnings.length > 0) {
      showHint(warnings[0]);
    }
  }

  function submitCurrentMessage(): void {
    const trimmed = textarea.value.trim();
    if (!trimmed && attachments.length === 0) return;

    const wireAttachments = attachments.map((att) => toWireAttachment(att));
    desktop?.submitChat({
      text: trimmed,
      attachments: wireAttachments
    });

    textarea.value = '';
    attachments = [];
    renderAttachments();
    showHint('');
  }

  textarea.addEventListener('input', () => {
    updateSendButtonState();
  });

  // IME-safe Enter to send, Shift+Enter for newline, Esc to close and return focus
  textarea.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      desktop?.hideInputWindow();
      return;
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submitCurrentMessage();
    }
  });

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !e.isComposing) {
      e.preventDefault();
      desktop?.hideInputWindow();
    }
  });

  // Ctrl+V inside textarea: turn pasted images or long text (>300 chars) into attachment chips
  textarea.addEventListener('paste', async (e) => {
    const dt = e.clipboardData;
    if (!dt) return;

    const hasImage = Array.from(dt.items).some((item) => item.type.startsWith('image/'));
    if (hasImage && desktop) {
      e.preventDefault();
      const res = await desktop.readClipboardAttachment();
      if (res.ok && res.attachment) {
        appendAttachments([res.attachment]);
      } else if (res.error) {
        showHint(res.error);
      }
      return;
    }

    const plainText = dt.getData('text/plain');
    if (plainText && plainText.length > LONG_PASTE_THRESHOLD_CHARS) {
      e.preventDefault();
      const { text, truncated } = truncateTextSafely(plainText, MAX_TEXT_ATTACHMENT_CHARS);
      pasteSeq += 1;
      appendAttachments([
        {
          uid: `paste-txt-${Date.now()}-${pasteSeq}`,
          type: 'clipboard',
          name: '剪贴板文本.txt',
          mime_type: 'text/plain',
          data: text,
          summary: truncated ? `${plainText.length} 字（已截断）` : `${plainText.length} 字`
        }
      ]);
    }
  });

  btnClipboard.addEventListener('click', async () => {
    if (!desktop) return;
    const res = await desktop.readClipboardAttachment();
    if (res.ok && res.attachment) {
      appendAttachments([res.attachment]);
    } else if (res.error) {
      showHint(res.error);
    }
    textarea.focus();
  });

  btnScreenshot.addEventListener('click', () => {
    void desktop?.startScreenshotCapture();
  });

  if (btnMicPtt && desktop) {
    let micHolding = false;
    const stopHolding = () => {
      if (!micHolding) return;
      micHolding = false;
      btnMicPtt.classList.remove('recording');
      btnMicPtt.textContent = '按住说话';
      desktop.sendSttPttCommand('stop');
      showHint('已发送语音识别');
    };

    btnMicPtt.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      micHolding = true;
      btnMicPtt.classList.add('recording');
      btnMicPtt.textContent = '松手发送';
      desktop.sendSttPttCommand('start');
      showHint('倾听中…');
    });

    window.addEventListener('pointerup', stopHolding);
    window.addEventListener('pointercancel', stopHolding);
    window.addEventListener('blur', stopHolding);
  }

  btnSend.addEventListener('click', () => {
    submitCurrentMessage();
  });

  const dismissInputWindow = () => {
    desktop?.hideInputWindow();
  };
  btnCloseInput?.addEventListener('click', dismissInputWindow);
  btnCancelInput?.addEventListener('click', dismissInputWindow);

  // Clicking on the transparent margin outside `.input-card` also dismisses when empty
  document.getElementById('input-root')?.addEventListener('pointerdown', (e) => {
    if (e.target === e.currentTarget) {
      dismissInputWindow();
    }
  });

  // Drag & drop local files directly onto input card
  let dragDepth = 0;
  cardEl.addEventListener('dragenter', (e) => {
    e.preventDefault();
    dragDepth += 1;
    cardEl.classList.add('drag-active');
  });

  cardEl.addEventListener('dragover', (e) => {
    e.preventDefault();
    if (e.dataTransfer) {
      e.dataTransfer.dropEffect = 'copy';
    }
  });

  cardEl.addEventListener('dragleave', () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) {
      cardEl.classList.remove('drag-active');
    }
  });

  cardEl.addEventListener('drop', async (e) => {
    e.preventDefault();
    dragDepth = 0;
    cardEl.classList.remove('drag-active');
    if (!desktop || !e.dataTransfer?.files?.length) return;

    const paths: string[] = [];
    for (const file of Array.from(e.dataTransfer.files)) {
      const p = desktop.getPathForFile(file);
      if (p) paths.push(p);
    }
    if (paths.length === 0) {
      showHint('未能获取本地文件路径');
      return;
    }
    const result = await desktop.readLocalFiles(paths);
    appendAttachments(result.attachments, result.warnings);
    textarea.focus();
  });

  if (desktop) {
    desktop.onInputAttachmentsAdded(({ attachments: incoming, warnings }) => {
      appendAttachments(incoming, warnings);
      textarea.focus();
    });

    desktop.onInputFocus(() => {
      textarea.focus();
    });
  }

  textarea.focus();
}

initInputWindow();
