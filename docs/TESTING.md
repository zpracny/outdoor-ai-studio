# Tests

```
python tools/run_tests.py [-q] [--public] [--lang en|cs] [--json <file>] [-k <pattern>]
python -m unittest discover -s tests
```
`tools/run_tests.py` counts passed, failed, errors and skipped tests separately and prints the reason for every
skipped test. **A skipped test is not a passed test.** `--lang en|cs` runs the suite with the CLI messages in that
language (sets `OAS_LANG`); the suite must pass in both, because the tests check message ids and machine values,
not wording.

## Categories (`tests/_support.py`)

| Category | Meaning | Without the condition |
|---|---|---|
| **A** – self-contained | Python only; tests create their temporary data themselves | – |
| **B** – internal regression | need private data of the original development computer: reference projects (`projects_dir`), the owner's personal profile, a private remeasurement report | skipped `[B] …` with a reason |
| **C** – external tools | need real FFmpeg + ffprobe and a font (render, contact sheets, QA, installation into another folder) | skipped `[C] requires external tools – missing: …` |

`--public` (`OAS_TESTS_PUBLIC=1`) simulates a public copy: B tests are skipped even if private data exist.
Tests limited to Windows are skipped elsewhere.

## What the tests cover
- catalog, media kinds, input validation, configuration, doctor, installer and skill installation
  (including another folder, a Unicode path and a repeated installation);
- timeline validation, camera planning, temporal tracks, review findings, pacing, length estimate;
- render, QA, frame sheets and render identity on short synthetic media (category C);
- user profile, separation of personal and general knowledge, translation consistency, public-scope check;
- documentation: links, repository paths, documented CLI commands and flags (`tools/check_docs.py`);
- localization (`test_i18n`): catalog completeness and parameter parity, language selection and priority, invalid
  language, missing translation, Unicode parameters, help in both languages, and the same machine results (review
  verdicts, classification, pacing, render picture and sound) in English and Czech.

The tests check the behaviour of the toolkit. They do **not** prove that a film is good: that is what the field
tests ([FIELD_TEST.md](FIELD_TEST.md)) and the documented visual check are for.

## Checks outside the unit tests
```
python tools/check_docs.py            (public documentation: links, paths, CLI commands and flags)
python tools/check_translations.py    (English canonical files vs. Czech controlled translations)
python tools/check_i18n.py            (CLI message catalogs: same ids and parameters, no Czech text left in code)
python tools/check_public.py          (public scope: no private paths, e-mails, tokens, GPS, private terms)
```
Each exits with 0 when there are no findings.

## Testing on a copy of an existing project
Never test a change on a plain copy of a project: `project.json` stores an absolute `output_dir`, so a render of
the copy writes into the original project. Use the isolated copy instead:
```
python tools/project_sandbox.py copy <project> <empty workspace>
python tools/project_sandbox.py check <workspace>/<project name>
python tools/project_sandbox.py run <workspace>/<project name> -- render <workspace>/<project name> --profile preview
```
`copy` redirects every writable folder of `project.json` into the copy (source media stay where they are and are
only read). `check` resolves every path the tool can write (absolute and relative paths, symbolic links, Windows
junctions) and exits with 3 when one leads outside the workspace. `run` checks first, runs the command with the
temporary folder inside the workspace and exits with 4 when a protected folder changed during the run: the original
project and its original output folders, the source media, the tool folder and any `--protect` folder. For a copy
not made by `copy`, the workspace must be given with `--root`; it is never guessed.

Internal regression tools (regression matrix, baseline comparison, remeasurement of reference films) need private
reference projects and are not part of the public distribution.

## Results at the time of writing
Windows 11, Python 3.13, FFmpeg 9.1 (gyan.dev full build); development repository, release 0.4.0 (P6).

| Environment | Run | Passed | Failed / errors | Skipped |
|---|---|---|---|---|
| development repository with private reference data, `--lang en` | 394 | 393 | 0 | 1 [B] (private reference projects not configured) |
| same, `--lang cs` with `OAS_I18N_STRICT=1` (a missing translation is an error) | 394 | 393 | 0 | 1 [B] |
| same, `--public` (simulated public copy) | 394 | 387 | 0 | 7 [B] |
| exported public copy (`tools/export_public.py build`, isolated: no Git, no configuration, no private data), English and Czech | 394 | 386 | 0 | 8 (7 [B], 1 [A] Git-only check) |
| CI (GitHub Actions, `--public`): `windows-latest` × English / Czech | 394 | 387 | 0 | 7 [B] |
| CI (GitHub Actions, `--public`): `ubuntu-latest` × English / Czech (Ubuntu FFmpeg 8.0.1, DejaVu font) | 394 | 386 | 0 | 8 (7 [B], 1 [A] Windows-only check) |

These are internal results of the development repository, not results of independent users or other platforms.
