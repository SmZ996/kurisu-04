"""TurnTaking supplement/interrupt state machine with monotonic `turn_epoch` guard."""

from __future__ import annotations

import asyncio
import logging
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("kurisu04.stt.turn_taking")


def _count_real_word_chars(text: str) -> int:
    """Count letters/ideographs/digits (ignores spaces and punctuation)."""
    return sum(1 for ch in (text or "") if unicodedata.category(ch)[0] in ("L", "N"))


def _contains_real_words(text: str) -> bool:
    """Return True if text contains at least one letter/ideograph/digit (ignores cough punctuation)."""
    return _count_real_word_chars(text) >= 1

InterruptBroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]
MemoryCommitFn = Callable[[str, str, str], Awaitable[None]]
LaunchChatFn = Callable[[str, int], Awaitable[None]]


@dataclass
class ActiveTurnState:
    epoch: int
    utterance_id: str | None = None
    user_text: str = ""
    channel: str = "fast_chat"
    input_source: str = "text"  # "text" | "voice"
    task: asyncio.Task[None] | None = None
    emitted_chunks: list[tuple[str, str]] = field(default_factory=list)  # (chunk_id, text_chunk)
    spoken_committed: bool = False


class TurnTakingController:
    """Arbitrates un-spoken supplement vs post-speech hard interrupt & exact memory truncation."""

    def __init__(
        self,
        *,
        broadcast_interrupt: InterruptBroadcastFn | None = None,
        commit_memory: MemoryCommitFn | None = None,
    ) -> None:
        self._broadcast_interrupt = broadcast_interrupt
        self._commit_memory = commit_memory
        self.turn_epoch: int = 0
        self.active: ActiveTurnState | None = None
        self.assistant_playing: bool = False
        self.active_playback_utterance_id: str | None = None
        self.spoken_utterance_ids: set[str] = set()
        self._pending_supplement_text: str = ""
        self.last_interrupted_source: str = "text"

    def set_callbacks(
        self,
        *,
        broadcast_interrupt: InterruptBroadcastFn | None = None,
        commit_memory: MemoryCommitFn | None = None,
    ) -> None:
        if broadcast_interrupt is not None:
            self._broadcast_interrupt = broadcast_interrupt
        if commit_memory is not None:
            self._commit_memory = commit_memory

    def is_epoch_current(self, epoch: int) -> bool:
        return int(epoch) == self.turn_epoch

    def update_playback_state(
        self,
        *,
        playing: bool,
        active_utterance_id: str | None = None,
        spoken_utterance_ids: list[str] | None = None,
    ) -> None:
        self.assistant_playing = bool(playing)
        self.active_playback_utterance_id = active_utterance_id
        if spoken_utterance_ids is not None:
            self.spoken_utterance_ids = {str(x) for x in spoken_utterance_ids if x}

    def begin_turn(
        self,
        user_text: str,
        *,
        utterance_id: str | None = None,
        channel: str = "fast_chat",
        input_source: str = "text",
        clear_pending_supplement: bool = True,
    ) -> int:
        """Start a fresh generation turn and return its `turn_epoch`."""
        if clear_pending_supplement:
            self._pending_supplement_text = ""
        self.turn_epoch += 1
        self.active = ActiveTurnState(
            epoch=self.turn_epoch,
            utterance_id=utterance_id,
            user_text=user_text.strip(),
            channel=channel,
            input_source="voice" if input_source == "voice" else "text",
        )
        return self.turn_epoch

    def attach_task(self, epoch: int, task: asyncio.Task[None]) -> None:
        if self.active is not None and self.active.epoch == epoch:
            self.active.task = task

    def record_emitted_chunk(
        self,
        epoch: int,
        utterance_id: str,
        text_chunk: str,
        *,
        chunk_id: str | None = None,
        channel: str | None = None,
    ) -> None:
        if self.active is None or self.active.epoch != epoch:
            return
        self.active.utterance_id = utterance_id
        if channel:
            self.active.channel = channel
        if text_chunk:
            key = chunk_id or utterance_id
            self.active.emitted_chunks.append((key, text_chunk))

    def finish_turn(self, epoch: int) -> None:
        if self.active is not None and self.active.epoch == epoch:
            self.active = None

    def _has_spoken_current_turn(self, state: ActiveTurnState) -> bool:
        if state.utterance_id and state.utterance_id in self.spoken_utterance_ids:
            return True
        for chunk_id, _ in state.emitted_chunks:
            if chunk_id in self.spoken_utterance_ids:
                return True
        if self.assistant_playing and state.utterance_id and self.active_playback_utterance_id == state.utterance_id:
            return True
        return False

    def extract_spoken_text(self, state: ActiveTurnState) -> str:
        """Return ONLY the Chinese subtitle portion actually played from the loudspeaker."""
        if not state.emitted_chunks:
            return ""
        # Check chunk-level IDs first for surgical sentence truncation.
        chunk_matches = [
            text for cid, text in state.emitted_chunks if cid in self.spoken_utterance_ids
        ]
        if chunk_matches:
            return "".join(chunk_matches).strip()
        # Turn-level utterance_id receipt: all emitted chunks for this utterance were started.
        if state.utterance_id and (
            state.utterance_id in self.spoken_utterance_ids
            or (self.assistant_playing and self.active_playback_utterance_id == state.utterance_id)
        ):
            return "".join(text for _, text in state.emitted_chunks).strip()
        return ""

    async def _emit_interrupt(self, action: str, reason: str) -> None:
        if self._broadcast_interrupt is None:
            return
        await self._broadcast_interrupt(
            {
                "type": "stt.interrupt",
                "turn_epoch": self.turn_epoch,
                "action": action,
                "reason": reason,
            }
        )

    async def interrupt_active(self, *, reason: str = "user_chat", commit_spoken: bool = True) -> dict[str, Any]:
        """Hard-interrupt active generation/playback, advance `turn_epoch`, commit spoken-only memory."""
        prev = self.active
        has_live = (
            (prev is not None and prev.task is not None and not prev.task.done())
            or self.assistant_playing
            or (prev is not None and bool(prev.emitted_chunks))
        )
        if not has_live and prev is None:
            return {"interrupted": False, "epoch": self.turn_epoch, "committed_text": ""}

        self.turn_epoch += 1
        committed = ""
        if prev is not None:
            self.last_interrupted_source = prev.input_source
            if prev.task is not None and not prev.task.done():
                prev.task.cancel()
            if commit_spoken and not prev.spoken_committed:
                committed = self.extract_spoken_text(prev)
                if committed and self._commit_memory is not None:
                    prev.spoken_committed = True
                    try:
                        await self._commit_memory(prev.user_text, committed, prev.channel)
                    except Exception as exc:
                        logger.warning("Failed to commit truncated spoken memory: %s", exc)
        self.active = None
        await self._emit_interrupt("abort", reason)
        return {
            "interrupted": True,
            "epoch": self.turn_epoch,
            "committed_text": committed,
        }

    async def notify_user_speech_onset(
        self,
        partial_text: str,
        *,
        reason: str = "speech_word",
        min_word_chars_while_playing: int = 2,
    ) -> dict[str, Any]:
        """Cut off assistant playback/generation IMMEDIATELY on confirmed partial words (ignores 1-char noise flickers)."""
        clean = (partial_text or "").strip()
        word_count = _count_real_word_chars(clean)
        if word_count < 1:
            return {"action": "ignored"}

        prev = self.active
        has_active_turn = prev is not None and (
            (prev.task is not None and not prev.task.done()) or bool(prev.emitted_chunks)
        )
        # While loudspeaker is actively playing, require >=2 confirmed word chars so transient 1-syllable
        # room-echo/breath flickers never chop off Kurisu's voice 0.2s after she opens her mouth!
        is_speaking_now = self.assistant_playing or (
            prev is not None and self._has_spoken_current_turn(prev)
        )
        if is_speaking_now and word_count < max(1, int(min_word_chars_while_playing)):
            return {"action": "ignored_short_flicker"}
        if has_active_turn and prev is not None:
            if not self._has_spoken_current_turn(prev):
                # Pre-speech supplement onset: cancel un-voiced draft & hold user_text until final transcript arrives.
                if prev.user_text:
                    self._pending_supplement_text = (
                        f"{self._pending_supplement_text}\n{prev.user_text}".strip()
                        if self._pending_supplement_text
                        else prev.user_text
                    )
                await self.interrupt_active(reason=reason, commit_spoken=False)
                return {
                    "action": "supplement_hold",
                    "epoch": self.turn_epoch,
                    "pending_user_text": self._pending_supplement_text,
                }

            # Post-speech onset: immediately abort TTS + playback & commit spoken-only portion!
            res = await self.interrupt_active(reason=reason, commit_spoken=True)
            return {
                "action": "interrupted_onset",
                "epoch": res["epoch"],
                "committed_text": res["committed_text"],
            }

        if self.assistant_playing:
            res = await self.interrupt_active(reason=reason, commit_spoken=False)
            return {
                "action": "interrupted_onset",
                "epoch": res["epoch"],
                "committed_text": "",
            }

        return {"action": "listening"}

    async def handle_user_speech(
        self,
        new_text: str,
        *,
        reason: str = "speech_word",
        launch_chat: LaunchChatFn,
    ) -> dict[str, Any]:
        """Route finalized user speech into supplement (pre-speech) or hard interrupt (post-speech)."""
        clean = (new_text or "").strip()
        if not _contains_real_words(clean):
            return {"action": "ignored"}

        if self._pending_supplement_text:
            combined = f"{self._pending_supplement_text}\n{clean}".strip()
            self._pending_supplement_text = ""
            new_epoch = self.begin_turn(combined, input_source="voice")
            await launch_chat(combined, new_epoch)
            return {
                "action": "supplemented",
                "epoch": new_epoch,
                "combined_text": combined,
            }

        prev = self.active
        if prev is not None and (
            (prev.task is not None and not prev.task.done()) or bool(prev.emitted_chunks)
        ):
            if not self._has_spoken_current_turn(prev):
                # Pre-speech supplement: merge onto previous un-answered prompt & regenerate!
                combined = f"{prev.user_text}\n{clean}".strip() if prev.user_text else clean
                await self.interrupt_active(reason=reason, commit_spoken=False)
                new_epoch = self.begin_turn(combined, input_source="voice")
                await launch_chat(combined, new_epoch)
                return {
                    "action": "supplemented",
                    "epoch": new_epoch,
                    "combined_text": combined,
                }

            # Post-speech hard interrupt: truncate memory to spoken-only, abort, reply to new text.
            res = await self.interrupt_active(reason=reason, commit_spoken=True)
            new_epoch = self.begin_turn(clean, input_source="voice")
            await launch_chat(clean, new_epoch)
            return {
                "action": "interrupted",
                "epoch": new_epoch,
                "committed_text": res["committed_text"],
                "text": clean,
            }

        if self.assistant_playing:
            await self.interrupt_active(reason=reason, commit_spoken=False)

        new_epoch = self.begin_turn(clean, input_source="voice")
        await launch_chat(clean, new_epoch)
        return {"action": "started", "epoch": new_epoch, "text": clean}
