import fs from 'node:fs';
import path from 'node:path';
import Ajv2020 from 'ajv/dist/2020';
import { describe, expect, it } from 'vitest';
import {
  EXPRESSION_LIST,
  MOTION_LIST,
  buildSystemToggleMessage,
  buildUserChatMessage,
  buildUserConfirmReplyMessage,
  buildUserTouchMessage,
  sanitizeOutboundObject
} from '../src/shared/protocol';

const REPO_ROOT = path.resolve(__dirname, '../../..');
const SCHEMA_PATH = path.resolve(REPO_ROOT, 'shared/ws-protocol.schema.json');
const MODEL3_PATH = path.resolve(REPO_ROOT, 'assets/model/Kurisu04/Kurisu04.model3.json');

const schema = JSON.parse(fs.readFileSync(SCHEMA_PATH, 'utf8'));
const ajv = new Ajv2020({ allErrors: true, strict: false });
const validate = ajv.compile(schema);

describe('WebSocket Protocol Contract (Ajv Draft 2020-12)', () => {
  it('aligns 10 expressions and 26 motions 100% with Kurisu04.model3.json', () => {
    const model3 = JSON.parse(fs.readFileSync(MODEL3_PATH, 'utf8')) as {
      FileReferences: {
        Expressions: Array<{ Name: string; File: string }>;
        Motions: Record<string, Array<{ File: string }>>;
      };
    };

    const modelExpressions = model3.FileReferences.Expressions.map((e) => e.Name);
    const modelMotions = Object.values(model3.FileReferences.Motions)
      .flat()
      .map((m) => path.basename(m.File, '.motion3.json'));

    expect(EXPRESSION_LIST).toEqual(modelExpressions);
    expect(MOTION_LIST).toEqual(modelMotions);
    expect(EXPRESSION_LIST).toHaveLength(10);
    expect(MOTION_LIST).toHaveLength(26);
  });

  it('validates all client-to-server outbound builders and omits non-nullable nulls', () => {
    const touch = buildUserTouchMessage('head_pat', { id: null, ts: null });
    expect('id' in touch).toBe(false);
    expect('ts' in touch).toBe(false);
    expect(validate(touch)).toBe(true);

    const confirm = buildUserConfirmReplyMessage('p1', 'yes', false);
    expect(validate(confirm)).toBe(true);

    const toggleFps = buildSystemToggleMessage({ target: 'fps', value: 60 });
    expect(validate(toggleFps)).toBe(true);

    const toggleTts = buildSystemToggleMessage({ target: 'tts_mode', value: 'bubble_only' });
    expect(validate(toggleTts)).toBe(true);

    const toggleProactive = buildSystemToggleMessage({
      target: 'proactive_screen',
      value: true
    });
    expect(validate(toggleProactive)).toBe(true);

    const chatNoAtt = buildUserChatMessage('你好，助手', null, { id: 'c1', ts: 1234.5 });
    expect('attachments' in chatNoAtt.payload).toBe(false);
    expect(validate(chatNoAtt)).toBe(true);

    const chatWithAtt = buildUserChatMessage('看这张图', [
      { type: 'clipboard', data: 'console.log(1)', mime_type: undefined, name: undefined }
    ]);
    expect('mime_type' in chatWithAtt.payload.attachments![0]).toBe(false);
    expect('name' in chatWithAtt.payload.attachments![0]).toBe(false);
    expect(validate(chatWithAtt)).toBe(true);
  });

  it('validates representative server-to-client messages including nullable audio fields', () => {
    const samples = [
      { type: 'assistant.state', payload: { status: 'thinking' } },
      {
        type: 'assistant.perform',
        payload: {
          utterance_id: 'u1',
          text_chunk: '测试台词',
          expression: 'pleased',
          motion: 'nod',
          mode: 'bubble_only',
          audio_b64: null,
          mouth_envelope: null,
          is_final: true
        }
      },
      {
        type: 'assistant.confirm_prompt',
        payload: {
          prompt_id: 'p1',
          app_name: 'ELDEN RING',
          text: '要一起玩吗？',
          yes_label: '[F8] 是',
          no_label: '[F9] 否',
          timeout_sec: 20,
          default_choice: 'no'
        }
      },
      {
        type: 'window.control',
        payload: { action: 'set_fps', fps: 30 }
      },
      {
        type: 'window.control',
        payload: { action: 'move_to_corner' }
      }
    ];

    for (const msg of samples) {
      expect(validate(msg), JSON.stringify(validate.errors)).toBe(true);
    }
  });

  it('rejects invalid payloads and null values on non-nullable optional fields', () => {
    const invalidSamples = [
      // null on non-nullable optional field expression
      {
        type: 'assistant.perform',
        payload: { utterance_id: 'u1', text_chunk: 'hi', expression: null, mode: 'bubble_only' }
      },
      // null on non-nullable optional field id
      {
        type: 'user.touch',
        id: null,
        payload: { area: 'head_pat' }
      },
      // invalid expression name
      {
        type: 'assistant.perform',
        payload: { utterance_id: 'u1', text_chunk: 'hi', expression: 'angry_fake', mode: 'bubble_only' }
      },
      // set_fps missing fps
      {
        type: 'window.control',
        payload: { action: 'set_fps' }
      },
      // unsupported fps value
      {
        type: 'system.toggle',
        payload: { target: 'fps', value: 45 }
      }
    ];

    for (const bad of invalidSamples) {
      expect(validate(bad)).toBe(false);
    }
  });

  it('sanitizeOutboundObject strips undefined and non-nullable null keys recursively', () => {
    const cleaned = sanitizeOutboundObject({
      a: 1,
      b: undefined,
      c: null,
      nested: { x: 'ok', y: null, z: undefined }
    });
    expect(cleaned).toEqual({ a: 1, nested: { x: 'ok' } });
  });
});
