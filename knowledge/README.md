# Outdoor AI Studio knowledge base

Separate layers (from the most general). This folder is **general and public**; personal taste and private cases do
not belong here.

| File | Content | Who may change it |
|---|---|---|
| `general_rules.md` | rules valid for any outdoor film | only after verification on ≥ 2 independent trips or with the user's explicit consent |
| `activities/*.md` | specifics of activities (bike, hiking, alpine hiking, family, city, nature) | as general_rules; mark unverified ones `UNVERIFIED` |
| `known_issues.md` | known limits of the tool and of the heuristics | continuously |
| `case_studies/*.md` | anonymized field tests T01–T06 (without dates, places, persons, routes and music) | on a new field test; NEVER transferred from here into the rules automatically |

Outside this folder (P3):

| Location | Content |
|---|---|
| user profile (`profiles/README.md`, `run_studio.py profile show`) | taste and communication language of a specific user – only on the basis of their explicit feedback |
| `profiles/personal/reference_cases/` (private version only) | private reference cases with numbers, times, files, places and quotes |

Machine-readable limits are in `studio/profiles/activities.json` and `aspects.json` (each entry has a `status`
`proposed`/`unverified` and a justification). A profile change = a new tool version + a regression test (`tests/`,
internal regression matrix of the maintainers).

## Rules for promoting a lesson
1. A lesson from one film is written into a private reference case with evidence (time, file, measurement, what the
   user said); its anonymized form may go into `case_studies/`. Personal taste belongs in the user profile.
2. It goes into `activities/` or `general_rules.md` once it is confirmed on another trip (another place, another
   camera mount) or the user explicitly generalizes it ("always do it this way").
3. Specific times, BPM, file names, place names do not belong in the general rules.
4. No automatic rule change based on a single film – the agent proposes the change in the report, the user decides.

## Field tests (2.1)
Lessons from new trips are written to `<project>/fieldtest/fieldtest.json` with a category
(skill_gap / implementation_bug / agent_decision / source_limitation / user_preference), a scope
(film / activity / general) and a key. `python run_studio.py fieldtest index` shows which keys repeat on
≥ 2 films – only those may be proposed for `general_rules.md` / `activities/` / profiles, and only after the user's
consent and with the internal regression gate showing no regression. Procedure: `docs/FIELD_TEST.md`.
