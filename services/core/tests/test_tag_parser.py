"""Unit tests for streaming `[exp:...]` / `[motion:...]` tag stripping and chunking."""

from __future__ import annotations

from app.router.tag_parser import (
    StreamingBubbleChunker,
    StreamingTagStripper,
    normalize_expression,
    normalize_motion,
)


def test_case_normalization_and_hallucination_filtering() -> None:
    assert normalize_expression("SOFT") == "soft"
    assert normalize_expression("Thinking") == "thinking"
    assert normalize_expression("happy") is None

    # Motion names have mixed casing in Kurisu04.model3.json
    assert normalize_motion("consider") == "Consider"
    assert normalize_motion("pleased") == "Pleased"
    assert normalize_motion("flustered") == "Flustered"
    assert normalize_motion("inthepicture") == "InThePicture"
    assert normalize_motion("TILT") == "tilt"
    assert normalize_motion("wave") is None


def test_cross_chunk_split_tags_never_leak_into_text() -> None:
    stripper = StreamingTagStripper()
    tokens = [
        "[e",
        "xp:SO",
        "FT] ",
        "看你",
        "打开游戏了[mo",
        "tion:consider]。",
        "[exp:happy]",
        "[motion:wave]",
        "顺便一提[F8]能按。",
    ]
    texts: list[str] = []
    expressions: list[str] = []
    motions: list[str] = []

    for tok in tokens:
        seg = stripper.feed(tok)
        texts.append(seg.text)
        if seg.expression:
            expressions.append(seg.expression)
        if seg.motion:
            motions.append(seg.motion)
    tail = stripper.flush()
    texts.append(tail.text)

    merged = "".join(texts)
    assert merged == "看你打开游戏了。顺便一提[F8]能按。"
    assert "[exp" not in merged
    assert "[motion" not in merged
    assert expressions == ["soft"]
    assert motions == ["Consider"]


def test_truncated_dangling_tag_dropped_on_flush() -> None:
    stripper = StreamingTagStripper()
    seg1 = stripper.feed("没问题[exp:so")
    seg2 = stripper.flush()
    assert seg1.text == "没问题"
    assert seg2.text == ""


def test_bubble_chunker_attaches_tags_and_splits_sentences() -> None:
    chunker = StreamingBubbleChunker()
    chunks = []
    for tok in ["[exp:pleased][motion:pleased] ", "第一句", "结束。", "[exp:annoyed]", "第二句！"]:
        chunks.extend(chunker.feed(tok))
    chunks.extend(chunker.finish())

    assert len(chunks) == 2
    assert chunks[0].text == "第一句结束。"
    assert chunks[0].expression == "pleased"
    assert chunks[0].motion == "Pleased"  # case-corrected to exact clip stem!

    assert chunks[1].text == "第二句！"
    assert chunks[1].expression == "annoyed"
    assert chunks[1].motion is None
