import type { AttachmentPayload } from './protocol';

export const MAX_TEXT_ATTACHMENT_CHARS = 120_000;
export const MAX_IMAGE_ATTACHMENT_BYTES = 8 * 1024 * 1024;
export const LONG_PASTE_THRESHOLD_CHARS = 300;

export interface PendingAttachment extends AttachmentPayload {
  /** Local UI identifier for chip rendering/removal; stripped before WS send */
  uid: string;
  /** Optional small preview data URL (UI only; never sent over WS) */
  previewUrl?: string;
  /** Optional human-readable size/summary label (UI only; never sent over WS) */
  summary?: string;
}

const IMAGE_MIME_BY_EXT: Record<string, string> = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.bmp': 'image/bmp'
};

const TEXT_MIME_BY_EXT: Record<string, string> = {
  '.txt': 'text/plain',
  '.md': 'text/markdown',
  '.markdown': 'text/markdown',
  '.json': 'application/json',
  '.toml': 'text/plain',
  '.yaml': 'text/yaml',
  '.yml': 'text/yaml',
  '.ts': 'text/plain',
  '.tsx': 'text/plain',
  '.js': 'text/javascript',
  '.jsx': 'text/javascript',
  '.mjs': 'text/javascript',
  '.cjs': 'text/javascript',
  '.py': 'text/x-python',
  '.css': 'text/css',
  '.html': 'text/html',
  '.htm': 'text/html',
  '.xml': 'application/xml',
  '.csv': 'text/csv',
  '.log': 'text/plain',
  '.sql': 'text/plain',
  '.sh': 'text/plain',
  '.ps1': 'text/plain',
  '.bat': 'text/plain',
  '.c': 'text/plain',
  '.h': 'text/plain',
  '.cpp': 'text/plain',
  '.hpp': 'text/plain',
  '.cs': 'text/plain',
  '.go': 'text/plain',
  '.rs': 'text/plain',
  '.java': 'text/plain',
  '.ini': 'text/plain',
  '.cfg': 'text/plain',
  '.env': 'text/plain'
};

/**
 * Strips any `data:<mime>;base64,` prefix so WS payloads carry raw base64 only.
 */
export function stripDataUrlPrefix(value: string): string {
  const trimmed = value.trim();
  const match = /^data:[^;,]+;base64,/i.exec(trimmed);
  return match ? trimmed.slice(match[0].length) : trimmed;
}

export function getExtensionLower(fileName: string): string {
  const idx = fileName.lastIndexOf('.');
  return idx >= 0 ? fileName.slice(idx).toLowerCase() : '';
}

export function detectImageMimeType(fileName: string): string | null {
  return IMAGE_MIME_BY_EXT[getExtensionLower(fileName)] ?? null;
}

export function detectTextMimeType(fileName: string): string | null {
  return TEXT_MIME_BY_EXT[getExtensionLower(fileName)] ?? null;
}

export function truncateTextSafely(
  text: string,
  maxChars = MAX_TEXT_ATTACHMENT_CHARS
): { text: string; truncated: boolean } {
  if (text.length <= maxChars) {
    return { text, truncated: false };
  }
  const suffix = `\n\n[内容过长，已截断，共 ${text.length} 字符]`;
  const keep = Math.max(0, maxChars - suffix.length);
  return {
    text: text.slice(0, keep) + suffix,
    truncated: true
  };
}

/**
 * Strips UI-only fields (`uid`, `previewUrl`, `summary`) and ensures base64 payloads
 * never contain a `data:` URL prefix before sending in `user.chat`.
 */
export function toWireAttachment(att: PendingAttachment | AttachmentPayload): AttachmentPayload {
  const isImage =
    att.type === 'screenshot' ||
    (typeof att.mime_type === 'string' && att.mime_type.toLowerCase().startsWith('image/'));
  const cleanedData = isImage ? stripDataUrlPrefix(att.data) : att.data;

  const out: AttachmentPayload = {
    type: att.type,
    data: cleanedData
  };
  if (typeof att.mime_type === 'string' && att.mime_type.length > 0) {
    out.mime_type = att.mime_type;
  }
  if (typeof att.name === 'string' && att.name.length > 0) {
    out.name = att.name;
  }
  return out;
}
