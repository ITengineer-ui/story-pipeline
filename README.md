[Русская версия](README.ru.md)

# story-pipeline — from a one-line order to render-ready shots

The pre-production half of an overnight "order → finished film" pipeline: a producer, a writer,
an editor and a director, each a separate role — three of them LLM calls, kept honest by code.
Feed it *"A warm 2-minute cartoon about a goat who learns to swim"*; get a project folder with a
brief, every script draft with its review, a validated storyboard and one render job per shot,
ready for image / image-to-video models (see the companion
[video-pipeline-kit](https://github.com/ITengineer-ui/video-pipeline-kit) for rendering QC and assembly).

![A live run: producer brief, three critic rounds, the chosen screenplay, the storyboard](docs/story-pipeline.png)

*A live run: producer brief, three critic rounds, the chosen screenplay, the storyboard.*

```
order ─▶ producer (code) ─▶ writer ⇄ critic (≤3 rounds) ─▶ director ─▶ schema check ⇄ repair ─▶ render jobs
          duration, style,     scores 1-10 + notes,            storyboard JSON     fields, transitions,
          shots, word budget   word budget enforced by code                       durations, shot count
```

## The roles

| Role | Engine | Guard rails |
|---|---|---|
| **Producer** | code | duration from the order ("5 минут", "90 seconds", "2.5 min"), style (cartoon / documentary / cinematic), tone, shot count, narration word budget (~2.3 words/s × 75 % narrated), GPU-minutes estimate with a re-render reserve — reproducible numbers that constrain everything after |
| **Writer** | LLM | scenes with `NARRATION:` lines; told never to invent names, numbers or places not in the order |
| **Critic** | LLM, separate prompt | scores meaning / language / rhythm / brief fit; below 8 → notes go back to the writer. **Code adds its own note** when the narration misses the word budget by >20 %, even if the critic is happy. After 3 rounds the best draft wins |
| **Director** | LLM | storyboard JSON: shot type, camera, light, duration, image prompt, motion prompt, narration, transition. Validated in code; errors are sent back for repair (twice), then the stage fails loudly |

**Cartoons are a style, not a separate pipeline**: the style preset is prefixed to every image
prompt (`2D hand-drawn cartoon, clean outlines, flat warm colours…`), so the same roles produce a
documentary or an animated short.

## Resumable projects

```
projects/2026-06-01-a-warm-2-minute-cartoon-about-a-goat/
  brief.json  script/draft-1.md  script/review-1.json  ...  screenplay.md
  storyboard.json  shots.json  render_jobs.json
```

Every stage writes its file atomically and is skipped if the file exists — a crash at the director
doesn't re-bill the writer, and re-running the same order continues where it stopped.

## Models

Any OpenAI-compatible endpoint; plain chat completions only (JSON is parsed from the reply,
tolerating code fences and `<think>` blocks), so changing models is configuration. Each role can
use its own model:

```bash
STORYPIPE_URL=http://localhost:11434/v1 STORYPIPE_MODEL=qwen2.5:14b STORYPIPE_CRITIC_MODEL=qwen2.5:7b \
  storypipe "Тёплый мультфильм на 2 минуты про козу, которая учится плавать"
```

## Tests

```bash
pip install -e ".[dev]" && pytest -q     # 14 tests with scripted models
```

Brief parsing in English and Russian; critic notes reach the writer; the word budget forces a
rewrite even when the critic says 9/10; the best draft wins after max rounds (including a critic
that returns garbage); storyboard validation; the director repairs broken JSON and gives up
cleanly; a full project run; resuming after a director failure without calling writer or critic again.

## Docker

Multi-arch images (amd64 + arm64) are built by GitHub Actions on every `v*` tag and published to GitHub Container Registry:

```bash
docker run --rm -v $PWD/projects:/app/projects -e STORYPIPE_URL=http://host.docker.internal:11434/v1 -e STORYPIPE_MODEL=qwen2.5:14b ghcr.io/itengineer-ui/story-pipeline "A 30 second cartoon about a goat"
```

Runs the `storypipe` CLI; projects are written to the mounted folder. The process runs as a non-root user.

## License

MIT
