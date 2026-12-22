"""Writer <-> critic loop, and the director's storyboard with schema validation.

Writer and critic are separate calls with separate instructions, so the critic
judges the text cold. A draft goes back for revision when any score is below
the bar **or** when code finds a problem the critic may have missed (narration
far from the word budget). After ``max_rounds`` the best-scoring draft wins.

The director must return a storyboard JSON. It is validated in code (fields,
types, transitions, durations within what the video model can render, shot
count close to the brief) and errors are sent back for repair - models get the
shape right most of the time, the pipeline must handle the rest.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .brief import STYLE_PROMPTS, Brief
from .llm import LLM, parse_json

WRITER = """You write narration-driven short films. Write in the same language as the order.
Output a screenplay as scenes:
SCENE <n>: <setting>
NARRATION: <text spoken over the scene>
Plain, concrete language; no clichés; never invent facts (names, numbers, places) that are not in the order.
Target length of all NARRATION together: about {words} words. Tone: {tone}. Style: {style}."""

CRITIC = """You are a strict script editor. Score the screenplay 1-10 on: meaning, language, rhythm, brief_fit.
Reply JSON: {{"meaning": n, "language": n, "rhythm": n, "brief_fit": n, "notes": ["concrete fix", ...]}}
The order was: {order}"""

DIRECTOR = """You are the director. Turn the screenplay into a storyboard of about {shots} shots.
Reply JSON: {{"shots": [{{"scene": n, "shot": "wide|medium|close|detail", "camera": "...", "light": "...",
"duration_s": number, "image_prompt": "...", "motion_prompt": "...", "narration": "...",
"transition": "cut|dissolve|fadeblack"}}]}}
Each shot 2-{max_shot} seconds. Split narration across shots in order; every narration word must be used once.
Keep narration in the screenplay's language (an empty string for silent shots); write image and motion
prompts in English.
Visual style for every image_prompt: {style_prompt}."""

SCORES = ("meaning", "language", "rhythm", "brief_fit")
SHOT_FIELDS = {"scene": int, "shot": str, "camera": str, "light": str, "duration_s": (int, float),
               "image_prompt": str, "motion_prompt": str, "narration": str, "transition": str}
TRANSITIONS = {"cut", "dissolve", "fadeblack"}


def narration_words(screenplay: str) -> int:
    return sum(len(m.split()) for m in re.findall(r"NARRATION:\s*(.+)", screenplay))


@dataclass
class Draft:
    round: int
    text: str
    scores: dict
    notes: list[str]

    @property
    def score(self) -> int:
        return min(self.scores.get(k, 0) for k in SCORES)


@dataclass
class ScriptResult:
    final: Draft
    drafts: list[Draft] = field(default_factory=list)


def write_script(brief: Brief, writer: LLM, critic: LLM, bar: int = 8, max_rounds: int = 3,
                 tolerance: float = 0.2) -> ScriptResult:
    sys_w = WRITER.format(words=brief.narration_words, tone=brief.tone, style=brief.style)
    msgs = [{"role": "system", "content": sys_w}, {"role": "user", "content": f"Order: {brief.order}"}]
    drafts: list[Draft] = []
    for rnd in range(1, max_rounds + 1):
        text = writer.complete(msgs).strip()
        try:
            review = parse_json(critic.complete([
                {"role": "system", "content": CRITIC.format(order=brief.order)},
                {"role": "user", "content": text}], json_mode=True))
        except (ValueError, json.JSONDecodeError):
            review = {"notes": ["critic reply was not valid JSON"]}
        scores = {k: int(review.get(k, 0)) for k in SCORES}
        notes = [str(n) for n in review.get("notes", [])]
        words = narration_words(text)
        if abs(words - brief.narration_words) > tolerance * brief.narration_words:
            notes.append(f"narration is {words} words; it must be about {brief.narration_words}")
            scores["brief_fit"] = min(scores["brief_fit"], bar - 1)
        draft = Draft(rnd, text, scores, notes)
        drafts.append(draft)
        if draft.score >= bar:
            break
        msgs += [{"role": "assistant", "content": text},
                 {"role": "user", "content": "Revise the whole screenplay. Editor notes:\n- " + "\n- ".join(notes)}]
    return ScriptResult(max(drafts, key=lambda d: (d.score, d.round)), drafts)


def validate_storyboard(obj: dict, brief: Brief, max_shot: float = 10.0) -> list[str]:
    errors = []
    shots = obj.get("shots")
    if not isinstance(shots, list) or not shots:
        return ["'shots' must be a non-empty list"]
    for i, s in enumerate(shots, 1):
        for name, typ in SHOT_FIELDS.items():
            v = s.get(name)
            blank = isinstance(v, str) and not v.strip() and name != "narration"  # silent shots are fine
            if not isinstance(v, typ) or blank:
                errors.append(f"shot {i}: '{name}' missing or wrong type")
        if s.get("transition") not in TRANSITIONS:
            errors.append(f"shot {i}: transition must be one of {sorted(TRANSITIONS)}")
        d = s.get("duration_s")
        if isinstance(d, (int, float)) and not 2 <= d <= max_shot:
            errors.append(f"shot {i}: duration {d}s outside 2-{max_shot}s")
    if not 0.6 * brief.shots <= len(shots) <= 1.5 * brief.shots:
        errors.append(f"{len(shots)} shots, expected about {brief.shots}")
    return errors


def direct(brief: Brief, screenplay: str, director: LLM, max_repairs: int = 2, max_shot: float = 10.0) -> dict:
    msgs = [{"role": "system", "content": DIRECTOR.format(shots=brief.shots, max_shot=int(max_shot),
                                                          style_prompt=STYLE_PROMPTS[brief.style])},
            {"role": "user", "content": screenplay}]
    errors: list[str] = []
    for _ in range(max_repairs + 1):
        reply = director.complete(msgs, json_mode=True)
        try:
            obj = parse_json(reply)
            errors = validate_storyboard(obj, brief, max_shot)
        except (ValueError, json.JSONDecodeError) as e:
            obj, errors = None, [f"not valid JSON: {e}"]
        if not errors:
            return obj
        msgs += [{"role": "assistant", "content": reply},
                 {"role": "user", "content": "Fix these problems and return the full JSON:\n- " + "\n- ".join(errors)}]
    raise ValueError("storyboard still invalid after repairs: " + "; ".join(errors))
