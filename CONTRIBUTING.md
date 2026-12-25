# Contributing

Outdoor AI Studio is in a **public preview** stage and is licensed under the [Apache License 2.0](LICENSE). By
submitting a contribution you agree that it is licensed under the same licence (Apache License 2.0, section 5) and
that you have the right to submit it. Do not contribute media, films, music, maps or personal data.

## Principles
- **Originals are sacred.** No code may change, move or delete a source file. Outputs are never overwritten
  (`_v2`, `_v3`, …).
- **The agent decides what needs eyes; the toolkit measures.** Do not add aesthetic "AI" heuristics to the code
  that pretend to see. A new measurement must say what it measures and with what confidence.
- **Standard library only.** The toolkit uses the Python standard library and FFmpeg. A new dependency needs a
  strong reason and a discussion.
- **Honest results.** A skipped test is never reported as passed. A capability is described as verified only when
  it was used on real material.
- **One film is not a rule.** A lesson from one film goes into a case study; it becomes a general rule only after it
  is confirmed on another trip ([knowledge/README.md](knowledge/README.md)). Personal taste belongs in a user
  profile, never in the general rules.

## Changes of code
- Run `python tools/run_tests.py` before and after the change. Add a test for every behaviour change.
- A change of the render logic must raise `RENDER_VERSION` in `studio/common.py` (it invalidates cached segments)
  and add a test.
- Change JSON files only with a JSON library (never with text replacement).
- No paths of a particular computer in code (test `test_P7_no_drive_letter_literals`).
- Keep CLI error identifiers and exit codes stable (2 = input error).

## Changes of skills, director rules and documentation
- English files are canonical; Czech translations follow them in the same change
  ([docs/LANGUAGES.md](docs/LANGUAGES.md)).
- Run `python tools/check_translations.py`; have the meaning reviewed; stamp the translation.
- Director rules ([docs/EDITORIAL_RULES.md](docs/EDITORIAL_RULES.md)) and thresholds are changed only by a
  maintainer's decision, with the evidence from more than one film.

## Public scope and privacy
- Only files listed in `public/allowlist.txt` (minus `public/denylist.txt`) are intended for the public.
- `python tools/check_public.py` must report no findings: no personal paths, e-mail addresses, tokens, GPS
  coordinates, private terms or references to private files.
- Never commit media (`*.mp4`, `*.jpg` …), fonts, `studio_config.json`, personal profiles or reports.

## Reporting problems
Describe the environment (`python run_studio.py doctor --json`), the command, the full message and what you
expected. Do not attach private media or contact sheets of other people without their consent.
Security issues: see [SECURITY.md](SECURITY.md).
