# TW-TASK-0044: TradeWave Explainer Video Library

- Status: in-progress
- Confidence: n/a (content work)
- Priority: P2 - helps new users understand what each part of TradeWave is good for; supports onboarding, Learn pages and the YouTube channel
- First observed / last updated: 2026-12-07 / 2026-12-11 UTC
- Executor/session/claim time: Claude Code (Opus 5.5), session 01Pi1koZVwM8wWoR4EHxgfzP, 2026-12-11
- Authorization: Afshin asked for 6 feature explainer videos before full QA (2026-12-11), then for a panel (Fable, Astra, Carbon) to plan every video that could help users beyond the 6. Uploading to YouTube is the owner's action; no upload is authorized for agents.

## Goal, Scope and Acceptance

1. Six short explainer videos (screen recording of the real app, the owner's cloned voice "afshin-pro", burned-in captions). Done, see below.
2. A full video library plan built from the viewer's question ("what is it good for?"), not feature tours. The old beta videos only described features as if people already knew their value; the owner wants that fixed.
3. A publishing plan for YouTube (existing TradeWave AI channel, playlist, per-video visibility) and in-app placement.

Rules every video follows: TradeWave has no method and gives no advice (history only, user creates the method); strategy content only labeled "an example strategy using TradeWave data"; count years, past tense, confident evidence; say "TradeWave two point oh" in voice scripts; no em dashes; no competitor names.

## Evidence and Investigation

Built videos (all under `/home/flask/tradewave-handoffs/video-explainers/`, owner flask):

| Video | File | Length |
|---|---|---|
| Explain This Pattern | `explain-this-pattern-pilot/explain-this-pattern-v5.mp4` | about 60 s |
| Seasonal Periods | `seasonal-periods/seasonal-periods-v4.mp4` | 75 s |
| Timing Check | `timing-check/timing-check-v1.mp4` | 69 s |
| Ask a Question | `ask-a-question/ask-a-question-v1.mp4` | 61 s |
| Tara | `tara/tara-v1.mp4` | 63 s |
| Phone | `phone/phone-v1.mp4` | 40 s |

Each folder holds the voice script, voice mp3, word timings and the record script. Shared tools: `twlib.py`, `common.py` (frame time stamp), `retime.py`, `build.py`, `grid.sh`.

Recipe gotchas: the Playwright screen recording drifts up to 10 s behind real time on heavy pages; every frame now carries a 16-bit time stamp and `retime.py` rebuilds the video from it. Ring boxes are clamped inside the screen (owner saw one cut off). Data shown is as of 2026-12-11.

Publishing advice so far (Carbon, 2026-12-11): existing channel; one public playlist "TradeWave 2.0: Historical Stock Seasonality Tools"; Seasonal Periods public (Santa Claus Rally search season, starts Dec 24); Ask a Question and Timing Check public with notifications off; the three UI tours unlisted; pad 1440x900 to 1920x1080; upload .srt caption files; mark the cloned voice as altered/synthetic content; embed each video in its feature dialog. Owner decision pending.

Panel library plan: done 2026-12-11, see `evidence/TW-TASK-0044/video-library-plan.md` (thread "Ask History First", about 28 videos, first 10 ordered). Owner pick pending.

## Acceptance and Regression Checks

Each video: frame grid checked at key voice times (ring on the named thing, captions match voice). Owner review pending for all 6.

## Implementation and Handoff

No application code. Next actions: (1) panel library plan and owner pick; (2) on "prep uploads": 1920x1080 versions, .srt files, titles, descriptions, chapters, pinned comments; (3) in-app embedding after QA.

## Environment Verification

Dev: videos recorded against dev (builds ac70f59b and 111a7bb4). Staging: not checked. Production: not checked.

## History

- 2026-12-07 Claude: Explain This Pattern pilot built (owner voice + Playwright fixture recording).
- 2026-12-11 Claude: v5 voice says "two point oh"; Seasonal Periods v1-v4; Timing Check, Ask a Question, Tara, Phone built; frame-stamp retiming added; Carbon publishing advice recorded. Panel (Fable, Astra, Carbon) asked for the full library plan.
- 2026-12-11 Claude: panel answers merged into evidence/TW-TASK-0044/video-library-plan.md. All three chose the same thread independently. Next: owner picks how many of the first 10 to build.
