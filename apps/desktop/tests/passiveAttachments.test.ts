import fs from 'node:fs';
import path from 'node:path';
import Ajv2020 from 'ajv/dist/2020';
import { describe, expect, it } from 'vitest';
import {
  MAX_TEXT_ATTACHMENT_CHARS,
  detectImageMimeType,
  detectTextMimeType,
  stripDataUrlPrefix,
  toWireAttachment,
  truncateTextSafely,
  type PendingAttachment
} from '../src/shared/attachments';
import { buildUserChatMessage } from '../src/shared/protocol';

const REPO_ROOT = path.resolve(__dirname, '../../..');
const SCHEMA_PATH = path.resolve(REPO_ROOT, 'shared/ws-protocol.schema.json');
const schema = JSON.parse(fs.readFileSync(SCHEMA_PATH, 'utf8'));
const ajv = new Ajv2020({ allErrors: true, strict: false });
const validate = ajv.compile(schema);

describe('WP-2.3 Passive Perception Attachments & Ajv Draft 2020-12 Contract', () => {
  it('strips data: URL prefixes cleanly from screenshot and image attachments', () => {
    const rawB64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
    const withPrefix = `data:image/png;base64,${rawB64}`;

    expect(stripDataUrlPrefix(withPrefix)).toBe(rawB64);
    expect(stripDataUrlPrefix(rawB64)).toBe(rawB64);

    const pendingShot: PendingAttachment = {
      uid: 'shot-1',
      type: 'screenshot',
      name: '屏幕截图.png',
      mime_type: 'image/png',
      data: withPrefix,
      previewUrl: withPrefix,
      summary: '1920×1080'
    };

    const wire = toWireAttachment(pendingShot);
    expect(wire.data).toBe(rawB64);
    expect(wire.data.startsWith('data:')).toBe(false);
    expect('uid' in wire).toBe(false);
    expect('previewUrl' in wire).toBe(false);
    expect('summary' in wire).toBe(false);
  });

  it('validates user.chat with screenshot, clipboard (image & text), and file attachments against ws-protocol.schema.json', () => {
    const samplePngB64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

    const pendingList: PendingAttachment[] = [
      {
        uid: 'u-shot',
        type: 'screenshot',
        name: '屏幕截图.png',
        mime_type: 'image/png',
        data: `data:image/png;base64,${samplePngB64}`,
        previewUrl: `data:image/png;base64,${samplePngB64}`,
        summary: '800×600'
      },
      {
        uid: 'u-clip-img',
        type: 'clipboard',
        name: '剪贴板图片.png',
        mime_type: 'image/png',
        data: `data:image/png;base64,${samplePngB64}`,
        previewUrl: `data:image/png;base64,${samplePngB64}`
      },
      {
        uid: 'u-clip-txt',
        type: 'clipboard',
        name: '剪贴板文本.txt',
        mime_type: 'text/plain',
        data: 'TypeError: Cannot read properties of undefined'
      },
      {
        uid: 'u-file-code',
        type: 'file',
        name: 'server.py',
        mime_type: 'text/x-python',
        data: 'def hello():\n    return "ok"\n'
      },
      {
        uid: 'u-file-img',
        type: 'file',
        name: 'diagram.webp',
        mime_type: 'image/webp',
        data: samplePngB64
      }
    ];

    const msg = buildUserChatMessage('帮我看看这几个报错和截图', pendingList, {
      id: null,
      ts: null
    });

    // No null envelope keys
    expect('id' in msg).toBe(false);
    expect('ts' in msg).toBe(false);

    // Every image attachment must be pure base64 without data: prefix and without UI-only fields
    for (const att of msg.payload.attachments ?? []) {
      expect(att.data.startsWith('data:')).toBe(false);
      expect('uid' in att).toBe(false);
      expect('previewUrl' in att).toBe(false);
      expect('summary' in att).toBe(false);
      for (const val of Object.values(att)) {
        expect(val).not.toBeNull();
      }
    }

    const valid = validate(msg);
    expect(valid, JSON.stringify(validate.errors)).toBe(true);
  });

  it('allows empty text when sending attachment-only user.chat message', () => {
    const msg = buildUserChatMessage('', [
      {
        type: 'screenshot',
        mime_type: 'image/png',
        data: 'AAAA'
      }
    ]);
    expect(validate(msg), JSON.stringify(validate.errors)).toBe(true);
  });

  it('safely truncates oversized text attachments and detects file MIME types', () => {
    const huge = 'A'.repeat(MAX_TEXT_ATTACHMENT_CHARS + 5000);
    const { text, truncated } = truncateTextSafely(huge);
    expect(truncated).toBe(true);
    expect(text.length).toBeLessThanOrEqual(MAX_TEXT_ATTACHMENT_CHARS);
    expect(text).toContain('已截断');

    expect(detectImageMimeType('photo.PNG')).toBe('image/png');
    expect(detectImageMimeType('notes.md')).toBeNull();
    expect(detectTextMimeType('notes.md')).toBe('text/markdown');
    expect(detectTextMimeType('main.py')).toBe('text/x-python');
    expect(detectTextMimeType('archive.zip')).toBeNull();
  });
});
