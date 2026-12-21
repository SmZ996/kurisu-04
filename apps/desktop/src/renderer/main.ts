import './styles.css';
import type { CursorBroadcastPayload, DesktopStateSnapshot, KurisuDesktopBridge } from '../shared/ipc';
import { t, type SupportedLocale } from '../shared/i18n';
import {
  buildSystemToggleMessage,
  buildUserChatMessage,
  buildUserConfirmReplyMessage,
  buildUserTouchMessage,
  isValidExpression,
  isValidMotion,
  type ExpressionName,
  type FpsOption,
  type MotionName,
  type ServerToClientMessage,
  type TouchArea
} from '../shared/protocol';
import { shouldEmitProactiveScreenToggle } from '../shared/perceptionState';
import { KurisuModelController } from './live2d/modelController';
import { StreamingVoicePlayer } from './audio/voicePlayer';
import { MicCaptureEngine } from './audio/micCapture';
import { NearFieldVoiceDetector } from './audio/pcmResampler';
import { AudioWsClient } from './net/audioWsClient';
import { TasksWsClient } from './net/tasksWsClient';
import { KurisuWsClient } from './net/wsClient';
import { BubbleOverlay } from './ui/bubbleOverlay';
import { ConfirmBar, isToolConfirmPromptId } from './ui/confirmBar';
import { MockDebugPanel } from './ui/mockPanel';
import { SttCapsule } from './ui/sttCapsule';
import { TaskBadge } from './ui/taskBadge';

declare global {
  interface Window {
    kurisuDesktop?: KurisuDesktopBridge;
    __kurisuHitTest?: (
      localX: number,
      localY: number
    ) => { overCharacterOrBubble: boolean; overOverlayControl: boolean };
  }
}

const isSmokeMode = new URLSearchParams(window.location.search).get('smoke') === '1';

const LOCAL_TOUCH_FEEDBACK: Record<
  TouchArea,
  { expression: ExpressionName; motion: MotionName; text: string }
> = {
  head_pat: {
    expression: 'flustered',
    motion: 'shy',
    text: '喂、别突然摸头啊……头发会乱的。'
  },
  nose_boop: {
    expression: 'annoyed',
    motion: 'startle',
    text: '干嘛戳我鼻子？！你这家伙是小学生吗。'
  },
  body_tap: {
    expression: 'soft',
    motion: 'tilt',
    text: '嗯？叫我有什么事吗？'
  }
};

async function bootstrap(): Promise<void> {
  const canvas = document.getElementById('live2d-canvas') as HTMLCanvasElement | null;
  const overlayLayer = document.getElementById('overlay-layer');
  if (!canvas || !overlayLayer) {
    throw new Error('Missing #live2d-canvas or #overlay-layer in DOM');
  }

  const desktop = window.kurisuDesktop;
  const controller = new KurisuModelController(canvas);
  const bubble = new BubbleOverlay(overlayLayer);
  const taskBadge = new TaskBadge(overlayLayer, {
    onArtifactClick: (artifactId) => {
      desktop?.openNotebookWindow({ tab: 'artifacts', artifactId });
    }
  });
  const sttCapsule = new SttCapsule(overlayLayer);

  const tasksWs = new TasksWsClient({
    onSnapshot: (snapshot) => {
      taskBadge.updateSnapshot(snapshot);
    }
  });

  let desktopState: DesktopStateSnapshot = desktop
    ? await desktop.getState()
    : {
        locale: 'zh-CN',
        localePreference: 'auto',
        fps: 60,
        lockedClickThrough: false,
        companionClickThrough: false,
        companionMode: false,
        proactiveScreen: false,
        banterFrequency: 'normal',
        bubbleOnlyMute: true,
        ttsMode: 'bubble_only',
        showBubbleWithVoice: true,
        sttEnabled: false,
        sttMode: 'auto',
        sttProvider: 'bailian',
        sttPttHotkey: 'Alt+V',
        sttMicDeviceId: '',
        sttPauseInCompanionGame: true,
        mockPanelVisible: true,
        inputVisible: false,
        hibernated: false,
        backendStatus: 'disabled',
        lastChangeOrigin: 'init'
      };
  tasksWs.setAuthToken(desktopState.gatewayToken);

  function presentPerformChunk(opts: {
    utteranceId: string;
    textChunk?: string;
    expression?: string;
    motion?: string;
    isFinal?: boolean;
    showBubble: boolean;
  }): void {
    if (opts.expression && isValidExpression(opts.expression)) {
      controller.setExpression(opts.expression);
    }
    if (opts.motion && isValidMotion(opts.motion)) {
      controller.playMotion(opts.motion);
    }
    const text = opts.textChunk ?? '';
    if (opts.showBubble && (text.length > 0 || opts.isFinal)) {
      lastBubblePushAt = Date.now();
      bubble.pushChunk(opts.utteranceId, text, opts.isFinal);
    }
  }

  let currentTurnEpoch = 0;
  let pttActive = false;
  let duckRestoreTimer: number | null = null;
  const nearFieldDetector = new NearFieldVoiceDetector(0.045, 180);

  function clearSoftDuck(): void {
    if (duckRestoreTimer !== null) {
      clearTimeout(duckRestoreTimer);
      duckRestoreTimer = null;
    }
    voicePlayer.setDucking(false);
  }

  function triggerSoftDuck(): void {
    if (!voicePlayer.isPlaying()) return;
    voicePlayer.setDucking(true);
    if (duckRestoreTimer !== null) {
      clearTimeout(duckRestoreTimer);
    }
    duckRestoreTimer = window.setTimeout(() => {
      duckRestoreTimer = null;
      voicePlayer.setDucking(false);
    }, 1200);
  }

  const audioWs = new AudioWsClient({
    authToken: desktopState.gatewayToken,
    onStatus: (msg) => {
      const loc: SupportedLocale = desktopState.locale || 'zh-CN';
      if (msg.state === 'listening') {
        if (pttActive) {
          sttCapsule.showListening(t(loc, 'stt.listeningPtt'));
        }
      } else if (msg.state === 'recognizing') {
        sttCapsule.showListening(t(loc, 'stt.recognizing'));
      } else if (msg.state === 'error') {
        pttActive = false;
        if (desktopState.sttMode === 'ptt' && micCapture.isActive()) {
          micCapture.stop();
        }
        sttCapsule.showNotice(msg.detail || t(loc, 'stt.connError'));
      } else if (msg.state === 'disabled') {
        if (pttActive) {
          pttActive = false;
          micCapture.stop();
          sttCapsule.showNotice(msg.detail || t(loc, 'stt.disabledNotice'));
        } else {
          sttCapsule.hide();
        }
      } else if (msg.state === 'idle') {
        if (!pttActive) {
          // If capsule isn't displaying a fresh final transcript fade-out, hide listening indicator
          if (msg.detail === '已结束按键倾听') {
            sttCapsule.hide();
          }
        }
      }
    },
    onTranscript: (msg) => {
      if (msg.text.trim()) {
        // Keep ducking alive while backend is confirming spoken words
        if (voicePlayer.isDucked()) {
          triggerSoftDuck();
        }
      }
      sttCapsule.showTranscript(msg.text, msg.is_final);
    },
    onInterrupt: (msg) => {
      if (msg.turn_epoch > currentTurnEpoch) {
        currentTurnEpoch = msg.turn_epoch;
      }
      if (msg.action === 'duck') {
        triggerSoftDuck();
      } else if (msg.action === 'restore') {
        clearSoftDuck();
      } else if (msg.action === 'abort') {
        clearSoftDuck();
        nearFieldDetector.reset();
        voicePlayer.interrupt();
        controller.setMouthOpenY(0, false);
      }
    }
  });

  const micCapture = new MicCaptureEngine({
    onFrame: (frame) => {
      audioWs.sendPcmChunk(frame.buffer);
      if (desktopState.sttMode === 'auto' && voicePlayer.isPlaying()) {
        if (nearFieldDetector.feed(frame.rms, 100)) {
          triggerSoftDuck();
        }
      } else {
        nearFieldDetector.reset();
      }
    },
    onError: (err) => {
      pttActive = false;
      sttCapsule.showNotice(t(desktopState.locale || 'zh-CN', 'stt.micError', { msg: err.message }));
    }
  });

  function syncSttCaptureLifecycle(): void {
    if (isSmokeMode) return;
    const shouldPauseForCompanion =
      desktopState.companionMode && desktopState.sttPauseInCompanionGame;

    if (!desktopState.sttEnabled || desktopState.hibernated) {
      pttActive = false;
      clearSoftDuck();
      nearFieldDetector.reset();
      if (micCapture.isActive()) {
        micCapture.stop();
        audioWs.sendSessionStop();
      }
      sttCapsule.hide();
      return;
    }

    audioWs.connect();

    if (desktopState.sttMode === 'auto') {
      pttActive = false;
      if (shouldPauseForCompanion) {
        if (micCapture.isActive()) {
          micCapture.stop();
          audioWs.sendSessionStop();
        }
        sttCapsule.hide();
        return;
      }
      if (
        !micCapture.isActive() ||
        micCapture.getActiveDeviceId() !== desktopState.sttMicDeviceId
      ) {
        void micCapture.start(desktopState.sttMicDeviceId).then((started) => {
          if (started) {
            audioWs.sendSessionStart('auto');
          }
        });
      }
    } else {
      // PTT mode: NEVER hold microphone open when PTT is not actively pressed
      if (!pttActive && micCapture.isActive()) {
        micCapture.stop();
        audioWs.sendSessionStop();
      }
    }
  }

  function handleSttPttCommand(command: 'start' | 'stop' | 'toggle'): void {
    if (isSmokeMode || desktopState.hibernated) return;
    const wantStart = command === 'toggle' ? !pttActive : command === 'start';

    if (wantStart) {
      if (pttActive) return;
      pttActive = true;
      clearSoftDuck();
      nearFieldDetector.reset();
      // Immediate local barge-in stop on PTT hold
      voicePlayer.interrupt();
      controller.setMouthOpenY(0, false);
      audioWs.connect();
      sttCapsule.showListening('松手发送 · 倾听中…');
      if (micCapture.isActive()) {
        // Switching temporarily from continuous auto stream into explicit PTT hold
        audioWs.sendSessionStart('ptt');
      } else {
        void micCapture.start(desktopState.sttMicDeviceId).then((started) => {
          if (started && pttActive) {
            audioWs.sendSessionStart('ptt');
          } else if (!started) {
            pttActive = false;
          }
        });
      }
    } else {
      if (!pttActive) return;
      pttActive = false;
      // Immediately flush trailing audio, release microphone hardware, and finalize PTT utterance!
      micCapture.flushAndStop();
      audioWs.sendPttEnd();
      sttCapsule.showNotice('正在发送…', 1500);
      // Only resume continuous capture if user's configured mode is `auto`
      if (desktopState.sttEnabled && desktopState.sttMode === 'auto') {
        setTimeout(() => {
          if (!pttActive) syncSttCaptureLifecycle();
        }, 450);
      }
    }
  }

  const voicePlayer = new StreamingVoicePlayer({
    onPlaybackStateChange: (playing) => {
      bubble.setHoldVisible(playing && desktopState.showBubbleWithVoice);
      if (!playing) {
        clearSoftDuck();
        nearFieldDetector.reset();
      }
    },
    onPlaybackTelemetry: (snapshot) => {
      audioWs.sendPlaybackState({
        playing: snapshot.playing,
        active_utterance_id: snapshot.activeUtteranceId,
        spoken_utterance_ids: snapshot.spokenUtteranceIds
      });
    },
    onChunkPresent: (chunk) => {
      presentPerformChunk({
        utteranceId: chunk.utteranceId,
        textChunk: chunk.textChunk,
        expression: chunk.expression,
        motion: chunk.motion,
        isFinal: chunk.isFinal,
        showBubble: desktopState.showBubbleWithVoice
      });
    },
    onDecodeError: (_utteranceId, err) => {
      mockPanel.log(
        `AUDIO fallback: ${err instanceof Error ? err.message : String(err)}`
      );
    }
  });
  controller.setMouthOpenProvider(() => voicePlayer.sampleMouthOpenY());

  let dragMode: 'none' | 'window' | 'camera' = 'none';
  let physicalBridgeControllingDrag = false;
  let physicalBridgePending = false;
  let physicalDragSeq = 0;
  let deferredDomReleaseEvent: PointerEvent | null = null;
  let dragStartedAt = 0;
  let lastClientX = 0;
  let lastClientY = 0;
  let lastReportedHoverX = -9999;
  let lastReportedHoverY = -9999;
  let lastReportedOverChar = false;
  let lastReportedOverCtrl = false;
  let lastIgnoredState: boolean | null = null;
  let wasCursorInsideWindow = false;
  let pendingHibernateTimer: number | null = null;
  let pendingHibernateWatchdog: number | null = null;
  let lastBubblePushAt = 0;
  let lastVoiceEnqueueAt = 0;

  // Decoupled tap & double-tap tracker (never cleared by Win32 focusless capture loss!)
  let activeTap: {
    button: number;
    startScreenX: number;
    startScreenY: number;
    clientX: number;
    clientY: number;
    moved: boolean;
  } | null = null;
  let lastCompletedPrimaryTap: {
    upAt: number;
    clientX: number;
    clientY: number;
  } = { upAt: 0, clientX: 0, clientY: 0 };
  let singleTapTouchTimer: number | null = null;

  function abortActiveDrag(): void {
    if (dragMode !== 'none') {
      desktop?.endWindowDrag();
    }
    physicalBridgeControllingDrag = false;
    physicalBridgePending = false;
    deferredDomReleaseEvent = null;
    dragMode = 'none';
  }

  function handlePrimaryTapRelease(clientX: number, clientY: number): void {
    const now = performance.now();
    const isDoubleTap =
      now - lastCompletedPrimaryTap.upAt <= 560 &&
      Math.hypot(clientX - lastCompletedPrimaryTap.clientX, clientY - lastCompletedPrimaryTap.clientY) <= 52;

    if (isDoubleTap && desktop) {
      if (singleTapTouchTimer !== null) {
        clearTimeout(singleTapTouchTimer);
        singleTapTouchTimer = null;
      }
      lastCompletedPrimaryTap = { upAt: 0, clientX: 0, clientY: 0 };
      desktop.toggleInputWindow();
      return;
    }

    lastCompletedPrimaryTap = { upAt: now, clientX, clientY };
    if (singleTapTouchTimer !== null) {
      clearTimeout(singleTapTouchTimer);
    }
    singleTapTouchTimer = window.setTimeout(() => {
      singleTapTouchTimer = null;
      if (!controller.isPointOpaque(clientX, clientY)) return;
      const area = controller.classifyTouchArea(clientX, clickYSafe(clientY));
      const sent = wsClient.send(buildUserTouchMessage(area));
      if (!sent) {
        const fb = LOCAL_TOUCH_FEEDBACK[area];
        controller.setExpression(fb.expression);
        controller.playMotion(fb.motion);
        bubble.pushChunk(`touch-${Date.now()}`, fb.text, true);
      }
    }, 230);
  }

  function clickYSafe(y: number): number {
    return y;
  }

  function cancelPendingHibernate(): void {
    if (pendingHibernateTimer !== null) {
      clearTimeout(pendingHibernateTimer);
      clearInterval(pendingHibernateTimer);
      pendingHibernateTimer = null;
    }
    if (pendingHibernateWatchdog !== null) {
      clearTimeout(pendingHibernateWatchdog);
      pendingHibernateWatchdog = null;
    }
  }

  function finalizeHibernateNow(): void {
    cancelPendingHibernate();
    voicePlayer.interrupt();
    controller.pause();
    desktop?.applyWindowControl('hide_hibernate');
  }

  function requestHibernate(): void {
    if (desktopState.hibernated || pendingHibernateTimer !== null) return;

    const speakingRecentFarewell =
      voicePlayer.hasActiveOrPendingSpeech() && Date.now() - lastVoiceEnqueueAt < 2500;
    if (speakingRecentFarewell) {
      // Let Kurisu finish her voiced goodbye sentence (plus 450ms lip-close grace, max 8s safety cap)
      pendingHibernateWatchdog = window.setTimeout(() => {
        finalizeHibernateNow();
      }, 8000);
      pendingHibernateTimer = window.setInterval(() => {
        if (!voicePlayer.hasActiveOrPendingSpeech()) {
          cancelPendingHibernate();
          pendingHibernateTimer = window.setTimeout(() => {
            finalizeHibernateNow();
          }, 450);
        }
      }, 80);
      return;
    }

    // No recent farewell voice: stop any stale long speech immediately
    voicePlayer.interrupt();
    const justSpoke = bubble.isVisible() && Date.now() - lastBubblePushAt < 2500;
    if (justSpoke) {
      pendingHibernateTimer = window.setTimeout(() => {
        finalizeHibernateNow();
      }, 1500);
    } else {
      finalizeHibernateNow();
    }
  }

  const wsClient = new KurisuWsClient({
    authToken: desktopState.gatewayToken,
    onMessage: (msg) => handleServerMessage(msg),
    onStatusChange: (status) => {
      mockPanel.updateWsStatus(status);
      // Re-sync proactive screen toggle after WS reconnect so backend restarts never silently desync
      if (status === 'connected' && desktopState.proactiveScreen) {
        wsClient.send(
          buildSystemToggleMessage({ target: 'proactive_screen', value: true })
        );
      }
    },
    onOutbound: (msg, delivered) => {
      mockPanel.log(`OUT ${msg.type} (${delivered ? 'WS sent' : 'local mock'})`);
    }
  });

  const confirmBar = new ConfirmBar({
    container: overlayLayer,
    onReply: (promptId, choice, rememberForApp) => {
      const reply = buildUserConfirmReplyMessage(promptId, choice, rememberForApp);
      const sent = wsClient.send(reply);
      // Only run local fullscreen game fallback dialogue & window control when backend WS is offline
      // (never hibernate or move window for tool_confirm_* write-approval prompts!)
      if (!sent && !isToolConfirmPromptId(promptId)) {
        if (choice === 'yes') {
          controller.setExpression('pleased');
          controller.playMotion('nod');
          lastBubblePushAt = Date.now();
          bubble.pushChunk(
            `confirm-yes-${Date.now()}`,
            '好，那我就退到角落陪你一起看。操作失误了我可不客气地吐槽哦。',
            true
          );
          desktop?.applyWindowControl('move_to_corner');
        } else {
          controller.setExpression('soft');
          controller.playMotion('hello');
          lastBubblePushAt = Date.now();
          bubble.pushChunk(
            `confirm-no-${Date.now()}`,
            '了解，那我先安静退下休息。结束之后再叫我回来。',
            true
          );
          requestHibernate();
        }
      }
    },
    onShortcutsActiveChange: (active, promptId) => {
      desktop?.setConfirmShortcutsActive(active, promptId);
    }
  });

  const mockPanel = new MockDebugPanel({
    container: overlayLayer,
    onInjectServerMessage: (msg) => wsClient.injectMockMessage(msg),
    onSetFps: (fps) => {
      controller.setTargetFps(fps);
      if (desktop) {
        // Main process broadcasts STATE_CHANGED(origin='user'), which sends system.toggle once
        desktop.setFps(fps);
      } else {
        wsClient.send(buildSystemToggleMessage({ target: 'fps', value: fps }));
      }
    },
    onToggleLock: () => {
      desktop?.setLockedClickThrough(!desktopState.lockedClickThrough);
    },
    onToggleProactiveScreen: () => {
      const nextVal = !desktopState.proactiveScreen;
      if (desktop) {
        desktop.setProactiveScreen(nextVal);
      } else {
        desktopState.proactiveScreen = nextVal;
        mockPanel.updateProactiveScreen(nextVal);
        wsClient.send(buildSystemToggleMessage({ target: 'proactive_screen', value: nextVal }));
      }
    },
    onResetView: () => {
      controller.resetCamera();
      desktop?.resetWindowSize();
    },
    onClose: () => {
      // keep click-through responsive immediately after hiding panel
      updateClickThrough(true);
    }
  });

  mockPanel.setVisible(desktopState.mockPanelVisible);
  mockPanel.updateProactiveScreen(desktopState.proactiveScreen);

  function isFullPassThroughLocked(): boolean {
    return desktopState.lockedClickThrough || desktopState.companionClickThrough;
  }

  function updateClickThrough(shouldIgnore: boolean): void {
    const effective = isFullPassThroughLocked() ? true : shouldIgnore;
    if (lastIgnoredState === effective) return;
    lastIgnoredState = effective;
    desktop?.setIgnoreMouseEvents(effective);
  }

  function handleServerMessage(msg: ServerToClientMessage): void {
    mockPanel.log(`IN ${msg.type}`);
    if (msg.type === 'assistant.state') {
      const { status } = msg.payload;
      if (status === 'thinking') {
        cancelPendingHibernate();
        controller.setExpression('thinking');
        controller.playMotion('Consider');
        bubble.showThinking();
      } else if (status === 'idle') {
        cancelPendingHibernate();
        if (desktopState.companionMode || desktopState.companionClickThrough) {
          desktop?.setCompanionMode(false);
        }
        controller.setExpression('calm');
      } else if (status === 'hibernated') {
        requestHibernate();
      } else if (status === 'companion_game') {
        cancelPendingHibernate();
        controller.setExpression('pleased');
        if (!desktopState.companionMode || !desktopState.companionClickThrough) {
          desktop?.applyWindowControl('move_to_corner');
        }
      }
    } else if (msg.type === 'assistant.perform') {
      const p = msg.payload;
      const hasVoiceAudio =
        p.mode === 'voice' &&
        typeof p.audio_b64 === 'string' &&
        p.audio_b64.trim().length > 0;
      const isMockVoice = p.utterance_id.startsWith('mock-voice-');
      const shouldPlayAudio =
        hasVoiceAudio && (desktopState.ttsMode !== 'bubble_only' || isMockVoice);

      if (shouldPlayAudio) {
        lastVoiceEnqueueAt = Date.now();
        // Queue audio + expression/motion/subtitle together so sentence 2's face & text
        // fire right as sentence 2 starts speaking (never jumping ahead of sentence 1's voice!).
        voicePlayer.enqueue({
          utteranceId: p.utterance_id,
          chunkId: msg.id,
          audioB64: p.audio_b64!,
          audioMime: p.audio_mime ?? null,
          mouthEnvelope: p.mouth_envelope ?? null,
          textChunk: p.text_chunk,
          expression: p.expression,
          motion: p.motion,
          isFinal: p.is_final
        });
      } else if (voicePlayer.isActiveForUtterance(p.utterance_id)) {
        // Same utterance still playing/draining earlier voiced chunks (e.g. empty terminal frame
        // or mid-turn fallback sentence): append as a 0-audio FIFO step so text order stays exact!
        voicePlayer.enqueue({
          utteranceId: p.utterance_id,
          chunkId: msg.id,
          textChunk: p.text_chunk,
          expression: p.expression,
          motion: p.motion,
          isFinal: p.is_final
        });
      } else {
        presentPerformChunk({
          utteranceId: p.utterance_id,
          textChunk: p.text_chunk,
          expression: p.expression,
          motion: p.motion,
          isFinal: p.is_final,
          showBubble: true
        });
      }
    } else if (msg.type === 'assistant.confirm_prompt') {
      cancelPendingHibernate();
      controller.setExpression('soft');
      controller.playMotion('notice');
      confirmBar.show(msg.payload);
    } else if (msg.type === 'window.control') {
      const { action, fps } = msg.payload;
      if (action === 'set_fps' && (fps === 30 || fps === 60)) {
        controller.setTargetFps(fps);
        desktop?.applyWindowControl(action, fps);
      } else if (action === 'hide_hibernate') {
        requestHibernate();
      } else if (action === 'restore_show') {
        cancelPendingHibernate();
        controller.start();
        desktop?.applyWindowControl(action, fps);
      } else if (action === 'move_to_corner') {
        cancelPendingHibernate();
        desktop?.applyWindowControl(action, fps);
      }
    }
  }

  function applyDesktopState(next: DesktopStateSnapshot): void {
    const prevSnapshot = desktopState;
    const prevFps = desktopState.fps;
    const prevTtsMode = desktopState.ttsMode;
    const prevInputVis = desktopState.inputVisible;
    desktopState = next;
    if (next.gatewayToken) {
      wsClient.setAuthToken(next.gatewayToken);
      audioWs.setAuthToken(next.gatewayToken);
      tasksWs.setAuthToken(next.gatewayToken);
    }

    if (prevInputVis !== next.inputVisible) {
      abortActiveDrag();
    }
    // Always invalidate cached click-through state on any desktop state broadcast so Main & Renderer never desync
    lastIgnoredState = null;

    controller.setTargetFps(next.fps);
    mockPanel.setVisible(next.mockPanelVisible);
    mockPanel.updateProactiveScreen(next.proactiveScreen);

    if (next.ttsMode === 'bubble_only') {
      voicePlayer.interrupt();
    }

    if (next.hibernated) {
      cancelPendingHibernate();
      voicePlayer.interrupt();
      controller.pause();
    } else {
      controller.start();
    }

    if (isFullPassThroughLocked()) {
      updateClickThrough(true);
    }

    syncSttCaptureLifecycle();

    // Only emit system.toggle to backend when change originated from local user action (Tray / MockPanel).
    // CRITICAL: compare prevTtsMode !== next.ttsMode (not bubbleOnlyMute!) so fish_audio <-> gpt_sovits always notifies backend.
    if (next.lastChangeOrigin === 'user') {
      if (prevFps !== next.fps) {
        wsClient.send(buildSystemToggleMessage({ target: 'fps', value: next.fps }));
      }
      if (prevTtsMode !== next.ttsMode) {
        wsClient.send(buildSystemToggleMessage({ target: 'tts_mode', value: next.ttsMode }));
      }
      if (shouldEmitProactiveScreenToggle(prevSnapshot, next)) {
        wsClient.send(
          buildSystemToggleMessage({
            target: 'proactive_screen',
            value: next.proactiveScreen
          })
        );
      }
    }
  }

  // Subscribe to Electron main process events
  confirmBar.setLocale(desktopState.locale || 'zh-CN');
  taskBadge.setLocale(desktopState.locale || 'zh-CN');
  if (desktop) {
    desktop.onStateChange((next) => {
      if (next.locale) {
        confirmBar.setLocale(next.locale);
        taskBadge.setLocale(next.locale);
      }
      applyDesktopState(next);
    });
    desktop.onLocaleChanged((view) => {
      desktopState.locale = view.locale;
      desktopState.localePreference = view.preference;
      confirmBar.setLocale(view.locale);
      taskBadge.setLocale(view.locale);
    });
    desktop.onConfirmShortcutTriggered((choice) => confirmBar.resolveFromShortcut(choice));
    desktop.onSttPttCommand((cmd) => handleSttPttCommand(cmd));
    desktop.onResetView(() => {
      controller.resetCamera();
    });
    desktop.onRenderCloak((cloaked) => {
      document.documentElement.style.opacity = cloaked ? '0' : '1';
    });
    desktop.onPhysicalCameraPanDelta(({ dx, dy }) => {
      if (dx !== 0 || dy !== 0) {
        controller.panCameraByCss(dx, dy);
      }
    });
    desktop.onPhysicalDragEnded(({ mode, maxMovePx, localX, localY }) => {
      physicalDragSeq += 1;
      const tap = activeTap;
      activeTap = null;
      physicalBridgeControllingDrag = false;
      physicalBridgePending = false;
      deferredDomReleaseEvent = null;
      dragMode = 'none';
      lastIgnoredState = null;

      if (maxMovePx > 8) {
        if (singleTapTouchTimer !== null) {
          clearTimeout(singleTapTouchTimer);
          singleTapTouchTimer = null;
        }
        return;
      }

      if (mode === 'middle_reset') {
        controller.resetCamera();
        desktop.resetWindowSize();
        return;
      }

      if (mode === 'window') {
        const tapX = typeof localX === 'number' ? localX : tap?.clientX ?? lastClientX;
        const tapY = typeof localY === 'number' ? localY : tap?.clientY ?? lastClientY;
        handlePrimaryTapRelease(tapX, tapY);
      }
    });
    desktop.onChatSubmitted(({ text, attachments }) => {
      cancelPendingHibernate();
      voicePlayer.interrupt();
      const chatMsg = buildUserChatMessage(
        text,
        attachments.length > 0 ? attachments : undefined
      );
      const sent = wsClient.send(chatMsg);
      if (sent) {
        controller.setExpression('thinking');
        controller.playMotion('Consider');
        bubble.showThinking();
      } else {
        controller.setExpression('waiting');
        lastBubblePushAt = Date.now();
        bubble.pushChunk(
          `offline-chat-${Date.now()}`,
          t(desktopState.locale || 'zh-CN', 'mock.backendOffline'),
          true
        );
      }
    });
    desktop.onCursorUpdate((cursor: CursorBroadcastPayload) => {
      // Compute gaze relative to Kurisu's actual live rendered eye position (tracks zoom & pan!)
      const eye = controller.getEyeAnchorCss();
      const dynNormX = Math.max(-1, Math.min(1, (cursor.localX - eye.x) / 580));
      const dynNormY = Math.max(-1, Math.min(1, (eye.y - cursor.localY) / 430));
      controller.setGazeTarget(dynNormX, dynNormY);

      if (dragMode !== 'none' || isFullPassThroughLocked()) {
        if (isFullPassThroughLocked()) {
          desktop.reportHoverHitTest({
            ignore: true,
            overCharacterOrBubble: false,
            overOverlayControl: false,
            localX: cursor.localX,
            localY: cursor.localY
          });
        }
        return;
      }

      if (!cursor.insideWindow) {
        if (wasCursorInsideWindow || lastIgnoredState !== true) {
          wasCursorInsideWindow = false;
          lastIgnoredState = true;
          lastReportedOverChar = false;
          lastReportedOverCtrl = false;
          desktop.reportHoverHitTest({
            ignore: true,
            overCharacterOrBubble: false,
            overOverlayControl: false,
            localX: cursor.localX,
            localY: cursor.localY
          });
        }
        return;
      }
      if (!wasCursorInsideWindow) {
        wasCursorInsideWindow = true;
        lastIgnoredState = null;
      }

      const overOverlayControl =
        confirmBar.containsPoint(cursor.localX, cursor.localY) ||
        mockPanel.containsPoint(cursor.localX, cursor.localY) ||
        taskBadge.containsPoint(cursor.localX, cursor.localY);
      const overCharacterOrBubble =
        !overOverlayControl &&
        (bubble.containsPoint(cursor.localX, cursor.localY) ||
          controller.isPointOpaque(cursor.localX, cursor.localY));
      const shouldIgnore = !(overOverlayControl || overCharacterOrBubble);

      if (
        lastIgnoredState !== shouldIgnore ||
        lastReportedOverChar !== overCharacterOrBubble ||
        lastReportedOverCtrl !== overOverlayControl ||
        Math.hypot(cursor.localX - lastReportedHoverX, cursor.localY - lastReportedHoverY) >= 4
      ) {
        lastIgnoredState = shouldIgnore;
        lastReportedOverChar = overCharacterOrBubble;
        lastReportedOverCtrl = overOverlayControl;
        lastReportedHoverX = cursor.localX;
        lastReportedHoverY = cursor.localY;
        desktop.reportHoverHitTest({
          ignore: shouldIgnore,
          overCharacterOrBubble,
          overOverlayControl,
          localX: cursor.localX,
          localY: cursor.localY
        });
      }
    });
  } else {
    // Fallback browser preview mode (vite dev without Electron)
    window.addEventListener('pointermove', (e) => {
      const nx = (e.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
      const ny = 1 - (e.clientY / Math.max(1, window.innerHeight)) * 2;
      controller.setGazeTarget(nx, ny);
    });
  }

  // Drag & drop local files directly onto Kurisu -> opens inputWindow with attached files
  window.addEventListener('dragover', (e) => {
    if (isFullPassThroughLocked()) return;
    if (e.dataTransfer?.types?.includes('Files')) {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
    }
  });

  window.addEventListener('drop', (e) => {
    if (isFullPassThroughLocked() || !desktop) return;
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    const filePaths: string[] = [];
    for (const file of Array.from(e.dataTransfer.files)) {
      const p = desktop.getPathForFile(file);
      if (p) filePaths.push(p);
    }
    if (filePaths.length > 0) {
      void desktop.openInputWithFiles(filePaths);
    }
  });

  // Suppress browser context menu & native HTML5 drag-and-drop so pointer gestures never get hijacked
  canvas.addEventListener('contextmenu', (e) => {
    e.preventDefault();
  });
  window.addEventListener('dragstart', (e) => {
    e.preventDefault();
  });

  function isInteractiveCharacterOrBubble(clientX: number, clientY: number): boolean {
    return controller.isPointOpaque(clientX, clientY) || bubble.containsPoint(clientX, clientY);
  }

  window.__kurisuHitTest = (localX: number, localY: number) => {
    const overOverlayControl =
      confirmBar.containsPoint(localX, localY) ||
      mockPanel.containsPoint(localX, localY) ||
      taskBadge.containsPoint(localX, localY);
    const overCharacterOrBubble =
      !overOverlayControl &&
      (bubble.containsPoint(localX, localY) || controller.isPointOpaque(localX, localY));
    return { overCharacterOrBubble, overOverlayControl };
  };

  function isOverlayInteractiveControl(target: EventTarget | null): boolean {
    if (!(target instanceof Element)) return false;
    return Boolean(
      target.closest(
        'button, input, select, textarea, a, label, .kurisu-confirm-bar, .kurisu-mock-panel'
      )
    );
  }

  // CRITICAL WIN32 RULE: NEVER call `canvas.setPointerCapture()` on a `focusable: false` window!
  // When `desktopState.win32PhysicalMouseActive` is true on Windows, ALL character/bubble drags,
  // taps, double-taps, right-drag camera pans, and middle-click resets are driven directly by
  // `Win32MouseBridge` (`user32.GetAsyncKeyState`), so DOM pointer listeners stay active ONLY
  // for HTML overlay buttons (`ConfirmBar` / `MockDebugPanel`) and non-Win32 / smoke-test fallback.
  window.addEventListener('pointerdown', (e) => {
    if (desktopState.win32PhysicalMouseActive) return;
    if (isFullPassThroughLocked()) return;
    if (e.button !== 0 && e.button !== 1 && e.button !== 2) return;
    if (isOverlayInteractiveControl(e.target)) return;
    if (!isInteractiveCharacterOrBubble(e.clientX, e.clientY)) return;

    if (e.button === 1) {
      e.preventDefault();
      activeTap = {
        button: 1,
        startScreenX: e.screenX,
        startScreenY: e.screenY,
        clientX: e.clientX,
        clientY: e.clientY,
        moved: false
      };
      return;
    }

    dragMode = e.button === 0 ? 'window' : 'camera';
    dragStartedAt = performance.now();
    lastClientX = e.clientX;
    lastClientY = e.clientY;
    activeTap = {
      button: e.button,
      startScreenX: e.screenX,
      startScreenY: e.screenY,
      clientX: e.clientX,
      clientY: e.clientY,
      moved: false
    };

    if (desktop) {
      const mySeq = ++physicalDragSeq;
      deferredDomReleaseEvent = null;
      physicalBridgePending = true;
      physicalBridgeControllingDrag = true;
      const startPromise =
        dragMode === 'window' ? desktop.startWindowDrag() : desktop.startCameraPan();
      void startPromise.then((engaged) => {
        if (mySeq !== physicalDragSeq) return;
        physicalBridgePending = false;
        if (!engaged) {
          physicalBridgeControllingDrag = false;
          const pendingRelease = deferredDomReleaseEvent;
          deferredDomReleaseEvent = null;
          if (pendingRelease) {
            endPointer(pendingRelease);
          }
        } else {
          deferredDomReleaseEvent = null;
        }
      });
    }
  });

  window.addEventListener('pointermove', (e) => {
    if (desktopState.win32PhysicalMouseActive) return;
    // When Win32 physical button bridge is driving window drag / camera pan, ignore Chromium's unfocused DOM states
    if (physicalBridgeControllingDrag) return;

    if (activeTap && Math.hypot(e.screenX - activeTap.startScreenX, e.screenY - activeTap.startScreenY) > 6) {
      activeTap.moved = true;
    }

    if (dragMode === 'none') return;
    const primaryHeld = (e.buttons & 1) !== 0;
    const anyHeld = e.buttons !== 0;
    const stillHeld = dragMode === 'window' ? primaryHeld : anyHeld;
    if (!stillHeld && performance.now() - dragStartedAt > 140) {
      abortActiveDrag();
      activeTap = null;
      lastIgnoredState = null;
      return;
    }

    const dxClient = e.clientX - lastClientX;
    const dyClient = e.clientY - lastClientY;
    lastClientX = e.clientX;
    lastClientY = e.clientY;

    if (dragMode === 'camera') {
      if (dxClient !== 0 || dyClient !== 0) {
        controller.panCameraByCss(dxClient, dyClient);
      }
    }
  });

  const endPointer = (e: PointerEvent) => {
    if (desktopState.win32PhysicalMouseActive) return;
    // Middle-click view reset always runs immediately
    if (e.button === 1 && activeTap?.button === 1) {
      const tap = activeTap;
      activeTap = null;
      if (Math.hypot(e.screenX - tap.startScreenX, e.screenY - tap.startScreenY) <= 8) {
        controller.resetCamera();
        desktop?.resetWindowSize();
      }
      return;
    }

    // CRITICAL: When Win32 physical GetAsyncKeyState bridge is active, IGNORE Chromium's fake
    // premature `pointerup` on `focusable: false`! `onPhysicalDragEnded` fires on real finger release.
    // If startPromise is still awaiting in headless fallback mode (`engaged === false`), stash `e` so we replay it.
    if (physicalBridgeControllingDrag) {
      if (physicalBridgePending) {
        deferredDomReleaseEvent = e;
      }
      return;
    }

    abortActiveDrag();
    if (!activeTap) return;
    const tap = activeTap;
    activeTap = null;

    const totalMove = Math.hypot(e.screenX - tap.startScreenX, e.screenY - tap.startScreenY);
    if (tap.moved || totalMove > 8) {
      return;
    }

    if (tap.button === 0) {
      handlePrimaryTapRelease(e.clientX, e.clientY);
    }
  };

  window.addEventListener('pointerup', endPointer);
  window.addEventListener('pointercancel', () => {
    if (physicalBridgeControllingDrag) return;
    abortActiveDrag();
    activeTap = null;
  });

  // Wheel: normal wheel = zoom-to-cursor (up to 4.5x 4K detail); Ctrl + wheel = whole-window scale
  canvas.addEventListener(
    'wheel',
    (e) => {
      if (isFullPassThroughLocked()) return;
      if (!controller.isPointOpaque(e.clientX, e.clientY)) return;
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.09 : 1 / 1.09;
      if (e.ctrlKey && desktop) {
        desktop.scaleWindow(factor);
      } else {
        controller.adjustZoom(factor, e.clientX, e.clientY);
      }
    },
    { passive: false }
  );

  window.addEventListener('resize', () => controller.resize());

  controller.setFrameCallback((_bounds, actualFps) => {
    mockPanel.updateFps(controller.getTargetFps() as FpsOption, actualFps);
  });

  // Load Kurisu04 from main process secure asset protocol (or Vite local fallback)
  const assetBaseUrl = desktop ? 'kurisu-asset://model/' : '/assets/model/Kurisu04/';
  const report = await controller.load(assetBaseUrl);
  controller.setTargetFps(desktopState.fps);
  controller.start();

  mockPanel.log(
    `Cubism ${report.coreVersion} (MOC3 v${report.mocVersion}) · ${report.expressionsLoaded} exp / ${report.motionsLoaded} mot / ${report.physicsChains} phys`
  );

  if (isSmokeMode && desktop) {
    // Exercise 30fps & 60fps, expression, motion, and bubble before reporting smoke pass
    controller.setExpression('pleased');
    controller.playMotion('hello');
    bubble.pushChunk('smoke-1', 'Amadeus WebGL2 渲染自检通过。', true);
    controller.setTargetFps(30);
    setTimeout(() => {
      controller.setTargetFps(60);
      setTimeout(() => {
        desktop.reportSmokeStatus({
          ok: true,
          mocVersion: report.mocVersion,
          coreVersion: report.coreVersion,
          drawables: report.drawables,
          parameters: report.parameters,
          expressionsLoaded: report.expressionsLoaded,
          motionsLoaded: report.motionsLoaded,
          physicsChains: report.physicsChains,
          fps: controller.getMeasuredFps() || controller.getTargetFps()
        });
      }, 450);
    }, 450);
  } else {
    wsClient.connect();
    audioWs.connect();
    tasksWs.connect();
    syncSttCaptureLifecycle();
  }
}

bootstrap().catch((err) => {
  console.error('[Kurisu04 Renderer] Bootstrap failed:', err);
  if (isSmokeMode && window.kurisuDesktop) {
    window.kurisuDesktop.reportSmokeStatus({
      ok: false,
      mocVersion: 0,
      coreVersion: 'unknown',
      drawables: 0,
      parameters: 0,
      expressionsLoaded: 0,
      motionsLoaded: 0,
      physicsChains: 0,
      fps: 0,
      error: err instanceof Error ? err.message : String(err)
    });
  }
});
