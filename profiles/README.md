# User profiles

A user profile holds the **personal taste and the communication language of one user**. It is kept apart from
the general director rules (`docs/EDITORIAL_RULES.md`, `knowledge/`), the skills (`skills/`) and the machine
profiles of activities and formats (`studio/profiles/`). The tool works fully **without** any profile: then the
general rules and defaults apply and the agent answers in the language of the user's message.

| Folder | Content | Public |
|---|---|---|
| `profiles/example/` | template without any real data | yes |
| `profiles/personal/` | the owner's personal profile and private knowledge (preferences, private reference cases) | **never** (private repository only) |
| any folder outside the repository | your own profile (recommended for every other user) | – |

## Where the profile is read from
The first value that is set wins (the same order as every other setting, `docs/CONFIGURATION.md`):

1. parameter `--profile <folder | profile.json | none>` (`profile show`, `profile check`);
2. environment variable `OAS_PROFILE_DIR`;
3. `studio_config.json` → `"profile_dir"` (a relative path is relative to the configuration file);
4. automatically `<tool folder>/profiles/personal/`, only if it contains `profile.json`;
5. no profile.

The value `none` switches the profile off on purpose. A profile that is **set** (1–3) but does not exist stops
the command with a clear error; there is no silent fallback. An invalid profile stops with a list of all
problems. `doctor` shows which profile is used.

```
python run_studio.py profile init D:/my-profile        # new profile from the template (never overwrites)
set OAS_PROFILE_DIR=D:/my-profile
python run_studio.py profile check
python run_studio.py profile show                      # what the agent reads; --json for machines
```

## Priority
1. the user's explicit current request;
2. the user profile;
3. the general director recommendations (`docs/EDITORIAL_RULES.md`, skills, `knowledge/`, `studio/profiles/`);
4. defaults.

A profile **never** overrides the protected rules: protection of originals, no overwriting of outputs, safety
rules, music licences, technical requirements, technical QA and the visual check. A profile key that names such
an area (for example `overwrite_outputs`, `qa`, `thresholds`, `rules`) is rejected by the validator. No code of
the editing pipeline reads the profile: it cannot change thresholds, the renderer or the review. It guides the
agent's choices, like a brief from the user, and most preferences are notes, not hard limits.

## Format (`profile.json`, schema `outdoor-ai-studio/profile@1`)

```json
{
  "schema": "outdoor-ai-studio/profile@1",
  "name": "my profile",
  "language": "en",
  "preferences": {
    "pacing":           {"value": "calm | balanced | lively", "notes": ["…"]},
    "music":            {"prefer": ["…"], "avoid": ["…"], "notes": ["…"]},
    "composition":      {"prefer": ["…"], "avoid": ["…"], "notes": ["…"]},
    "people_landscape": {"value": "more_people | balanced | more_landscape", "notes": ["…"]},
    "photos":           {"value": "few | balanced | many", "notes": ["…"]},
    "maps":             {"value": "minimal | balanced | prominent", "notes": ["…"]},
    "camera":           {"notes": ["…"]},
    "output":           {"notes": ["…"]},
    "other":            {"prefer": ["…"], "avoid": ["…"], "notes": ["…"]}
  }
}
```

- Only `schema` is required. Every category and every key in it is optional.
- `language`: the language the agent communicates in (`cs`, `en`, `de`, `pt-BR` …). It does not change any rule,
  skill or threshold; the skills are written in English regardless.
- `value`: a coarse scale where it makes sense; `prefer` / `avoid` / `notes`: free text, ideally the user's own
  words. Anything that fits no category goes to `other`.
- Unknown keys are errors (a typo must not be ignored silently). Keys starting with `_` are comments.

## What belongs where
| Knowledge | Place |
|---|---|
| taste of one user (music, pace, photos, maps, people vs landscape) | user profile |
| a lesson from one film (times, files, numbers) | private reference case (owner: `profiles/personal/reference_cases/`) |
| an anonymized lesson useful to everyone | `knowledge/case_studies/` |
| a rule confirmed on ≥ 2 independent trips or generalised by the user | `knowledge/general_rules.md`, `knowledge/activities/` |
| a machine limit (camera speed, shot lengths) | `studio/profiles/*.json` (new tool version + regression test) |
