# Prompt for a field test (copy it into a NEW Claude Code session in a working folder with the skills installed)

Use Outdoor AI Studio (skill outdoor-video-director) as a field test according to docs/FIELD_TEST.md.
Source: <PATH>
Length: <SECONDS> s | decide on your own (0.3.3: `--duration auto`, justify a change with `pacing --save --reason`)
Aspect ratio: <16:9 | 9:16 | 1:1>
[optional] Music: <path or "no music"> · Activity: <…> · Wish: <…>

Proceed on your own (visual analysis, annotations, selection, camera, dramaturgy, editing, check). Do not ask about anything
that can be inferred; write down your assumptions. Record every situation that the skills do not cover with `fieldtest gap`.
Before handing over, document the visual check of the final (`frames`, dense frames from the review list, `visual-check` –
docs/QA.md); deliberately accept the findings you keep (`accepted`), do not tweak shot durations to fit limits.
At the end: preview + report `fieldtest/report.md`. Do not overwrite the originals or finished outputs.
