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

import re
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
_SPOKEN_CLOSERS = frozenset("」』）)】\"'”’")

_STAGE_DIRECTION_RE = re.compile(
    r"(?:（[^（）]{1,24}）|\([^()\n]{1,24}\)|【[^【】]{1,24}】)"
)


def speakable_unit_count(raw_text: str) -> int:
    """Count approximate spoken syllable/character units after stripping stage directions.

    - Each CJK ideograph or Japanese kana character counts as 1 unit.
    - Each contiguous ASCII alphanumeric word (including contractions like `don't`) counts as 2 units.
    - Pure punctuation, symbols, whitespace, or stage-direction parentheticals count as 0.
    """
    cleaned = _STAGE_DIRECTION_RE.sub("", raw_text or "").strip()
    if not cleaned:
        return 0
    units = 0
    in_ascii_word = False
    for ch in cleaned:
        if ch.isascii() and ch.isalnum():
            if not in_ascii_word:
                units += 2
                in_ascii_word = True
        elif in_ascii_word and ch in ("'", "’"):
            continue
        else:
            in_ascii_word = False
            if ch.isalnum():
                units += 1
    return units


def _should_hold_for_single_ja_continuation(
    chunk_text: str,
    pending_spoken: list[str],
    soft_max_chars: int,
) -> bool:
    """Return True when one unsplit multi-clause `[ja:...]` clearly covers beyond `chunk_text`.

    Prevents `[ja:はあ……、見せたことないなんて当たり前でしょ、バカ！]哈……？！没给你看过不是理所当然的吗，笨蛋！`
    from spending the entire 22-char Japanese voice line on the 1-char `"哈……？！"` interjection and
    leaving the main Chinese clause without `spoken_text` (which would trigger duplicate fallback TTS).
    """
    if len(pending_spoken) != 1 or len(chunk_text) >= soft_max_chars:
        return False
    sub_units = speakable_unit_count(chunk_text)
    if sub_units == 0:
        return False
    ja_line = pending_spoken[0]
    ja_units = speakable_unit_count(ja_line)
    if sub_units <= 4 and ja_units >= sub_units + 6:
        return True
    has_ja_clause_pause = any(c in ja_line for c in ("、", "，", ",", "…", "‥", "―", "—", "　", " "))
    if has_ja_clause_pause and ja_units >= sub_units + 8 and ja_units >= int(sub_units * 1.8):
        return True
    return False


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

    def _consume_segment(
        self,
        seg: ParsedSegment,
        batch_out: list[EmittedBubbleChunk] | None = None,
    ) -> list[EmittedBubbleChunk]:
        emitted: list[EmittedBubbleChunk] = []
        # When a new `[ja:...]` block starts, isolate any state remaining from the previous tag block:
        # - If un-punctuated (or held) text is buffered, flush it paired with `_pending_spoken`.
        # - If previous text already flushed on punctuation yet the previous `[ja:...]` had an extra
        #   sentence (e.g. `[ja:普通でしょ？バカ！]…吗，笨蛋！[ja:次の文]`), merge that leftover onto the
        #   just-emitted chunk (or emit an audio continuation) so it never shifts into the next sentence.
        if seg.spoken_text and (self._pending_spoken or self._text_buf.strip()):
            leftover_spoken = " ".join(self._pending_spoken).strip() or None
            if self._text_buf.strip():
                chunk_text = self._text_buf.strip()
                self._text_buf = ""
                self._paren_depth = 0
                self._flush_on_paren_close = False
                has_speakable = speakable_unit_count(chunk_text) > 0
                emitted.append(
                    EmittedBubbleChunk(
                        text=chunk_text,
                        expression=self._pending_expr,
                        motion=self._pending_motion,
                        spoken_text=leftover_spoken if has_speakable else None,
                    )
                )
                if has_speakable:
                    self._pending_spoken = []
                    leftover_spoken = None
                self._pending_expr = None
                self._pending_motion = None

            if leftover_spoken:
                target_prev = emitted[-1] if emitted else (batch_out[-1] if batch_out else None)
                if target_prev is not None:
                    prev_spk = target_prev.spoken_text
                    target_prev.spoken_text = (
                        f"{prev_spk} {leftover_spoken}".strip() if prev_spk else leftover_spoken
                    )
                else:
                    emitted.append(
                        EmittedBubbleChunk(
                            text="",
                            expression=self._pending_expr,
                            motion=self._pending_motion,
                            spoken_text=leftover_spoken,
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

        text = seg.text
        n = len(text)
        i = 0
        while i < n:
            ch = text[i]
            self._text_buf += ch
            if ch in _OPEN_PARENS:
                self._paren_depth += 1
            elif ch in _CLOSE_PARENS and self._paren_depth > 0:
                self._paren_depth -= 1

            is_delim = ch in _SENTENCE_DELIMITERS or (
                ch in _CLAUSE_DELIMITERS and len(self._text_buf) >= self._soft_max_chars
            )
            if is_delim:
                # Absorb consecutive trailing delimiters & closing quotes/brackets (e.g. `哈……？！`, `笨蛋！”`)
                # symmetrically with `_split_spoken_sentences` so `"！"` never splits off as a ghost chunk.
                while i + 1 < n and (
                    text[i + 1] in _SENTENCE_DELIMITERS or text[i + 1] in _SPOKEN_CLOSERS
                ):
                    i += 1
                    nxt = text[i]
                    self._text_buf += nxt
                    if nxt in _CLOSE_PARENS and self._paren_depth > 0:
                        self._paren_depth -= 1

            if is_delim and self._paren_depth > 0 and len(self._text_buf) < self._soft_max_chars:
                self._flush_on_paren_close = True
            else:
                should_flush = is_delim or (
                    self._flush_on_paren_close and self._paren_depth == 0
                )
                if should_flush and not _should_hold_for_single_ja_continuation(
                    self._text_buf,
                    self._pending_spoken,
                    self._soft_max_chars,
                ):
                    self._flush_on_paren_close = False
                    self._paren_depth = 0
                    chunk_text = self._text_buf.strip()
                    self._text_buf = ""
                    if chunk_text:
                        has_speakable = speakable_unit_count(chunk_text) > 0
                        spoken_one = (
                            self._pending_spoken.pop(0)
                            if (has_speakable and self._pending_spoken)
                            else None
                        )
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
            i += 1
        return emitted

    def feed(self, token_chunk: str) -> list[EmittedBubbleChunk]:
        out: list[EmittedBubbleChunk] = []
        for seg in self._stripper.feed_segments(token_chunk):
            out.extend(self._consume_segment(seg, out))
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
