"""storypipe "order text" [--projects DIR]

Each role can use a different model (a strong one for writing, a fast one for critique):

    STORYPIPE_URL=http://localhost:11434/v1 STORYPIPE_MODEL=qwen2.5:14b \
    STORYPIPE_CRITIC_MODEL=qwen2.5:7b  storypipe "A warm 2-minute cartoon about a goat who learns to swim"

Per-role overrides: STORYPIPE_{WRITER,CRITIC,DIRECTOR}_{URL,MODEL}. Re-running the same
order resumes the project where it stopped.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from .llm import OpenAICompatible
from .project import Project, Roles, slug


def _role(name: str) -> OpenAICompatible:
    env = os.environ
    url = env.get(f"STORYPIPE_{name}_URL", env.get("STORYPIPE_URL", "http://127.0.0.1:8000/v1"))
    model = env.get(f"STORYPIPE_{name}_MODEL", env.get("STORYPIPE_MODEL", "default"))
    return OpenAICompatible(url, model, env.get("STORYPIPE_API_KEY"), temperature=0.7 if name == "WRITER" else 0.2,
                            max_tokens=6000)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="storypipe")
    ap.add_argument("order")
    ap.add_argument("--projects", type=Path, default=Path("projects"))
    a = ap.parse_args(argv)
    proj = Project(a.projects / f"{date.today():%Y-%m-%d}-{slug(a.order)}")
    out = proj.run(a.order, Roles(_role("WRITER"), _role("CRITIC"), _role("DIRECTOR")))
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
