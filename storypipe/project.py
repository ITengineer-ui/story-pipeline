"""A film project on disk, run stage by stage and resumable after any failure.

    projects/2026-06-01-farm-story/
      brief.json          producer
      script/draft-1.md   every writer round, with the critic's review next to it
      script/review-1.json
      screenplay.md       the chosen draft
      storyboard.json     director, validated
      shots.json          per-shot timing input for the video kit (narration measured later)
      render_jobs.json    one image + one motion job per shot, style prompt included, seeds fixed

A stage that has produced its file is never run again, so a crash at the
director doesn't re-bill the writer, and re-running is always safe.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

from .brief import STYLE_PROMPTS, Brief, make_brief
from .llm import LLM
from .stages import direct, write_script


def slug(text: str, n: int = 40) -> str:
    s = re.sub(r"[^\w]+", "-", text.lower(), flags=re.UNICODE).strip("-")
    return s[:n].rstrip("-") or "film"


def with_style(style: str, prompt: str) -> str:
    """Prefix the style preset once - the director is asked to include it and often does."""
    return prompt if style.lower() in prompt.lower() else f"{style}, {prompt}"


@dataclass
class Roles:
    writer: LLM
    critic: LLM
    director: LLM


class Project:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _write(self, rel: str, data) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(p)  # atomic: a half-written file never looks like a finished stage

    def _read(self, rel: str):
        p = self.root / rel
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" else p.read_text(encoding="utf-8")

    def done(self) -> list[str]:
        files = ("brief.json", "screenplay.md", "storyboard.json", "render_jobs.json")
        return [f for f in files if (self.root / f).exists()]

    def run(self, order: str, roles: Roles, seed: int = 1) -> dict:
        brief = self._read("brief.json")
        if brief is None:
            brief = make_brief(order).as_dict()
            self._write("brief.json", brief)
        b = Brief(**brief)

        screenplay = self._read("screenplay.md")
        if screenplay is None:
            result = write_script(b, roles.writer, roles.critic)
            for d in result.drafts:
                self._write(f"script/draft-{d.round}.md", d.text)
                self._write(f"script/review-{d.round}.json", {"scores": d.scores, "notes": d.notes})
            screenplay = result.final.text
            self._write("screenplay.md", screenplay)

        board = self._read("storyboard.json")
        if board is None:
            board = direct(b, screenplay, roles.director)
            self._write("storyboard.json", board)

        if self._read("render_jobs.json") is None:
            rnd = random.Random(seed)
            self._write("shots.json", [{"id": f"s{i:03d}", "voice_s": 0.0, "max_s": 10.0,
                                        "min_s": float(s["duration_s"])} for i, s in enumerate(board["shots"], 1)])
            self._write("render_jobs.json", [
                {"id": f"s{i:03d}", "seed": rnd.randint(0, 2**31 - 1),
                 "image_prompt": with_style(STYLE_PROMPTS[b.style], s["image_prompt"]),
                 "motion_prompt": s["motion_prompt"], "duration_s": s["duration_s"],
                 "narration": s["narration"], "transition": s["transition"]}
                for i, s in enumerate(board["shots"], 1)])
        return {"brief": brief, "shots": len(board["shots"]), "dir": str(self.root)}
