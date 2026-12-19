import protocolConstants from '../../../../shared/protocol_constants.json';
import { toWireAttachment } from './attachments';

export const PROTOCOL_CONSTANTS = protocolConstants;

export const WS_ENDPOINT_URL = protocolConstants.ws_endpoint.url;

export type ExpressionName = (typeof protocolConstants.expressions)[number];
export type MotionName = (typeof protocolConstants.motions)[number];
export type AssistantStatus = (typeof protocolConstants.assistant_statuses)[number];
export type PerformMode = (typeof protocolConstants.perform_modes)[number];
export type WindowAction = (typeof protocolConstants.window_actions)[number];
export type FpsOption = (typeof protocolConstants.fps_options)[number];
export type TouchArea = (typeof protocolConstants.touch_areas)[number];
export type AttachmentType = (typeof protocolConstants.attachment_types)[number];
export type ConfirmChoice = (typeof protocolConstants.confirm_choices)[number];
export type ToggleTarget = (typeof protocolConstants.toggle_targets)[number];
export type TtsMode = (typeof protocolConstants.tts_modes)[number];

export interface MotionMetadata {
  group: string;
  file: string;
  fade_in_time: number;
  fade_out_time: number;
}

export const EXPRESSION_LIST: readonly ExpressionName[] = protocolConstants.expressions;
export const MOTION_LIST: readonly MotionName[] = protocolConstants.motions;
export const EXPRESSION_FILES: Readonly<Record<ExpressionName, string>> =
  protocolConstants.expression_files;
export const MOTION_FILES: Readonly<Record<MotionName, MotionMetadata>> =
  protocolConstants.motion_files;

export interface WsEnvelopeBase {
  id?: string;
  ts?: number;
}

export interface AttachmentPayload {
  type: AttachmentType;
  data: string;
  mime_type?: string;
  name?: string;
}

export interface AssistantStateMessage extends WsEnvelopeBase {
  type: 'assistant.state';
  payload: {
    status: AssistantStatus;
  };
}

export interface AssistantPerformMessage extends WsEnvelopeBase {
  type: 'assistant.perform';
  payload: {
    utterance_id: string;
    text_chunk: string;
    expression?: ExpressionName;
    motion?: MotionName;
    mode: PerformMode;
    audio_b64?: string | null;
    audio_mime?: string | null;
    mouth_envelope?: number[] | null;
    is_final?: boolean;
  };
}

export interface AssistantConfirmPromptMessage extends WsEnvelopeBase {
  type: 'assistant.confirm_prompt';
  payload: {
    prompt_id: string;
    app_name: string;
    text: string;
    yes_label: string;
    no_label: string;
    timeout_sec: number;
    default_choice: ConfirmChoice;
  };
}

export interface WindowControlMessage extends WsEnvelopeBase {
  type: 'window.control';
  payload: {
    action: WindowAction;
    fps?: FpsOption;
  };
}

export interface UserChatMessage extends WsEnvelopeBase {
  type: 'user.chat';
  payload: {
    text: string;
    attachments?: AttachmentPayload[];
  };
}

export interface UserTouchMessage extends WsEnvelopeBase {
  type: 'user.touch';
  payload: {
    area: TouchArea;
  };
}

export interface UserConfirmReplyMessage extends WsEnvelopeBase {
  type: 'user.confirm_reply';
  payload: {
    prompt_id: string;
    choice: ConfirmChoice;
    remember_for_app: boolean;
  };
}

export type SystemTogglePayload =
  | { target: 'fps'; value: FpsOption }
  | { target: 'tts_mode'; value: TtsMode }
  | { target: 'proactive_screen'; value: boolean };

export interface SystemToggleMessage extends WsEnvelopeBase {
  type: 'system.toggle';
  payload: SystemTogglePayload;
}

export type ServerToClientMessage =
  | AssistantStateMessage
  | AssistantPerformMessage
  | AssistantConfirmPromptMessage
  | WindowControlMessage;

export type ClientToServerMessage =
  | UserChatMessage
  | UserTouchMessage
  | UserConfirmReplyMessage
  | SystemToggleMessage;

export type WsProtocolMessage = ServerToClientMessage | ClientToServerMessage;

const EXPRESSION_SET = new Set<string>(EXPRESSION_LIST);
const MOTION_SET = new Set<string>(MOTION_LIST);

export function isValidExpression(value: unknown): value is ExpressionName {
  return typeof value === 'string' && EXPRESSION_SET.has(value);
}

export function isValidMotion(value: unknown): value is MotionName {
  return typeof value === 'string' && MOTION_SET.has(value);
}

/**
 * Recursively strips keys whose values are `undefined` (or `null` when not in `nullableKeys`)
 * so outbound JSON strictly obeys the cross-language rule:
 * non-nullable optional fields MUST be omitted instead of sent as `null`.
 */
export function sanitizeOutboundObject<T extends Record<string, unknown>>(
  input: T,
  nullableKeys: ReadonlySet<string> = new Set()
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [key, val] of Object.entries(input)) {
    if (val === undefined) continue;
    if (val === null && !nullableKeys.has(key)) continue;
    if (Array.isArray(val)) {
      out[key] = val.map((item) =>
        item !== null && typeof item === 'object' && !Array.isArray(item)
          ? sanitizeOutboundObject(item as Record<string, unknown>, nullableKeys)
          : item
      );
    } else if (val !== null && typeof val === 'object') {
      out[key] = sanitizeOutboundObject(val as Record<string, unknown>, nullableKeys);
    } else {
      out[key] = val;
    }
  }
  return out;
}

let msgSeq = 0;
function nextMessageId(prefix: string): string {
  msgSeq += 1;
  return `${prefix}-${Date.now()}-${msgSeq}`;
}

function attachEnvelopeMeta<T extends WsEnvelopeBase>(
  msg: T,
  options?: { id?: string | null; ts?: number | null }
): T {
  const id = options?.id;
  const ts = options?.ts;
  if (typeof id === 'string' && id.length > 0) {
    msg.id = id;
  } else if (id === undefined) {
    msg.id = nextMessageId('cli');
  }
  if (typeof ts === 'number' && Number.isFinite(ts)) {
    msg.ts = ts;
  } else if (ts === undefined) {
    msg.ts = Date.now() / 1000;
  }
  return msg;
}

export function buildUserTouchMessage(
  area: TouchArea,
  meta?: { id?: string | null; ts?: number | null }
): UserTouchMessage {
  const raw = attachEnvelopeMeta<UserTouchMessage>(
    {
      type: 'user.touch',
      payload: { area }
    },
    meta
  );
  return sanitizeOutboundObject(raw as unknown as Record<string, unknown>) as unknown as UserTouchMessage;
}

export function buildUserConfirmReplyMessage(
  promptId: string,
  choice: ConfirmChoice,
  rememberForApp = false,
  meta?: { id?: string | null; ts?: number | null }
): UserConfirmReplyMessage {
  const raw = attachEnvelopeMeta<UserConfirmReplyMessage>(
    {
      type: 'user.confirm_reply',
      payload: {
        prompt_id: promptId,
        choice,
        remember_for_app: rememberForApp
      }
    },
    meta
  );
  return sanitizeOutboundObject(
    raw as unknown as Record<string, unknown>
  ) as unknown as UserConfirmReplyMessage;
}

export function buildSystemToggleMessage(
  payload: SystemTogglePayload,
  meta?: { id?: string | null; ts?: number | null }
): SystemToggleMessage {
  const raw = attachEnvelopeMeta<SystemToggleMessage>(
    {
      type: 'system.toggle',
      payload
    },
    meta
  );
  return sanitizeOutboundObject(
    raw as unknown as Record<string, unknown>
  ) as unknown as SystemToggleMessage;
}

export function buildUserChatMessage(
  text: string,
  attachments?: AttachmentPayload[] | null,
  meta?: { id?: string | null; ts?: number | null }
): UserChatMessage {
  const payload: Record<string, unknown> = { text };
  if (attachments && attachments.length > 0) {
    payload.attachments = attachments.map((att) =>
      sanitizeOutboundObject(toWireAttachment(att) as unknown as Record<string, unknown>)
    );
  }
  const raw = attachEnvelopeMeta<WsEnvelopeBase & { type: 'user.chat'; payload: Record<string, unknown> }>(
    {
      type: 'user.chat',
      payload
    },
    meta
  );
  return sanitizeOutboundObject(raw as unknown as Record<string, unknown>) as unknown as UserChatMessage;
}
