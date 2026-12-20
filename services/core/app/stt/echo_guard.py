"""Semantic echo guard filtering extreme loudspeaker leakage during auto STT mode."""

from __future__ import annotations

import re
import time
from collections import Counter, deque
from dataclasses import dataclass

_STRIP_PUNCT_RE = re.compile(
    r"[\s，。！？；：、,.!?;:\"'`()（）\[\]【】{}<>《》…—\-_~～♪★☆]+"
)


def normalize_for_echo(text: str) -> str:
    """Lowercase and strip punctuation/whitespace for robust CJK/JP/EN overlap comparison."""
    return _STRIP_PUNCT_RE.sub("", (text or "").strip().lower())


def compute_overlap_ratio(candidate: str, reference: str) -> float:
    """Return `[0.0, 1.0]` normalized overlap between an STT transcript and assistant line."""
    cand = normalize_for_echo(candidate)
    ref = normalize_for_echo(reference)
    if not cand or not ref:
        return 0.0
    if cand in ref:
        # Exact substring leakage from speaker output.
        return 1.0 if len(cand) >= 2 else 0.5

    # Character multiset overlap against candidate length catches truncated/partial echoes.
    cand_cnt = Counter(cand)
    ref_cnt = Counter(ref)
    common = sum(min(cnt, ref_cnt[ch]) for ch, cnt in cand_cnt.items())
    return common / float(len(cand))


@dataclass(frozen=True)
class _SpokenRecord:
    text_norm: str
    raw_text: str
    utterance_id: str | None
    recorded_at: float


class SemanticEchoGuard:
    """Tracks recent assistant speech lines (ZH + JA) and drops loudspeaker self-echoes."""

    def __init__(
        self,
        *,
        history_window_sec: float = 4.0,
        stop_grace_sec: float = 0.8,
        overlap_threshold: float = 0.72,
    ) -> None:
        self.history_window_sec = float(history_window_sec)
        self.stop_grace_sec = float(stop_grace_sec)
        self.overlap_threshold = float(overlap_threshold)

        self._lines: deque[_SpokenRecord] = deque(maxlen=40)
        self.playing: bool = False
        self.last_stopped_ts: float = 0.0
        self.active_utterance_id: str | None = None
        self.spoken_utterance_ids: list[str] = []

    def update_playback_state(
        self,
        *,
        playing: bool,
        active_utterance_id: str | None = None,
        spoken_utterance_ids: list[str] | None = None,
        now_ts: float | None = None,
    ) -> None:
        ts = time.time() if now_ts is None else float(now_ts)
        if self.playing and not playing:
            self.last_stopped_ts = ts
        self.playing = bool(playing)
        self.active_utterance_id = active_utterance_id
        if spoken_utterance_ids is not None:
            self.spoken_utterance_ids = [str(x) for x in spoken_utterance_ids if x]

    def record_assistant_line(
        self,
        text: str,
        *,
        spoken_text: str | None = None,
        utterance_id: str | None = None,
        now_ts: float | None = None,
    ) -> None:
        """Register both Chinese subtitle and optional Japanese spoken audio text."""
        ts = time.time() if now_ts is None else float(now_ts)
        self._prune(ts)
        for item in (text, spoken_text or ""):
            norm = normalize_for_echo(item)
            if norm:
                self._lines.append(
                    _SpokenRecord(
                        text_norm=norm,
                        raw_text=item.strip(),
                        utterance_id=utterance_id,
                        recorded_at=ts,
                    )
                )

    def _prune(self, now_ts: float) -> None:
        cutoff = now_ts - self.history_window_sec
        while self._lines and self._lines[0].recorded_at < cutoff:
            self._lines.popleft()

    def is_playback_active_or_recent(self, now_ts: float | None = None) -> bool:
        ts = time.time() if now_ts is None else float(now_ts)
        if self.playing:
            return True
        if self.last_stopped_ts > 0.0 and (ts - self.last_stopped_ts) <= self.stop_grace_sec:
            return True
        return False

    def max_overlap(self, transcript: str, *, now_ts: float | None = None) -> float:
        ts = time.time() if now_ts is None else float(now_ts)
        self._prune(ts)
        if not self._lines:
            return 0.0
        return max(compute_overlap_ratio(transcript, rec.text_norm) for rec in self._lines)

    def should_drop_as_echo(
        self,
        transcript: str,
        *,
        mode: str = "auto",
        now_ts: float | None = None,
    ) -> bool:
        """Return True iff transcript looks like loudspeaker self-echo during auto listening."""
        if mode != "auto":
            return False
        ts = time.time() if now_ts is None else float(now_ts)
        if not self.is_playback_active_or_recent(ts):
            return False
        norm = normalize_for_echo(transcript)
        if not norm:
            return True
        return self.max_overlap(transcript, now_ts=ts) >= self.overlap_threshold
