import { clipboard, nativeImage } from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import {
  MAX_IMAGE_ATTACHMENT_BYTES,
  MAX_TEXT_ATTACHMENT_CHARS,
  detectImageMimeType,
  detectTextMimeType,
  truncateTextSafely,
  type PendingAttachment
} from '../shared/attachments';
import type { ClipboardReadResult, LocalFilesReadResult } from '../shared/ipc';

let attSeq = 0;
function nextAttachmentUid(prefix: string): string {
  attSeq += 1;
  return `${prefix}-${Date.now()}-${attSeq}`;
}

function formatByteSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function readClipboardAsAttachment(): ClipboardReadResult {
  const image = clipboard.readImage();
  if (!image.isEmpty()) {
    const pngBuf = image.toPNG();
    if (pngBuf.byteLength > MAX_IMAGE_ATTACHMENT_BYTES) {
      return {
        ok: false,
        error: `剪贴板图片过大（${formatByteSize(pngBuf.byteLength)}），上限 8 MB`
      };
    }
    const base64 = pngBuf.toString('base64');
    const size = image.getSize();
    return {
      ok: true,
      attachment: {
        uid: nextAttachmentUid('clip-img'),
        type: 'clipboard',
        name: '剪贴板图片.png',
        mime_type: 'image/png',
        data: base64,
        previewUrl: `data:image/png;base64,${base64}`,
        summary: `${size.width}×${size.height}`
      }
    };
  }

  const rawText = clipboard.readText();
  if (rawText && rawText.trim().length > 0) {
    const { text, truncated } = truncateTextSafely(rawText, MAX_TEXT_ATTACHMENT_CHARS);
    return {
      ok: true,
      attachment: {
        uid: nextAttachmentUid('clip-txt'),
        type: 'clipboard',
        name: '剪贴板文本.txt',
        mime_type: 'text/plain',
        data: text,
        summary: truncated ? `${rawText.length} 字（已截断）` : `${rawText.length} 字`
      }
    };
  }

  return {
    ok: false,
    error: '剪贴板当前为空'
  };
}

const SENSITIVE_BASENAMES = new Set([
  'settings.toml',
  'persona.custom.json',
  '.env',
  '.npmrc',
  '.pypirc',
  '.netrc',
  'credentials.json',
  'client_secret.json'
]);

const ALLOWED_ENV_TEMPLATES = new Set(['.env.example', '.env.sample', '.env.template']);

const SENSITIVE_EXTENSIONS = new Set([
  '.pem',
  '.key',
  '.pfx',
  '.p12',
  '.kdbx',
  '.jks',
  '.keystore'
]);

const SENSITIVE_SSH_PREFIXES = ['id_rsa', 'id_ed25519', 'id_ecdsa', 'id_dsa'];

export function isSensitiveLocalFilePath(resolvedPath: string): boolean {
  const lowerName = path.basename(resolvedPath).trim().toLowerCase();
  if (!lowerName) return false;
  if (SENSITIVE_BASENAMES.has(lowerName)) return true;
  if (lowerName.startsWith('.env.') && !ALLOWED_ENV_TEMPLATES.has(lowerName)) {
    return true;
  }
  for (const prefix of SENSITIVE_SSH_PREFIXES) {
    if (lowerName === prefix || lowerName.startsWith(`${prefix}.`) || lowerName.startsWith(`${prefix}_`)) {
      return true;
    }
  }
  const ext = path.extname(lowerName);
  if (ext && SENSITIVE_EXTENSIONS.has(ext)) {
    return true;
  }
  return false;
}

export function readLocalFilesAsAttachments(filePaths: string[]): LocalFilesReadResult {
  const attachments: PendingAttachment[] = [];
  const warnings: string[] = [];

  for (const rawPath of filePaths) {
    if (!rawPath || typeof rawPath !== 'string') continue;
    const resolved = path.resolve(rawPath);
    const name = path.basename(resolved);

    if (isSensitiveLocalFilePath(resolved)) {
      warnings.push(`已拦截敏感凭据或密钥文件：${name}`);
      continue;
    }

    let stat: fs.Stats;
    try {
      stat = fs.statSync(resolved);
    } catch {
      warnings.push(`无法读取文件：${name}`);
      continue;
    }

    if (!stat.isFile()) {
      warnings.push(`暂不支持拖入文件夹：${name}`);
      continue;
    }

    const imageMime = detectImageMimeType(name);
    if (imageMime) {
      if (stat.size > MAX_IMAGE_ATTACHMENT_BYTES) {
        warnings.push(`图片 ${name} 超过 8 MB 上限，已跳过`);
        continue;
      }
      try {
        const buf = fs.readFileSync(resolved);
        const base64 = buf.toString('base64');
        attachments.push({
          uid: nextAttachmentUid('file-img'),
          type: 'file',
          name,
          mime_type: imageMime,
          data: base64,
          previewUrl: `data:${imageMime};base64,${base64}`,
          summary: formatByteSize(stat.size)
        });
      } catch {
        warnings.push(`读取图片失败：${name}`);
      }
      continue;
    }

    const textMime = detectTextMimeType(name);
    if (textMime) {
      try {
        // Read up to 2 MB raw bytes before UTF-8 decode + char cap to guard against giant logs
        const maxBytes = 2 * 1024 * 1024;
        const fd = fs.openSync(resolved, 'r');
        let rawText: string;
        try {
          const readLen = Math.min(stat.size, maxBytes);
          const buf = Buffer.alloc(readLen);
          fs.readSync(fd, buf, 0, readLen, 0);
          rawText = buf.toString('utf8');
        } finally {
          fs.closeSync(fd);
        }

        if (rawText.trim().length === 0) {
          warnings.push(`文本文件 ${name} 为空，已跳过`);
          continue;
        }

        const { text, truncated } = truncateTextSafely(rawText, MAX_TEXT_ATTACHMENT_CHARS);
        const byteTruncated = stat.size > maxBytes;
        attachments.push({
          uid: nextAttachmentUid('file-txt'),
          type: 'file',
          name,
          mime_type: textMime,
          data: text,
          summary:
            truncated || byteTruncated
              ? `${formatByteSize(stat.size)}（已截断）`
              : formatByteSize(stat.size)
        });
      } catch {
        warnings.push(`读取文本文件失败：${name}`);
      }
      continue;
    }

    warnings.push(`暂不支持该文件类型：${name}`);
  }

  return { attachments, warnings };
}

export function createScreenshotAttachmentFromImage(
  image: Electron.NativeImage
): PendingAttachment {
  const pngBuf = image.toPNG();
  const base64 = pngBuf.toString('base64');
  const size = image.getSize();
  return {
    uid: nextAttachmentUid('shot'),
    type: 'screenshot',
    name: '屏幕截图.png',
    mime_type: 'image/png',
    data: base64,
    previewUrl: `data:image/png;base64,${base64}`,
    summary: `${size.width}×${size.height}`
  };
}

export function cropCapturedImage(
  fullImage: Electron.NativeImage,
  cssRect: { x: number; y: number; width: number; height: number },
  scaleFactor: number
): Electron.NativeImage {
  const fullSize = fullImage.getSize();
  const sx = Math.max(0, Math.round(cssRect.x * scaleFactor));
  const sy = Math.max(0, Math.round(cssRect.y * scaleFactor));
  const sw = Math.max(1, Math.min(fullSize.width - sx, Math.round(cssRect.width * scaleFactor)));
  const sh = Math.max(1, Math.min(fullSize.height - sy, Math.round(cssRect.height * scaleFactor)));
  if (sw <= 2 || sh <= 2) {
    return nativeImage.createEmpty();
  }
  return fullImage.crop({ x: sx, y: sy, width: sw, height: sh });
}

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * Anchors the floating input window cleanly beneath Kurisu's main window,
 * falling back to left/right side if bottom space is tight, always clamped inside workArea.
 */
export function computeInputWindowBounds(
  mainBounds: Rect,
  workArea: Rect,
  inputWidth: number,
  inputHeight: number
): Rect {
  const margin = 10;
  const belowY = mainBounds.y + mainBounds.height + margin;
  const maxY = workArea.y + workArea.height - inputHeight - margin;
  const minX = workArea.x + margin;
  const maxX = workArea.x + workArea.width - inputWidth - margin;

  let x = Math.round(mainBounds.x + (mainBounds.width - inputWidth) * 0.5);
  let y = Math.round(belowY);

  if (belowY > maxY) {
    // Prefer placing beside Kurisu on the left if room allows; otherwise pin cleanly at bottom
    const leftX = mainBounds.x - inputWidth - margin;
    const rightX = mainBounds.x + mainBounds.width + margin;
    if (leftX >= minX) {
      x = Math.round(leftX);
      y = Math.round(mainBounds.y + mainBounds.height - inputHeight - 16);
    } else if (rightX <= maxX) {
      x = Math.round(rightX);
      y = Math.round(mainBounds.y + mainBounds.height - inputHeight - 16);
    } else {
      y = Math.round(maxY);
    }
  }

  x = Math.max(minX, Math.min(maxX, x));
  y = Math.max(workArea.y + margin, Math.min(maxY, y));

  return { x, y, width: inputWidth, height: inputHeight };
}
