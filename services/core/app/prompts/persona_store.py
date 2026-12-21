"""Thread-safe Persona & Situational Prompt Store supporting visual tuning, presets, and JSON import/export."""

from __future__ import annotations

import copy
import json
import os
import re
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT
from app.protocol import EXPRESSIONS, MOTIONS

DEFAULT_PERSONA_PATH = REPO_ROOT / "config" / "persona.default.json"
CUSTOM_PERSONA_PATH = REPO_ROOT / "config" / "persona.custom.json"

_EXPR_LIST = ", ".join(EXPRESSIONS)
_MOTION_LIST = ", ".join(MOTIONS)

# Locked technical contract appended automatically so user edits never break Live2D animation tags.
LIVE2D_TAG_PROTOCOL_BLOCKS: dict[str, str] = {
    "zh-CN": (
        "【Live2D 神态演出驱动协议（系统自动挂载）】\n"
        "- 你可以自然插入表情与动作标签来驱动自己的 Live2D 身体神态，格式严格为 `[exp:表情名]` 与 `[motion:动作名]`，放在句首或情绪转折处，一轮回复最多使用 1～2 次。\n"
        f"- 合法表情枚举（10 个）：{_EXPR_LIST}\n"
        f"- 合法动作枚举（26 个，严格区分大小写）：{_MOTION_LIST}\n"
        "- 除上述方括号标签外，不要写括号或星号舞台动作旁白（例如“（推眼镜）”“*叹气*”）。"
    ),
    "en": (
        "[Live2D Expression & Motion Protocol (Auto-attached)]\n"
        "- Insert expression/motion tags naturally to drive your Live2D rig: strictly `[exp:expression]` and `[motion:motion]`, placed at sentence openings or emotional turns (at most 1–2 pairs per reply).\n"
        f"- Valid expressions (10): {_EXPR_LIST}\n"
        f"- Valid motions (26, case-sensitive): {_MOTION_LIST}\n"
        "- Do not write parenthetical or asterisk stage directions (e.g. `(pushes glasses)`, `*sigh*`)."
    ),
    "ja": (
        "【Live2D 表情・モーション制御プロトコル（自動付与）】\n"
        "- 会話の冒頭や感情の切り替わりに、`[exp:表情名]` と `[motion:動作名]` を自然に入れて Live2D の表現を動かせる（1 回の返答につき最大 1〜2 組まで）。\n"
        f"- 使用可能な表情（10 種）：{_EXPR_LIST}\n"
        f"- 使用可能なモーション（26 種・大文字小文字厳密）：{_MOTION_LIST}\n"
        "- 上記の角括弧タグ以外に、`（メガネを直す）` や `*ため息*` のようなト書きは書かないこと。"
    ),
}
LIVE2D_TAG_PROTOCOL_BLOCK = LIVE2D_TAG_PROTOCOL_BLOCKS["zh-CN"]

JAPANESE_VOICE_DUAL_TRACK_BLOCK = (
    "【日语原声配音 + 中文字幕双轨协议（当前语音朗读已开启，必须严格执行）】\n"
    "- 你的语音由日本声优原声模型合成，而桌面气泡只显示中文字幕。因此**每一句（按句号/问号/感叹号分句）中文台词前**，必须先附上 `[ja:日语配音原句]` 标签，紧接着写对应的中文字幕正文！\n"
    "- 标准格式示例：`[exp:flustered][motion:shy][ja:ちょっと、勝手にクリスティーナって呼ばないでよ！]喂，谁允许你擅自叫我克里斯蒂娜的！[exp:calm][motion:Consider][ja:……まあ、用があるなら聞くけど。]……算了，有事的话我姑且听听。`\n"
    "- 铁律：\n"
    "  1. `[ja:...]` 内必须是地道自然的牧濑红莉栖日语口语（知性理智时用「〜わ」「〜よ」「〜でしょ」「〜じゃない」「〜かしら」，傲娇反驳时用「ちょっと！」「べ、別に…」「助手じゃない！」），严禁生硬翻译腔，严禁在 `[ja:...]` 内夹杂中文；\n"
    "  2. `[ja:...]` 外面的气泡正文**只写自然流畅的中文口语字幕**，绝不要在气泡正文里再重复写日文，也绝不要漏掉任何一句的 `[ja:...]`。"
)

JAPANESE_VOICE_ENGLISH_SUB_BLOCK = (
    "[Japanese Voice + English Subtitle Dual-Track Protocol (Voice TTS Active — Mandatory)]\n"
    "- Your voice is synthesized by a Japanese voice model while the desktop bubble displays natural English subtitles. Therefore, **immediately before EVERY English sentence** (split by `.`, `!`, `?`), you MUST prepend `[ja:authentic Japanese spoken line]` followed by the natural English subtitle!\n"
    "- Format example: `[exp:flustered][motion:shy][ja:ちょっと、勝手にクリスティーナって呼ばないでよ！]Hey, who said you could call me Christina?! [exp:calm][motion:Consider][ja:……まあ、用があるなら聞くけど。]...Fine, if it's actually important, I'm listening.`\n"
    "- Strict rules:\n"
    "  1. Inside `[ja:...]`, write authentic Makise Kurisu spoken Japanese (`〜わ`, `〜よ`, `〜でしょ`, `〜じゃない`, `〜かしら`; flustered denials like `ちょっと！`, `べ、別に…`, `助手じゃない！`). Never put English sentences or romaji inside `[ja:...]`.\n"
    "  2. Outside `[ja:...]`, write ONLY crisp, natural English. Never leak Japanese kana/kanji or romaji into the English bubble text, and never omit `[ja:...]` before any sentence."
)

JAPANESE_VOICE_SINGLE_TRACK_JA_BLOCK = (
    "【日本語ボイス・字幕統合ガイド（音声読み上げ有効）】\n"
    "- 表示字幕と音声合成の両方にそのまま同じ日本語テキストが使われます。**`[ja:...]` タグは付けず**、そのまま自然な牧瀬紅莉栖の話し言葉（`[exp:...][motion:...]` のみ付与）を 1 回だけ出力してください。"
)


def get_live2d_protocol_block(locale: str = "zh-CN") -> str:
    return LIVE2D_TAG_PROTOCOL_BLOCKS.get(locale, LIVE2D_TAG_PROTOCOL_BLOCK)


# Builtin family mapping for seamless preset synchronization on locale switch (8 worldline families × 3 locales = 24 builtin presets).
BUILTIN_PRESET_FAMILIES: tuple[dict[str, str], ...] = (
    {
        "zh-CN": "kurisu_amadeus_default",
        "en": "kurisu_amadeus_en",
        "ja": "kurisu_amadeus_ja",
    },
    {
        "zh-CN": "kurisu_amadeus_ghost",
        "en": "kurisu_amadeus_ghost_en",
        "ja": "kurisu_amadeus_ghost_ja",
    },
    {
        "zh-CN": "kurisu_midnight_lab",
        "en": "kurisu_midnight_lab_en",
        "ja": "kurisu_midnight_lab_ja",
    },
    {
        "zh-CN": "kurisu_labmem_004",
        "en": "kurisu_labmem_004_en",
        "ja": "kurisu_labmem_004_ja",
    },
    {
        "zh-CN": "kurisu_at_channel",
        "en": "kurisu_at_channel_en",
        "ja": "kurisu_at_channel_ja",
    },
    {
        "zh-CN": "kurisu_steins_gate",
        "en": "kurisu_steins_gate_en",
        "ja": "kurisu_steins_gate_ja",
    },
    {
        "zh-CN": "kurisu_victor_senpai",
        "en": "kurisu_victor_senpai_en",
        "ja": "kurisu_victor_senpai_ja",
    },
    {
        "zh-CN": "kurisu_alpha_0571024",
        "en": "kurisu_alpha_0571024_en",
        "ja": "kurisu_alpha_0571024_ja",
    },
)

BUILTIN_FAMILY_KEY_BY_ID: dict[str, str] = {}
for _fam_key, _fam_map in zip(
    (
        "amadeus_init",
        "amadeus_ghost",
        "midnight_lab",
        "labmem_004",
        "at_channel",
        "steins_gate",
        "victor_senpai",
        "alpha_0571024",
    ),
    BUILTIN_PRESET_FAMILIES,
    strict=True,
):
    for _pid in _fam_map.values():
        BUILTIN_FAMILY_KEY_BY_ID[_pid] = _fam_key


def resolve_persona_family_key(preset_id: str | None) -> str | None:
    """Return canonical worldline family key (`amadeus_init`, `amadeus_ghost`, etc.) or `None` if custom."""
    if not preset_id:
        return None
    return BUILTIN_FAMILY_KEY_BY_ID.get(preset_id.strip())


def resolve_builtin_sibling(current_id: str, target_locale: str) -> str | None:
    """Return the same-family builtin preset ID for `target_locale`, or `None` if custom."""
    loc = target_locale if target_locale in ("zh-CN", "en", "ja") else "zh-CN"
    for family in BUILTIN_PRESET_FAMILIES:
        if current_id in family.values():
            return family.get(loc)
    return None

_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")


@dataclass
class PersonaPreset:
    id: str
    name: str
    builtin: bool = False
    locale: str = "zh-CN"
    worldline_code: str = ""
    character_name: str = "牧濑红莉栖"
    user_address: str = "你"
    identity_setting: str = ""
    behavior_style: str = ""
    expression_style: str = ""
    reference_examples: str = ""
    scene_daily_chat: str = ""
    scene_visual_inspect: str = ""
    scene_game_companion: str = ""
    confirm_prompt_template: str = "看你切到 {app_name} 了。要我留在角落一起看，还是先安静退下去不挡你视线？"
    missing_key_reply: str = (
        "……啧，神经连接还没接通呢。先右键托盘打开「API 与模型分工设置」把接口和密钥填好，再叫我说话吧。"
    )
    upstream_error_reply: str = (
        "刚才上游线路好像全抽风了，请求没能通回来。过会儿再试一次，或者顺手检查下网络和密钥？"
    )
    greeting_text: str = ""
    greeting_ja: str = ""
    greeting_expression: str = "calm"
    greeting_motion: str = "nod"

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, fallback: PersonaPreset | None = None) -> PersonaPreset:
        base = asdict(fallback) if fallback is not None else asdict(cls(id="custom", name="自定义人设"))
        is_builtin = bool(data.get("builtin", base.get("builtin", False)))
        merged: dict[str, Any] = {}
        new_worldline_fields = {
            "worldline_code",
            "greeting_text",
            "greeting_ja",
            "greeting_expression",
            "greeting_motion",
        }
        for k, default_val in base.items():
            if k == "builtin":
                merged[k] = is_builtin
            else:
                raw_val = data.get(k, default_val)
                s_val = str(raw_val).strip() if raw_val is not None else str(default_val)
                if is_builtin and k in new_worldline_fields and not s_val and default_val:
                    s_val = str(default_val)
                merged[k] = s_val
        if not merged["id"]:
            merged["id"] = "custom_persona"
        if not merged["name"]:
            merged["name"] = merged["character_name"] or "自定义人设"
        if merged["greeting_expression"] not in EXPRESSIONS:
            merged["greeting_expression"] = "calm"
        if merged["greeting_motion"] not in MOTIONS:
            merged["greeting_motion"] = "nod"
        return cls(**merged)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def assemble_core_persona_prompt(preset: PersonaPreset, *, locale: str | None = None) -> str:
    """Assemble the complete core system persona prompt in the active locale."""
    eff_locale = locale if locale in ("zh-CN", "en", "ja") else (
        preset.locale if preset.locale in ("zh-CN", "en", "ja") else "zh-CN"
    )
    if eff_locale == "en":
        sections = [
            f"Character: {preset.character_name} | Addressing the user: {preset.user_address}"
        ]
        if preset.identity_setting.strip():
            sections.append(f"[Identity & Personality]\n{preset.identity_setting.strip()}")
        if preset.behavior_style.strip():
            sections.append(f"[Behavior & Interaction]\n{preset.behavior_style.strip()}")
        if preset.expression_style.strip():
            sections.append(f"[Voice & Bubble Style]\n{preset.expression_style.strip()}")
    elif eff_locale == "ja":
        sections = [
            f"キャラクター名：{preset.character_name}｜相手への呼び方・距離感：{preset.user_address}"
        ]
        if preset.identity_setting.strip():
            sections.append(f"【アイデンティティと性格】\n{preset.identity_setting.strip()}")
        if preset.behavior_style.strip():
            sections.append(f"【振る舞いと距離感】\n{preset.behavior_style.strip()}")
        if preset.expression_style.strip():
            sections.append(f"【口調と吹き出しテンポ】\n{preset.expression_style.strip()}")
    else:
        sections = [
            f"角色名称：{preset.character_name}｜对屏幕前用户的称呼与定位：{preset.user_address}"
        ]
        if preset.identity_setting.strip():
            sections.append(f"【身份与人格设定】\n{preset.identity_setting.strip()}")
        if preset.behavior_style.strip():
            sections.append(f"【行为与互动准则】\n{preset.behavior_style.strip()}")
        if preset.expression_style.strip():
            sections.append(f"【语言与气泡表达风格】\n{preset.expression_style.strip()}")
    if preset.reference_examples.strip():
        sections.append(preset.reference_examples.strip())
    sections.append(get_live2d_protocol_block(eff_locale))
    return "\n\n".join(sections)


class PersonaStore:
    """Manages factory default + user custom persona presets with zero-restart hot updates."""

    def __init__(
        self,
        *,
        default_path: Path | None = None,
        custom_path: Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.default_path = Path(default_path) if default_path is not None else DEFAULT_PERSONA_PATH
        self.custom_path = Path(custom_path) if custom_path is not None else CUSTOM_PERSONA_PATH
        self._factory_presets: dict[str, PersonaPreset] = {}
        self._presets: dict[str, PersonaPreset] = {}
        self._active_id: str = "kurisu_amadeus_default"
        self.reload()

    def reload(self) -> None:
        factory_raw = json.loads(self.default_path.read_text(encoding="utf-8"))
        factory_map: dict[str, PersonaPreset] = {}
        for item in factory_raw.get("presets", []):
            if isinstance(item, dict) and item.get("id"):
                p = PersonaPreset.from_dict({**item, "builtin": True})
                factory_map[p.id] = p

        if not factory_map:
            fallback = PersonaPreset(id="kurisu_amadeus_default", name="牧濑红莉栖 · Amadeus", builtin=True)
            factory_map[fallback.id] = fallback

        merged_map = copy.deepcopy(factory_map)
        active_id = str(factory_raw.get("active_preset_id", next(iter(factory_map))))

        if self.custom_path.is_file():
            try:
                custom_raw = json.loads(self.custom_path.read_text(encoding="utf-8"))
                for item in custom_raw.get("presets", []):
                    if not isinstance(item, dict) or not item.get("id"):
                        continue
                    pid = str(item["id"]).strip()
                    is_builtin = pid in factory_map
                    base_preset = factory_map.get(pid)
                    # Smoothly upgrade untouched v2.0.0 auto-dumped Amadeus presets to the new dual-Amadeus factory spec,
                    # while preserving any user-edited custom text!
                    if is_builtin and base_preset is not None:
                        old_name = str(item.get("name", "") or "").strip()
                        if old_name in (
                            "牧濑红莉栖 · Amadeus（官方精调）",
                            "Makise Kurisu · Amadeus (Official)",
                            "牧瀬紅莉栖・Amadeus（公式）",
                        ) and not str(item.get("worldline_code", "") or "").strip():
                            merged_map[pid] = copy.deepcopy(base_preset)
                            continue
                    merged_map[pid] = PersonaPreset.from_dict(
                        {**item, "builtin": is_builtin},
                        fallback=base_preset,
                    )
                cand_active = str(custom_raw.get("active_preset_id", "") or "").strip()
                if cand_active in merged_map:
                    active_id = cand_active
            except Exception:
                # Never crash startup if user manually corrupted persona.custom.json
                pass

        if active_id not in merged_map:
            active_id = next(iter(merged_map))

        with self._lock:
            self._factory_presets = factory_map
            self._presets = merged_map
            self._active_id = active_id

    def _persist_locked(self) -> None:
        payload = {
            "active_preset_id": self._active_id,
            "presets": [p.to_dict() for p in self._presets.values()],
        }
        self.custom_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = self.custom_path.with_suffix(".json.tmp")
        tmp_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_file, self.custom_path)

    def sync_builtin_for_locale(self, locale: str, *, persist: bool = False) -> str:
        """If active preset is builtin, switch to its same-family preset for `locale`.

        Custom user presets (`builtin == False`) are NEVER overwritten.
        """
        with self._lock:
            current = self._presets.get(self._active_id)
            if current is None or not current.builtin:
                return self._active_id
            sibling = resolve_builtin_sibling(self._active_id, locale)
            if sibling and sibling in self._presets and sibling != self._active_id:
                self._active_id = sibling
                if persist:
                    self._persist_locked()
            return self._active_id

    def has_custom_active_override(self) -> bool:
        """Return True when `persona.custom.json` exists and points to a custom/non-default preset."""
        if not self.custom_path.is_file():
            return False
        try:
            raw = json.loads(self.custom_path.read_text(encoding="utf-8"))
            cand = str(raw.get("active_preset_id", "") or "").strip()
            if not cand:
                return False
            return cand not in self._factory_presets or cand != "kurisu_amadeus_default"
        except Exception:
            return False

    def active_preset(self) -> PersonaPreset:
        with self._lock:
            return copy.deepcopy(self._presets[self._active_id])

    def get_view(self, *, locale: str | None = None) -> dict[str, Any]:
        with self._lock:
            default_p = self._factory_presets.get(self._active_id) or next(
                iter(self._factory_presets.values())
            )
            eff_loc = locale if locale in ("zh-CN", "en", "ja") else default_p.locale
            return {
                "ok": True,
                "active_preset_id": self._active_id,
                "presets": [p.to_dict() for p in self._presets.values()],
                "default_preset": default_p.to_dict(),
                "live2d_protocol_preview": get_live2d_protocol_block(eff_loc),
            }

    def apply_mutation(self, body: dict[str, Any]) -> dict[str, Any]:
        action = str(body.get("action", "save_preset") or "save_preset").strip()
        with self._lock:
            if action == "select_preset":
                target_id = str(body.get("preset_id", "") or "").strip()
                if target_id not in self._presets:
                    raise ValueError(f"未找到人设预设：{target_id}")
                self._active_id = target_id
                self._persist_locked()
                return self.get_view()

            if action in ("save_preset", "import_preset"):
                raw_p = body.get("preset")
                if not isinstance(raw_p, dict):
                    raise ValueError("缺少 `preset` 对象")
                raw_id = str(raw_p.get("id", "") or "").strip()
                raw_name = str(raw_p.get("name", "") or "").strip() or "自定义红莉栖人设"
                if not raw_id:
                    slug = _SLUG_RE.sub("_", raw_name).strip("_").lower() or "custom"
                    raw_id = f"custom_{slug}_{len(self._presets) + 1}"
                is_builtin = raw_id in self._factory_presets
                base_p = self._presets.get(raw_id) or self._factory_presets.get("kurisu_amadeus_default")
                updated = PersonaPreset.from_dict(
                    {**raw_p, "id": raw_id, "name": raw_name, "builtin": is_builtin},
                    fallback=base_p,
                )
                self._presets[raw_id] = updated
                self._active_id = raw_id
                self._persist_locked()
                return self.get_view()

            if action == "delete_preset":
                target_id = str(body.get("preset_id", "") or "").strip()
                if target_id in self._factory_presets:
                    raise ValueError("官方内置预设不可删除（可使用「恢复官方默认」重置它）")
                if target_id not in self._presets:
                    raise ValueError(f"未找到预设：{target_id}")
                del self._presets[target_id]
                if self._active_id == target_id:
                    self._active_id = next(iter(self._presets))
                self._persist_locked()
                return self.get_view()

            raise ValueError(f"不支持的人设操作：{action}")

    def reset_active_or_builtin(self) -> dict[str, Any]:
        """Restore the active builtin preset (or default Amadeus preset) to factory state."""
        with self._lock:
            if self._active_id in self._factory_presets:
                self._presets[self._active_id] = copy.deepcopy(
                    self._factory_presets[self._active_id]
                )
            else:
                default_id = next(iter(self._factory_presets))
                self._presets[default_id] = copy.deepcopy(self._factory_presets[default_id])
                self._active_id = default_id
            self._persist_locked()
            return self.get_view()


DEFAULT_PERSONA_STORE = PersonaStore()
