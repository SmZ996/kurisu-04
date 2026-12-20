"""Streaming `[exp:xxx]` / `[motion:yyy]` tag stripper, whitelist normalizer, and chunker.

Guarantees:
1. Partial tags split across SSE chunks (e.g. `"[e"` + `"xp:so"` + `"ft]"`) NEVER leak into
   bubble subtitle text.
2. Valid expression/motion names are case-normalized strictly against
   `shared/protocol_constants.json` (e.g. `consider` -> `Consider`, motion `pleased` -> `Pleased`).
3. Unknown/hallucinated tags (e.g. `[exp:happy]`, `[motion:wave]`) are silently dropped.
4. Ordinary square brackets (e.g. `[F8]`, `[0]`, `[INFO]`) pass through untouched.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.protocol import EXPRESSIONS, MOTIONS

_EXPR_BY_LOWER: dict[str, str] = {name.lower(): name for name in EXPRESSIONS}
_MOTION_BY_LOWER: dict[str, str] = {name.lower(): name for name in MOTIONS}

_VALID_PREFIXES = ("exp:", "motion:", "ja:", "jp:")
_MAX_TAG_BUFFER_LEN = 48
_MAX_SPOKEN_TAG_BUFFER_LEN = 480
_SENTENCE_DELIMITERS = frozenset("。！？!?；;\n")
_CLAUSE_DELIMITERS = frozenset("，,、")
_OPEN_PARENS = frozenset("（(【")
_CLOSE_PARENS = frozenset("）)】")
_SPOKEN_CLOSERS = frozenset("」』）)\"'")


def _split_spoken_sentences(spoken: str) -> list[str]:
    """Split a multi-sentence `[ja:...]` block into individual Japanese sentences for 1-to-1 pairing."""
    raw = (spoken or "").strip()
    if not raw:
        return []
    parts: list[str] = []
    buf: list[str] = []
    n = len(raw)
    i = 0
    while i < n:
        ch = raw[i]
        buf.append(ch)
        if ch in _SENTENCE_DELIMITERS:
            while i + 1 < n and (raw[i + 1] in _SENTENCE_DELIMITERS or raw[i + 1] in _SPOKEN_CLOSERS):
                i += 1
                buf.append(raw[i])
            piece = "".join(buf).strip()
            if piece:
                parts.append(piece)
            buf = []
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def normalize_expression(raw: str | None) -> str | None:
    if not raw:
        return None
    return _EXPR_BY_LOWER.get(raw.strip().lower())


def normalize_motion(raw: str | None) -> str | None:
    if not raw:
        return None
    return _MOTION_BY_LOWER.get(raw.strip().lower())


def _is_potential_tag_prefix(candidate: str) -> bool:
    """Return True if `candidate` (without leading `[`) can still grow into `[exp:...]` or `[motion:...]`."""
    low = candidate.lower()
    if not low:
        return True
    for prefix in _VALID_PREFIXES:
        if prefix.startswith(low) or low.startswith(prefix):
            return True
    return False


def _max_buffer_for_candidate(candidate: str) -> int:
    low = candidate.lower()
    if low.startswith("ja:") or low.startswith("jp:"):
        return _MAX_SPOKEN_TAG_BUFFER_LEN
    return _MAX_TAG_BUFFER_LEN


def _parse_complete_tag(inner: str) -> tuple[str | None, str | None, str | None] | None:
    """If `inner` is an `exp:`, `motion:`, or `ja:`/`jp:` tag, return `(expr, motion, spoken_ja)`. Else `None`."""
    low = inner.lower()
    if low.startswith("exp:"):
        return (normalize_expression(inner[4:]), None, None)
    if low.startswith("motion:"):
        return (None, normalize_motion(inner[7:]), None)
    if low.startswith("ja:") or low.startswith("jp:"):
        spoken = inner[3:].strip()
        return (None, None, spoken or None)
    return None


@dataclass
class ParsedSegment:
    text: str = ""
    expression: str | None = None
    motion: str | None = None
    spoken_text: str | None = None


class StreamingTagStripper:
    """Incremental parser that strips `[exp:...]`, `[motion:...]`, and `[ja:...]` across arbitrary chunk splits."""

    def __init__(self) -> None:
        self._buf: str = ""
        self._in_tag: bool = False
        self._trim_leading_space: bool = False

    def feed_segments(self, chunk: str) -> list[ParsedSegment]:
        """Parse `chunk` into ordered `ParsedSegment` items without overwriting tags across sentences in one chunk."""
        segments: list[ParsedSegment] = []
        out_chars: list[str] = []
        expression: str | None = None
        motion: str | None = None
        spoken_parts: list[str] = []

        def _flush_current() -> None:
            nonlocal out_chars, expression, motion, spoken_parts
            txt = "".join(out_chars)
            spk = " ".join(spoken_parts).strip() or None
            if txt or expression is not None or motion is not None or spk is not None:
                segments.append(
                    ParsedSegment(
                        text=txt,
                        expression=expression,
                        motion=motion,
                        spoken_text=spk,
                    )
                )
            out_chars = []
            expression = None
            motion = None
            spoken_parts = []

        for ch in chunk:
            if not self._in_tag:
                if ch == "[":
                    self._in_tag = True
                    self._buf = ""
                else:
                    if self._trim_leading_space and ch in (" ", "\t"):
                        continue
                    self._trim_leading_space = False
                    out_chars.append(ch)
                continue

            # Inside a candidate `[ ...` sequence
            if ch == "]":
                parsed = _parse_complete_tag(self._buf)
                self._in_tag = False
                if parsed is not None:
                    # If visible text of a previous sentence already accumulated, emit it before applying next sentence's tags!
                    if out_chars:
                        _flush_current()
                    expr, mot, spk = parsed
                    if expr is not None:
                        expression = expr
                    if mot is not None:
                        motion = mot
                    if spk is not None:
                        spoken_parts.append(spk)
                    if not out_chars:
                        self._trim_leading_space = True
                else:
                    # Not a Kurisu tag -> preserve literal brackets
                    out_chars.append("[")
                    out_chars.append(self._buf)
                    out_chars.append("]")
                    self._trim_leading_space = False
                self._buf = ""
                continue

            if ch == "[":
                # Nested `[` means the previous open bracket was literal text
                out_chars.append("[")
                out_chars.append(self._buf)
                self._buf = ""
                self._trim_leading_space = False
                continue

            self._buf += ch
            if not _is_potential_tag_prefix(self._buf) or len(self._buf) > _max_buffer_for_candidate(self._buf):
                # Definitely not an `[exp:...]`, `[motion:...]`, or `[ja:...]` tag -> flush literally
                out_chars.append("[")
                out_chars.append(self._buf)
                self._buf = ""
                self._in_tag = False
                self._trim_leading_space = False

        _flush_current()
        return segments

    def feed(self, chunk: str) -> ParsedSegment:
        segs = self.feed_segments(chunk)
        if not segs:
            return ParsedSegment()
        if len(segs) == 1:
            return segs[0]
        text = "".join(s.text for s in segs)
        expr: str | None = None
        mot: str | None = None
        spks: list[str] = []
        for s in segs:
            if s.expression is not None:
                expr = s.expression
            if s.motion is not None:
                mot = s.motion
            if s.spoken_text:
                spks.append(s.spoken_text)
        return ParsedSegment(
            text=text,
            expression=expr,
            motion=mot,
            spoken_text=" ".join(spks).strip() or None,
        )

    def flush(self) -> ParsedSegment:
        if not self._in_tag:
            return ParsedSegment()
        raw = self._buf
        self._buf = ""
        self._in_tag = False
        low = raw.lower()
        # Drop truncated dangling `[exp:...` or `[motion:...` so partial tag never leaks to bubble
        if any(low.startswith(p) or p.startswith(low) for p in _VALID_PREFIXES) and raw:
            return ParsedSegment()
        return ParsedSegment(text="[" + raw)


@dataclass
class EmittedBubbleChunk:
    text: str
    expression: str | None = None
    motion: str | None = None
    spoken_text: str | None = None


class StreamingBubbleChunker:
    """Combines `StreamingTagStripper` with punctuation-based streaming sentence splitting."""

    def __init__(self, *, soft_max_chars: int = 90) -> None:
        self._stripper = StreamingTagStripper()
        self._soft_max_chars = soft_max_chars
        self._text_buf: str = ""
        self._pending_expr: str | None = None
        self._pending_motion: str | None = None
        self._pending_spoken: list[str] = []
        self._paren_depth: int = 0
        self._flush_on_paren_close: bool = False

    def _consume_segment(self, seg: ParsedSegment) -> list[EmittedBubbleChunk]:
        emitted: list[EmittedBubbleChunk] = []
        # If a new `[ja:...]` block starts while leftover JA sentences from the previous tag block remain
        # and we have pending un-punctuated text, flush them together before queueing the new block.
        if seg.spoken_text and self._pending_spoken and self._text_buf.strip():
            chunk_text = self._text_buf.strip()
            self._text_buf = ""
            emitted.append(
                EmittedBubbleChunk(
                    text=chunk_text,
                    expression=self._pending_expr,
                    motion=self._pending_motion,
                    spoken_text=" ".join(self._pending_spoken).strip() or None,
                )
            )
            self._pending_expr = None
            self._pending_motion = None
            self._pending_spoken = []

        if seg.expression is not None:
            self._pending_expr = seg.expression
        if seg.motion is not None:
            self._pending_motion = seg.motion
        if seg.spoken_text:
            self._pending_spoken.extend(_split_spoken_sentences(seg.spoken_text))

        for ch in seg.text:
            self._text_buf += ch
            if ch in _OPEN_PARENS:
                self._paren_depth += 1
            elif ch in _CLOSE_PARENS and self._paren_depth > 0:
                self._paren_depth -= 1

            is_delim = ch in _SENTENCE_DELIMITERS or (
                ch in _CLAUSE_DELIMITERS and len(self._text_buf) >= self._soft_max_chars
            )
            if is_delim and self._paren_depth > 0 and len(self._text_buf) < self._soft_max_chars:
                self._flush_on_paren_close = True
                continue

            should_flush = is_delim or (
                self._flush_on_paren_close and self._paren_depth == 0
            )
            if should_flush:
                self._flush_on_paren_close = False
                self._paren_depth = 0
                chunk_text = self._text_buf.strip()
                self._text_buf = ""
                if chunk_text:
                    spoken_one = self._pending_spoken.pop(0) if self._pending_spoken else None
                    emitted.append(
                        EmittedBubbleChunk(
                            text=chunk_text,
                            expression=self._pending_expr,
                            motion=self._pending_motion,
                            spoken_text=spoken_one,
                        )
                    )
                    self._pending_expr = None
                    self._pending_motion = None
        return emitted

    def feed(self, token_chunk: str) -> list[EmittedBubbleChunk]:
        out: list[EmittedBubbleChunk] = []
        for seg in self._stripper.feed_segments(token_chunk):
            out.extend(self._consume_segment(seg))
        return out

    def finish(self) -> list[EmittedBubbleChunk]:
        emitted = self._consume_segment(self._stripper.flush())
        tail = self._text_buf.strip()
        self._text_buf = ""
        spoken_joined = " ".join(self._pending_spoken).strip() or None
        if (
            tail
            or self._pending_expr is not None
            or self._pending_motion is not None
            or spoken_joined is not None
        ):
            emitted.append(
                EmittedBubbleChunk(
                    text=tail,
                    expression=self._pending_expr,
                    motion=self._pending_motion,
                    spoken_text=spoken_joined,
                )
            )
            self._pending_expr = None
            self._pending_motion = None
            self._pending_spoken = []
        return emitted
