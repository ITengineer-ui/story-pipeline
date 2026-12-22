"""Producer: turn a one-line order into a production brief - in code, not by a model.

"A 5-minute warm documentary about a family farm" -> duration, style, tone,
number of shots, narration word budget, GPU budget. These numbers drive and
constrain every later stage, and they must be reproducible, so no LLM here.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass

WORDS_PER_SECOND = 2.3          # calm narration, ~140 words per minute
NARRATED_SHARE = 0.75           # leave room for music and pauses
STYLES = {
    "cartoon": ("cartoon", "animated", "animation", "мульт", "анимац"),
    "documentary": ("documentary", "документ", "репортаж", "report"),
    "cinematic": ("cinematic", "film", "кино", "художествен"),
}
STYLE_PROMPTS = {
    "cartoon": "2D hand-drawn cartoon, clean outlines, flat warm colours, expressive characters",
    "documentary": "natural light documentary photography, handheld feel, realistic textures",
    "cinematic": "cinematic still, 35mm film look, shallow depth of field, motivated lighting",
}
TONES = ("warm", "funny", "serious", "inspiring", "calm", "тёпл", "смешн", "серьёзн", "вдохнов", "спокойн")


@dataclass
class Brief:
    order: str
    duration_s: int
    style: str
    tone: str
    shots: int
    shot_s: float
    narration_words: int
    gpu_minutes: int

    def as_dict(self) -> dict:
        return asdict(self)


def _duration(order: str) -> int:
    t = order.lower()
    if m := re.search(r"(\d+(?:[.,]\d+)?)\s*(?:min|minute|минут|мин)", t):
        return round(float(m.group(1).replace(",", ".")) * 60)
    if m := re.search(r"(\d+)\s*(?:s\b|sec|second|секунд|сек)", t):
        return int(m.group(1))
    return 60


def make_brief(order: str, shot_s: float = 6.0, render_min_per_shot: float = 4.0,
               min_s: int = 15, max_s: int = 1200) -> Brief:
    duration = max(min_s, min(max_s, _duration(order)))
    low = order.lower()
    style = next((s for s, keys in STYLES.items() if any(k in low for k in keys)), "cinematic")
    tone = next((k for k in TONES if k in low), "calm")
    shots = max(3, math.ceil(duration / shot_s))
    words = round(duration * WORDS_PER_SECOND * NARRATED_SHARE)
    return Brief(order.strip(), duration, style, tone, shots, round(duration / shots, 2), words,
                 math.ceil(shots * render_min_per_shot * 1.3))  # +30% for re-renders after QC
