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


def test_double_punctuation_never_steals_next_ja_voice_line() -> None:
    """Exact driver screenshot reproduction: `哈……？！` must never split off `"！"` to steal sentence 2's JA audio."""
    # Case A: Combined `[ja:...]` with `？！` in both JA and ZH, tested under both bulk and split-packet streaming
    raw = (
        "[exp:flustered][ja:はあ……？！見せたことないなんて当たり前でしょ、バカ！]"
        "哈……？！没给你看过不是理所当然的吗，笨蛋！"
        "[ja:昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！]"
        "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！"
    )
    chunker = StreamingBubbleChunker()
    chunks = chunker.feed(raw) + chunker.finish()
    assert [(c.text, c.spoken_text) for c in chunks] == [
        ("哈……？！", "はあ……？！"),
        ("没给你看过不是理所当然的吗，笨蛋！", "見せたことないなんて当たり前でしょ、バカ！"),
        (
            "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！",
            "昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！",
        ),
    ]

    # Split SSE packet right between `？` and `！`: lone `"！"` chunk must have `spoken_text=None`!
    split_chunker = StreamingBubbleChunker()
    split_out = []
    for tok in [
        "[exp:flustered][ja:はあ……？！見せたことないなんて当たり前でしょ、バカ！]哈……？",
        "！没给你看过不是理所当然的吗，笨蛋！",
        "[ja:昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！]就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！",
    ]:
        split_out.extend(split_chunker.feed(tok))
    split_out.extend(split_chunker.finish())
    assert "".join(c.text for c in split_out) == (
        "哈……？！没给你看过不是理所当然的吗，笨蛋！就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！"
    )
    voiced_pairs = [(c.text, c.spoken_text) for c in split_out if c.spoken_text]
    assert voiced_pairs == [
        ("哈……？", "はあ……？！"),
        ("没给你看过不是理所当然的吗，笨蛋！", "見せたことないなんて当たり前でしょ、バカ！"),
        (
            "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！",
            "昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！",
        ),
    ]


def test_single_comma_ja_holds_short_interjection_and_extra_ja_never_leaks_across_tags() -> None:
    # Case B: Single `[ja:...]` uses Japanese comma `、` while Chinese splits `哈……？！` + main clause
    raw_comma = (
        "[exp:flustered][ja:はあ……、見せたことないなんて当たり前でしょ、バカ！]"
        "哈……？！没给你看过不是理所当然的吗，笨蛋！"
        "[ja:昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！]"
        "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！"
    )
    c1 = StreamingBubbleChunker()
    out1 = c1.feed(raw_comma) + c1.finish()
    assert [(c.text, c.spoken_text) for c in out1] == [
        (
            "哈……？！没给你看过不是理所当然的吗，笨蛋！",
            "はあ……、見せたことないなんて当たり前でしょ、バカ！",
        ),
        (
            "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！",
            "昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！",
        ),
    ]

    # Case C: `[ja:...]` has 2 sentence delimiters (`？` + `！`) while Chinese uses comma (`，笨蛋！`):
    # trailing `"バカ！"` must stay with sentence 1 and NEVER shift into sentence 2!
    raw_extra_ja = (
        "[ja:見せたことないなんて普通でしょ？バカ！]没给你看过不是理所当然的吗，笨蛋！"
        "[ja:昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！]"
        "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！"
    )
    c2 = StreamingBubbleChunker()
    out2 = c2.feed(raw_extra_ja) + c2.finish()
    assert [(c.text, c.spoken_text) for c in out2] == [
        ("没给你看过不是理所当然的吗，笨蛋！", "見せたことないなんて普通でしょ？ バカ！"),
        (
            "就算去翻以前的照片大概会有……但也绝对不会拿给你看的啦！",
            "昔の写真を掘り返せばあるかもしれないけど……絶対に見せないんだから！",
        ),
    ]
