# Media egress: what the AI agent may send to its model provider

An AI agent that "looks" at your footage sends images to its model provider (Anthropic for Claude Code, OpenAI for
Codex). Outdoor AI Studio keeps that traffic small and explicit. The rendering itself never leaves your computer:
FFmpeg runs locally.

Instructions in a prompt are not enough to keep media private. During testing, an agent sent the audio track of a
finished film to its provider even though the task did not need it. The toolkit therefore enforces the policy
technically wherever the agent harness allows it.

## Default policy (public configuration)

| Medium | Default |
|---|---|
| Original videos (`.mp4`, `.insv`, `.mov`, …) | never sent |
| Audio files and the audio tracks of finished films | never sent; audio is judged by measurement only (loudness, levels) |
| Contact sheets, stills, frame sheets made by the toolkit | allowed only from the folders approved in `share_scope.json` (by default `analysis/`, `qa/`, `compare/` and `fieldtest/` inside your projects) |
| Original photos and any other image | blocked unless you approve their folder or SHA-256 |
| PDFs and notebooks (can embed media) | blocked |
| MCP tools | blocked unless listed in `allowed_mcp` |

**Audit.** Every decision is written to `media_audit.jsonl` with these fields:
- provider and tool;
- media type, path, size and SHA-256;
- decision, reason and result (`pending`, `delivered`, `blocked`, `redacted`).

An image handover has two records:
- `pending`: the handover is authorised. The PreToolUse hook writes it before the tool may run.
- `delivered`: the image reached the model. The PostToolUse hook writes it after the tool ran.

**No record, no handover.**
- If the `pending` record cannot be written, the call is blocked. This covers an unavailable or read-only log and a
  missing audit folder; the folder is never re-created silently. No unaudited emergency mode exists.
- If the `delivered` record cannot be written, or the authorisation is missing or the image changed after it, the
  hook records a **security incident** with result `unconfirmed`. It also tries to replace the output by a note.
  Claude Code ignores that replacement for an image read by `Read` (verified with 2.1.358), so the image may
  already have reached the model. A delivered image cannot be recalled.
- An incident goes to the first writable place:
  1. the audit log;
  2. `media_incidents.jsonl` in the policy folder;
  3. `oas-media-guard-incidents.jsonl` in the temporary folder.

  It is also reported on the hook's error output.

**Errors.** An error of the policy itself blocks the call (fail closed).

## Claude Code: enforced by hooks (installed by default)

`python tools/install.py` installs the policy into the agent workspace. It writes two files:
- `<workspace>/.claude/oas-media-policy/share_scope.json` holds the share scope. Edit it to approve more folders,
  or list SHA-256 values in `approved_sha256` to allow only specific frames.
- `<workspace>/.claude/settings.json` gets the hooks, merged in:
  - a PreToolUse hook (`tools/media_guard/guard.py`);
  - a PostToolUse hook (`tools/media_guard/redact.py`).

  Other settings and hooks are kept, and the previous file is backed up.

**What the hooks enforce:**
- **Reads.** `Read` of audio and video is blocked. Images are allowed only inside the share scope. Originals listed
  in `studio_config.json → sources_dirs` are blocked.
- **Shell commands.** Commands that encode files into text (base64, hex) or print media files are blocked.
- **Command output.** Long base64 / hex blobs and `data:` URLs of media are removed before the agent sees the
  output. An image produced by a shell command is replaced by a note.
- **Self-protection.** The policy folder and `.claude/settings*.json` cannot be read or changed by the agent. A
  shell command that mentions them in any spelling (relative path, quotes, other slashes) is blocked.
- **Second names of folders.** Paths are compared after resolving Windows 8.3 short names, symlinks and junctions,
  so another name of a protected or approved folder is treated like the folder itself.

**Commands:**
- Status: `python tools/media_guard/install_guard.py --workspace DIR --status`
- After a session, list what really reached the model:
  `python tools/media_guard/audit.py <session transcript .jsonl> --scope <share_scope.json>`
  - The result is OK or VIOLATION. A violation is a security incident, and the film must not be called READY.
  - Every image in the session is matched with its `pending` and `delivered` records by tool call ID. An image
    without both is reported as unaudited: a violation, never counted as audited.
  - Security incidents recorded after a call are violations too.
  - Authorisations without a delivery (the call did not finish) are listed as `pending`.
  - Calls blocked because the audit could not be written are listed, but they are not violations: nothing was
    handed over.
- Remove: `python tools/uninstall.py --workspace DIR`. The audit log is kept.

**Tested:**
- automated tests `tests/test_media_guard.py` with synthetic media, on Windows and Linux in CI, including audit
  failures: an unavailable or read-only audit log, a missing audit folder, a failed delivery record and repeated hook
  calls after a failure;
- a headless Claude Code run against synthetic files, in which every block and redaction above worked;
- headless Claude Code runs (2.1.358) against a synthetic image:
  - an audited handover gives audit OK;
  - an unwritable audit log blocks the `Read`;
  - a missing authorisation is reported as unaudited (the image did reach the model).
- a real 3-minute film made under the policy. The audit was clean: 176 contact-sheet images, all in scope, no audio.

**Known gaps (Claude Code):**
- Native Windows has no OS sandbox for shell commands; Claude Code offers one only on macOS, Linux and WSL2. A
  determined agent could encode data in a form the filters do not recognise, or build a path from shell variables
  that the command check does not see. The audio itself cannot reach the
  model as audio: the `Read` tool refuses binary audio files.
- Project settings can be overridden by a user who starts Claude Code with other settings. For a machine you
  administer, Claude Code's managed settings can enforce the hooks.
- If a hook cannot run at all (e.g. the Python interpreter was removed), Claude Code continues without it. The
  installer writes the absolute interpreter path to reduce that risk.
- The PostToolUse hook cannot take back an image that `Read` already delivered (see Audit above). The binding barrier
  is the authorisation record of the PreToolUse hook; a later audit failure is detected and reported, not prevented.

## Codex: not recommended for real media

The same protection cannot be built for Codex CLI (checked with 0.179.0 in a fully simulated setup: a local fake
provider, no account, no network access to OpenAI).

| Check | Result |
|---|---|
| Model whose catalog entry has no audio input | audio items are removed before the request is sent (verified) |
| Model with audio input | audio produced in code mode is sent (verified against the fake provider) |
| PreToolUse hook on nested shell commands | blocks them (verified) |
| PostToolUse hook on output containing `data:audio` | hides it from the model, but the command still ran (verified) |
| Code-mode helpers `audio()` and `image()` | **not covered by any hook** (verified): any image or audio passed to them is sent if the model accepts it |

Codex has no concept of an approved image, so contact sheets cannot be limited to a share scope.

**Recommendation:** do not use Codex on footage you do not want to share, until its harness offers an enforceable
control. If you use it anyway:
- choose a model without audio input;
- start it without your personal configuration (`codex exec --ignore-user-config`);
- check the session rollout file afterwards for `input_audio` / `input_image` items.

## Provider data policies

What a provider does with received data (retention, training) is governed by your account settings and the
provider's terms, not by this toolkit. Data already sent cannot be recalled by the toolkit. Check your data
controls with Anthropic or OpenAI before working with private footage.
