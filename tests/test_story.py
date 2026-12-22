import json

import pytest

from storypipe.brief import make_brief
from storypipe.llm import Scripted
from storypipe.project import Project, Roles, slug, with_style
from storypipe.stages import direct, narration_words, validate_storyboard, write_script


def screenplay(words: int) -> str:
    per = max(1, words // 3)
    return "\n".join(f"SCENE {i}: barn at dawn\nNARRATION: " + " ".join(["word"] * per) for i in (1, 2, 3))


def review(score: int, notes=()) -> str:
    return json.dumps({"meaning": score, "language": score, "rhythm": score, "brief_fit": score, "notes": list(notes)})


def shot(i: int, **over) -> dict:
    s = {"scene": 1, "shot": "wide", "camera": "slow push-in", "light": "golden hour", "duration_s": 6,
         "image_prompt": f"barn {i}", "motion_prompt": "mist drifts", "narration": "word word",
         "transition": "dissolve"}
    return s | over


# ------------------------------------------------------------------ producer
@pytest.mark.parametrize("order,duration,style,tone", [
    ("Тёплый мультфильм на 5 минут про семейную ферму", 300, "cartoon", "тёпл"),
    ("A 90 second documentary about harvest, calm", 90, "documentary", "calm"),
    ("a funny film about a goat", 60, "cinematic", "funny"),
    ("2.5 min inspiring cinematic piece", 150, "cinematic", "inspiring"),
])
def test_brief(order, duration, style, tone):
    b = make_brief(order)
    assert (b.duration_s, b.style, b.tone) == (duration, style, tone)
    assert b.shots * b.shot_s == pytest.approx(duration, abs=0.1)
    assert b.narration_words == round(duration * 2.3 * 0.75)


# ------------------------------------------------------------------ writer <-> critic
def test_revision_loop_passes_notes_back():
    brief = make_brief("a 60 second film")
    writer = Scripted([screenplay(brief.narration_words), screenplay(brief.narration_words)])
    critic = Scripted([review(6, ["the ending is abrupt"]), review(9)])
    res = write_script(brief, writer, critic)
    assert [d.score for d in res.drafts] == [6, 9] and res.final.round == 2
    assert "the ending is abrupt" in writer.calls[1][-1]["content"]


def test_word_budget_is_enforced_even_if_the_critic_is_happy():
    brief = make_brief("a 60 second film")
    writer = Scripted([screenplay(20), screenplay(brief.narration_words)])
    critic = Scripted([review(9), review(9)])
    res = write_script(brief, writer, critic)
    assert len(res.drafts) == 2
    assert any("narration is" in n for n in res.drafts[0].notes)
    assert narration_words(res.final.text) == pytest.approx(brief.narration_words, rel=0.2)


def test_best_draft_wins_after_max_rounds():
    brief = make_brief("a 60 second film")
    text = screenplay(brief.narration_words)
    res = write_script(brief, Scripted([text + "\n#1", text + "\n#2", text + "\n#3"]),
                       Scripted([review(5), review(7), "not json at all"]), max_rounds=3)
    assert res.final.round == 2 and res.final.score == 7


# ------------------------------------------------------------------ director
def test_storyboard_validation():
    brief = make_brief("a 30 second film")
    good = {"shots": [shot(i) for i in range(brief.shots)]}
    assert validate_storyboard(good, brief) == []
    bad = {"shots": [shot(0, transition="wipe"), shot(1, duration_s=25), {"scene": 1}]}
    errs = validate_storyboard(bad, brief)
    assert any("transition" in e for e in errs) and any("25s" in e for e in errs)
    assert any("'image_prompt' missing" in e for e in errs)


def test_director_repairs_invalid_json():
    brief = make_brief("a 30 second film")
    good = {"shots": [shot(i) for i in range(brief.shots)]}
    director = Scripted(["here you go: {broken", json.dumps({"shots": [shot(0, transition="wipe")]}),
                         json.dumps(good)])
    assert direct(brief, "SCENE 1", director) == good
    assert "transition must be one of" in director.calls[2][-1]["content"]


def test_director_gives_up_after_repairs():
    with pytest.raises(ValueError, match="still invalid"):
        direct(make_brief("a 30 second film"), "SCENE 1", Scripted(["nope", "nope", "nope"]))


# ------------------------------------------------------------------ project
def roles(brief, director_replies):
    good = {"shots": [shot(i, narration=f"part {i}") for i in range(brief.shots)]}
    return Roles(writer=Scripted([screenplay(brief.narration_words)]), critic=Scripted([review(9)]),
                 director=Scripted([json.dumps(good)] if director_replies == "good" else director_replies))


def test_project_produces_render_jobs(tmp_path):
    order = "Тёплый мультфильм на 30 секунд про козу"
    brief = make_brief(order)
    proj = Project(tmp_path / slug(order))
    out = proj.run(order, roles(brief, "good"))
    assert out["shots"] == brief.shots
    jobs = json.loads((proj.root / "render_jobs.json").read_text())
    assert jobs[0]["image_prompt"].startswith("2D hand-drawn cartoon")
    assert len({j["seed"] for j in jobs}) == len(jobs)
    assert (proj.root / "script" / "review-1.json").exists()
    assert proj.done() == ["brief.json", "screenplay.md", "storyboard.json", "render_jobs.json"]


def test_resume_after_director_failure_does_not_rerun_writer(tmp_path):
    order = "a 30 second documentary"
    brief = make_brief(order)
    proj = Project(tmp_path / "p")
    with pytest.raises(ValueError):
        proj.run(order, roles(brief, ["bad", "bad", "bad"]))
    assert proj.done() == ["brief.json", "screenplay.md"]
    second = roles(brief, "good")
    proj.run(order, second)
    assert second.writer.calls == [] and second.critic.calls == []     # nothing re-billed
    assert "storyboard.json" in proj.done()


def test_style_prefix_is_not_duplicated():
    style = "2D hand-drawn cartoon, clean outlines"
    assert with_style(style, "a goat by a stream") == f"{style}, a goat by a stream"
    assert with_style(style, f"{style}, a goat by a stream") == f"{style}, a goat by a stream"


def test_silent_shots_allowed_but_blank_prompts_are_not():
    brief = make_brief("a 30 second film")
    shots = [shot(i) for i in range(brief.shots)]
    shots[1]["narration"] = ""
    assert validate_storyboard({"shots": shots}, brief) == []
    shots[2]["image_prompt"] = "   "
    assert validate_storyboard({"shots": shots}, brief) == ["shot 3: 'image_prompt' missing or wrong type"]
