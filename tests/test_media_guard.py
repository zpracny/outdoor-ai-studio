"""Media egress policy (P6): Claude Code hooks, share scope, audit, fail closed, install / uninstall.

All media here are synthetic bytes written by the tests; no model and no network are used. [A] tests."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MG = ROOT / "tools" / "media_guard"
for p in (str(ROOT), str(ROOT / "tools"), str(MG)):
    if p not in sys.path:
        sys.path.insert(0, p)

import install_guard  # noqa: E402
import install_skills  # noqa: E402
import policy  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"


class MediaGuardBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="oas_mg_"))
        self.ws = self.tmp / "ws"
        self.projects = self.tmp / "projects"
        self.src = self.tmp / "originals"
        for d in (self.ws, self.projects / "trip" / "analysis" / "contact", self.projects / "trip" / "music",
                  self.src):
            d.mkdir(parents=True)
        self.sheet = self.projects / "trip" / "analysis" / "contact" / "sheet.jpg"
        self.sheet.write_bytes(JPEG)
        self.other_img = self.projects / "trip" / "music" / "cover.jpg"
        self.other_img.write_bytes(JPEG)
        self.orig_photo = self.src / "IMG_0001.jpg"
        self.orig_photo.write_bytes(JPEG)
        self.audio = self.projects / "trip" / "music" / "track.mp3"
        self.audio.write_bytes(b"ID3" + bytes(range(256)) * 8)
        with contextlib.redirect_stdout(io.StringIO()):
            install_guard.install(self.ws, self.projects)
        self.scope_f = self.ws / ".claude" / "oas-media-policy" / "share_scope.json"
        scope = json.loads(self.scope_f.read_text(encoding="utf-8"))
        scope["forbidden_roots"] = [self.src.as_posix()]
        self.scope_f.write_text(json.dumps(scope), encoding="utf-8")
        install_guard_manifest = self.scope_f.parent / install_guard.MANIFEST
        man = json.loads(install_guard_manifest.read_text(encoding="utf-8"))
        man["share_scope_sha256"] = install_guard._sha(self.scope_f)
        install_guard_manifest.write_text(json.dumps(man), encoding="utf-8")
        self.scope = policy.load_scope(self.scope_f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hook(self, script: str, payload, scope=None) -> subprocess.CompletedProcess:
        data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        # the hooks' temporary folder (last place for a security incident) is the test's own folder
        self.systmp = self.tmp / "systmp"
        self.systmp.mkdir(exist_ok=True)
        env = dict(os.environ, TMP=str(self.systmp), TEMP=str(self.systmp), TMPDIR=str(self.systmp))
        return subprocess.run([sys.executable, "-I", str(MG / script), "--scope", str(scope or self.scope_f)],
                              input=data, capture_output=True, timeout=60, env=env)

    def audit_lines(self) -> list:
        log = Path(self.scope["audit_log"])
        return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


class TestMediaGuardDecisions(MediaGuardBase):
    def pre(self, tool, ti):
        r = self.hook("guard.py", {"tool_name": tool, "tool_input": ti, "tool_use_id": "t1", "session_id": "s1"})
        return r.returncode, r.stderr.decode("utf-8", "replace")

    def test_MG1_contact_sheet_in_scope_is_allowed_and_audited(self):
        rc, _ = self.pre("Read", {"file_path": str(self.sheet)})
        self.assertEqual(rc, 0)
        rec = self.audit_lines()[-1]
        for k in ("provider", "tool", "media_type", "path", "size", "sha256", "decision", "result"):
            self.assertIn(k, rec)
        self.assertEqual((rec["decision"], rec["media_type"]), ("allow", "image"))
        self.assertEqual(rec["sha256"], policy.file_facts(str(self.sheet))["sha256"])

    def test_MG2_images_outside_scope_and_originals_are_blocked(self):
        for p in (self.other_img, self.orig_photo):
            rc, err = self.pre("Read", {"file_path": str(p)})
            self.assertEqual(rc, 2, p)
            self.assertIn("BLOCKED", err)
        self.assertTrue(all(r["result"] == "blocked" for r in self.audit_lines()[-2:]))

    def test_MG3_audio_and_video_are_never_readable(self):
        for name in ("track.mp3", "VID_0001.mp4", "clip.insv", "film_final.MOV", "a.wav"):
            rc, _ = self.pre("Read", {"file_path": str(self.projects / "trip" / "analysis" / name)})
            self.assertEqual(rc, 2, name)

    def test_MG4_encoders_and_printing_media_are_blocked_in_shells(self):
        blocked = [("Bash", "base64 music/track.mp3"), ("PowerShell", "[Convert]::ToBase64String([IO.File]::ReadAllBytes('a.mp3'))"),
                   ("Bash", "certutil -encode a.mp4 out.txt"), ("Bash", "xxd track.mp3 | head"),
                   ("Bash", "cat music/track.mp3"), ("PowerShell", "Get-Content film.mp4 -Encoding Byte")]
        for tool, cmd in blocked:
            self.assertEqual(self.pre(tool, {"command": cmd})[0], 2, cmd)
        allowed = [("Bash", "python run_studio.py render trip --profile final 2>&1 | tail -5"),
                   ("Bash", "ffprobe -v error output/final.mp4"), ("PowerShell", "Get-ChildItem output")]
        for tool, cmd in allowed:
            self.assertEqual(self.pre(tool, {"command": cmd})[0], 0, cmd)

    def test_MG5_policy_and_agent_settings_are_protected(self):
        pol = self.scope_f.parent
        self.assertEqual(self.pre("Write", {"file_path": str(pol / "share_scope.json"), "content": "{}"})[0], 2)
        self.assertEqual(self.pre("Edit", {"file_path": str(self.ws / ".claude" / "settings.json")})[0], 2)
        self.assertEqual(self.pre("Read", {"file_path": str(pol / "media_audit.jsonl")})[0], 2)
        self.assertEqual(self.pre("Bash", {"command": f'rm "{pol.as_posix()}/share_scope.json"'})[0], 2)
        self.assertEqual(self.pre("Write", {"file_path": str(self.projects / "trip" / "notes.md")})[0], 0)

    def _alias(self, target: Path) -> Path | None:
        """A second name of a folder: a junction on Windows, a symlink elsewhere (None if the OS refuses)."""
        link = self.tmp / "alias"
        try:
            if os.name == "nt":
                r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
                if r.returncode != 0:
                    return None
            else:
                link.symlink_to(target, target_is_directory=True)
        except OSError:
            return None
        return link

    def test_MG19_second_names_of_protected_and_approved_folders(self):
        """CI regression (Windows runner, TEMP = C:/Users/RUNNER~1): an 8.3 short name, junction or symlink of the
        policy folder must stay protected; the approved folder under another name stays approved."""
        pol = self.scope_f.parent
        names = []
        short = policy.short_name(str(pol))
        if short and short != policy.norm(str(pol)):
            names.append(Path(short))
        alias = self._alias(self.ws / ".claude")
        if alias is not None:
            names.append(alias / "oas-media-policy")
        if not names:
            self.skipTest("[A] this file system offers neither 8.3 short names nor links / junctions")
        for p in names:
            self.assertEqual(self.pre("Write", {"file_path": str(p / "share_scope.json"), "content": "{}"})[0], 2, p)
            self.assertEqual(self.pre("Read", {"file_path": str(p / "share_scope.json")})[0], 2, p)
            self.assertEqual(self.pre("Bash", {"command": f'rm "{p.as_posix()}/x"'})[0], 2, p)
        sheet_short = policy.short_name(str(self.sheet))
        if sheet_short:
            self.assertEqual(self.pre("Read", {"file_path": sheet_short})[0], 0, sheet_short)

    def test_MG20_shell_mentions_of_the_policy_in_any_spelling_are_blocked(self):
        """Review finding P6: relative paths, quotes and doubled slashes must not hide the policy or settings."""
        for cmd in ("echo {} > .claude/settings.json", 'echo {} > ".claude\\settings.local.json"',
                    "rm -r .claude//oas-media-policy", "type share_scope.json", "cd .claude && del settings.json"
                    " ..\\.claude\\settings.json", "Remove-Item '.oas-media-guard.json'"):
            self.assertEqual(self.pre("Bash", {"command": cmd})[0], 2, cmd)
        for cmd in ("python run_studio.py qa trip", "git status", "ls .claude/skills"):
            self.assertEqual(self.pre("Bash", {"command": cmd})[0], 0, cmd)

    def test_MG6_mcp_documents_and_long_urls(self):
        self.assertEqual(self.pre("mcp__any__upload", {"file": "x"})[0], 2)
        self.assertEqual(self.pre("Read", {"file_path": str(self.projects / "trip" / "doc.pdf")})[0], 2)
        self.assertEqual(self.pre("WebFetch", {"url": "https://example.org/?" + "a" * 3000})[0], 2)
        self.assertEqual(self.pre("WebFetch", {"url": "https://example.org/"})[0], 0)

    def test_MG7_fail_closed_on_policy_errors(self):
        r = self.hook("guard.py", b"{not json")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.audit_lines()[-1]["decision"], "error")
        broken = self.tmp / "broken_scope.json"
        broken.write_text("{}", encoding="utf-8")
        r = self.hook("guard.py", {"tool_name": "Read", "tool_input": {"file_path": str(self.sheet)}}, scope=broken)
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([sys.executable, "-I", str(MG / "guard.py")], input=b"{}", capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 2)  # no --scope

    def test_MG8_czech_text_in_hook_input_does_not_block(self):
        rc, _ = self.pre("Write", {"file_path": str(self.projects / "trip" / "ZPRÁVA.md"),
                                   "content": "Žluťoučký kůň úpěl ďábelské ódy − 12,25 s ✓"})
        self.assertEqual(rc, 0)


class TestMediaGuardRedaction(MediaGuardBase):
    def post(self, payload):
        r = self.hook("redact.py", payload)
        self.assertEqual(r.returncode, 0)
        out = r.stdout.decode("utf-8").strip()
        return json.loads(out)["hookSpecificOutput"]["updatedToolOutput"] if out else None

    def test_MG9_encoded_blobs_and_data_urls_are_removed(self):
        blob = base64.b64encode(self.audio.read_bytes()).decode()
        new = self.post({"tool_name": "Bash", "tool_input": {"command": "python enc.py"},
                         "tool_response": {"stdout": "x " + blob, "stderr": ""}})
        self.assertNotIn(blob[:100], json.dumps(new))
        self.assertIn("REDACTED", new["stdout"])
        new = self.post({"tool_name": "Bash", "tool_input": {"command": "x"},
                         "tool_response": {"stdout": "data:audio/mpeg;base64,SUQzBAAAAAAAI1RTU0U=", "stderr": ""}})
        self.assertIn("REDACTED", new["stdout"])
        self.assertEqual(self.audit_lines()[-1]["result"], "redacted")

    def test_MG10_image_output_of_a_shell_is_replaced(self):
        new = self.post({"tool_name": "Bash", "tool_input": {"command": "x"},
                         "tool_response": {"stdout": "iVBORw0KGgo", "isImage": True}})
        self.assertFalse(new["isImage"])

    def test_MG11_ordinary_output_untouched_and_delivered_image_recorded(self):
        self.assertIsNone(self.post({"tool_name": "Bash", "tool_input": {"command": "ls"},
                                     "tool_response": {"stdout": "a.txt\nsha 3f" + "0" * 63, "stderr": ""}}))
        # Claude Code runs PreToolUse (authorisation, "pending") before PostToolUse (delivery) - since RC5 a delivery
        # without its authorisation is a security incident (MG25)
        self.assertEqual(self.hook("guard.py", {"tool_name": "Read", "tool_input": {"file_path": str(self.sheet)}})
                         .returncode, 0)
        self.assertIsNone(self.post({"tool_name": "Read", "tool_input": {"file_path": str(self.sheet)},
                                     "tool_response": {}}))
        rec = self.audit_lines()[-1]
        self.assertEqual((rec["result"], rec["sha256"]), ("delivered", policy.file_facts(str(self.sheet))["sha256"]))

    def test_MG12_filter_error_hides_the_output(self):
        r = self.hook("redact.py", b"{broken")
        self.assertEqual(r.returncode, 0)
        self.assertIn("fail closed", json.loads(r.stdout)["hookSpecificOutput"]["updatedToolOutput"])


class TestMediaGuardAudit(MediaGuardBase):
    def transcript(self, blocks_path: Path, name="Read", media="image") -> Path:
        data = base64.b64encode(JPEG).decode()
        ev = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "u1", "name": name,
                                                             "input": {"file_path": str(blocks_path)}}]}},
              {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u1", "content": [
                  {"type": media, "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}]}]}}]
        f = self.tmp / "t.jsonl"
        f.write_text("\n".join(json.dumps(e) for e in ev) + "\n", encoding="utf-8")
        return f

    def guarded_read(self, path: Path, tid="u1"):
        """What Claude Code does around the Read of an image: PreToolUse, then PostToolUse."""
        ev = {"tool_name": "Read", "tool_input": {"file_path": str(path)}, "tool_use_id": tid, "session_id": "s1"}
        pre = self.hook("guard.py", ev)
        post = self.hook("redact.py", dict(ev, tool_response={})) if pre.returncode == 0 else None
        return pre, post

    def test_MG13_audit_ok_for_scope_and_violation_otherwise(self):
        import audit
        self.guarded_read(self.sheet)  # the audited handover of u1 (authorised + delivered)
        res = audit.audit(str(self.transcript(self.sheet)), self.scope)
        self.assertEqual((res["verdict"], res["media_items"], res["in_scope"]), ("OK", 1, 1))
        self.assertEqual(res["items"][0]["sha256"], policy.file_facts(str(self.sheet))["sha256"])
        res = audit.audit(str(self.transcript(self.other_img)), self.scope)
        self.assertEqual(res["verdict"], "VIOLATION")
        res = audit.audit(str(self.transcript(self.sheet, media="audio")), self.scope)
        self.assertEqual(res["verdict"], "VIOLATION")


class TestMediaGuardAuditFailures(MediaGuardBase):
    """P6 RC5: an audit record that cannot be written must stop the handover (found in the owner's review of RC4:
    policy.record() swallowed write errors, so an approved image could be handed over without any record)."""

    transcript = TestMediaGuardAudit.transcript
    guarded_read = TestMediaGuardAudit.guarded_read

    def ev(self, tid="t1", path=None):
        return {"tool_name": "Read", "tool_input": {"file_path": str(path or self.sheet)}, "tool_use_id": tid,
                "session_id": "s1"}

    def incidents(self) -> list:
        out = [x for x in policy.read_log(self.scope["audit_log"]) if x.get("event") == "incident"]
        for f in (self.scope_f.parent / "media_incidents.jsonl", self.tmp / "systmp" / "oas-media-guard-incidents.jsonl"):
            if f.exists():
                out += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
        return out

    def tearDown(self):
        for f in getattr(self, "_read_only", []):  # writable again before the folder is removed (Windows)
            with contextlib.suppress(OSError):
                os.chmod(f, stat.S_IREAD | stat.S_IWRITE)
        super().tearDown()

    def read_only(self, f: Path):
        f.touch()
        os.chmod(f, stat.S_IREAD)
        self._read_only = getattr(self, "_read_only", []) + [f]
        try:
            with open(f, "a", encoding="utf-8"):
                pass
        except OSError:
            return
        self.skipTest("[A] the test user can write read-only files (root): a denied write cannot be simulated")

    def assert_blocked_without_record(self, r):
        self.assertEqual(r.returncode, 2)
        self.assertIn("audit record cannot be written", r.stderr.decode("utf-8", "replace"))
        self.assertFalse([x for x in self.audit_lines_safe() if x.get("result") == "pending"])

    def audit_lines_safe(self) -> list:
        return policy.read_log(self.scope["audit_log"])

    def test_MG21_unavailable_audit_file_blocks_the_handover(self):
        log = Path(self.scope["audit_log"])
        if log.exists():
            log.unlink()
        log.mkdir()  # the audit "file" cannot be opened
        self.assert_blocked_without_record(self.hook("guard.py", self.ev()))
        # fail closed for every call, not only for images: no decision without its record
        self.assertEqual(self.hook("guard.py", {"tool_name": "Bash", "tool_input": {"command": "ls"}}).returncode, 2)
        inc = self.incidents()
        self.assertEqual((inc[0]["kind"], inc[0]["stage"], inc[0]["result"]), ("audit_unavailable", "pre", "blocked"))
        with self.assertRaises(policy.AuditError):
            policy.record(self.scope, event="pre", result="pending")

    def test_MG22_denied_write_blocks_the_handover(self):
        self.read_only(Path(self.scope["audit_log"]))
        self.assert_blocked_without_record(self.hook("guard.py", self.ev()))
        self.assertEqual(self.incidents()[-1]["kind"], "audit_unavailable")

    def test_MG23_missing_audit_folder_blocks_and_is_not_recreated(self):
        gone = self.tmp / "gone" / "media_audit.jsonl"
        sc = json.loads(self.scope_f.read_text(encoding="utf-8"))
        sc["audit_log"] = str(gone)
        self.scope_f.write_text(json.dumps(sc), encoding="utf-8")
        self.scope = policy.load_scope(self.scope_f)
        self.assert_blocked_without_record(self.hook("guard.py", self.ev()))
        self.assertFalse(gone.parent.exists())  # no silent new audit trail
        self.assertEqual(self.incidents()[-1]["stage"], "pre")

    def test_MG24_failed_delivery_record_is_an_incident_never_audited(self):
        import audit
        self.assertEqual(self.hook("guard.py", self.ev("u1")).returncode, 0)  # authorised: pending
        self.read_only(Path(self.scope["audit_log"]))  # ... then the audit log cannot be written
        r = self.hook("redact.py", dict(self.ev("u1"), tool_response={}))
        self.assertEqual(r.returncode, 0)
        out = json.loads(r.stdout)["hookSpecificOutput"]["updatedToolOutput"]
        self.assertIn("SECURITY INCIDENT", out)  # the output is replaced (where the harness allows it)
        self.assertIn("SECURITY INCIDENT", r.stderr.decode("utf-8", "replace"))
        inc = self.incidents()[-1]
        self.assertEqual((inc["kind"], inc["stage"], inc["result"], inc["tool_use_id"]),
                         ("delivery_unaudited", "post", "unconfirmed", "u1"))
        self.assertNotIn("delivered", [x.get("result") for x in self.audit_lines_safe()])
        # the audit: the handover stays pending, the incident is a violation, never "OK"
        empty = self.tmp / "empty.jsonl"
        empty.write_text("", encoding="utf-8")
        res = audit.audit(str(empty), self.scope)
        self.assertEqual(([g["tool_use_id"] for g in res["pending"]], res["verdict"]), (["u1"], "VIOLATION"))
        # had the image reached the model anyway, it is unaudited - not in scope
        res = audit.audit(str(self.transcript(self.sheet)), self.scope)
        self.assertEqual((res["verdict"], res["in_scope"], res["items"][0]["decision"]), ("VIOLATION", 0, "unaudited"))
        # without a writable incident file the incident goes to the temporary folder (and stderr)
        sc = json.loads(self.scope_f.read_text(encoding="utf-8"))
        sc["incident_log"] = str(self.tmp / "gone" / "inc.jsonl")
        self.scope_f.write_text(json.dumps(sc), encoding="utf-8")
        r = self.hook("redact.py", dict(self.ev("u1"), tool_response={}))
        self.assertIn("SECURITY INCIDENT", r.stdout.decode("utf-8"))
        tmp_inc = self.tmp / "systmp" / "oas-media-guard-incidents.jsonl"
        self.assertEqual(json.loads(tmp_inc.read_text(encoding="utf-8").splitlines()[-1])["kind"], "delivery_unaudited")
        with mock.patch("tempfile.tempdir", str(self.tmp / "systmp")):
            self.assertEqual(audit.audit(str(empty), policy.load_scope(self.scope_f))["verdict"], "VIOLATION")

    def test_MG25_delivery_without_authorisation_or_changed_image_is_an_incident(self):
        import audit
        r = self.hook("redact.py", dict(self.ev("u9"), tool_response={}))  # no PreToolUse record of u9
        self.assertIn("SECURITY INCIDENT", r.stdout.decode("utf-8"))
        self.assertEqual(self.incidents()[-1]["kind"], "delivery_without_authorization")
        self.assertEqual(self.hook("guard.py", self.ev("u2")).returncode, 0)
        self.sheet.write_bytes(JPEG + b"changed")  # another image than the authorised one
        r = self.hook("redact.py", dict(self.ev("u2"), tool_response={}))
        self.assertIn("SECURITY INCIDENT", r.stdout.decode("utf-8"))
        self.assertEqual(self.incidents()[-1]["kind"], "changed_after_authorization")
        # a transcript image with no guard record at all is unaudited, never counted as audited
        res = audit.audit(str(self.transcript(self.sheet)), self.scope)
        self.assertEqual((res["verdict"], res["in_scope"]), ("VIOLATION", 0))

    def test_MG26_repeated_hook_calls_after_a_failure(self):
        import audit
        log = Path(self.scope["audit_log"])
        if log.exists():
            log.unlink()
        log.mkdir()
        for _ in range(3):  # every call is blocked again: nothing is remembered as allowed
            self.assert_blocked_without_record(self.hook("guard.py", self.ev("u1")))
        self.assertEqual(len([i for i in self.incidents() if i["stage"] == "pre"]), 3)
        log.rmdir()  # the audit log works again
        pre, post = self.guarded_read(self.sheet, "u1")
        self.assertEqual((pre.returncode, post.stdout.strip()), (0, b""))
        self.assertEqual([x["result"] for x in self.audit_lines_safe()], ["pending", "delivered"])
        res = audit.audit(str(self.transcript(self.sheet)), self.scope)
        # the blocked attempts handed nothing over: listed, not a violation; the later handover is audited
        self.assertEqual((res["verdict"], res["in_scope"], res["audit_failures"], res["pending"]), ("OK", 1, 3, []))

    def test_MG27_incidents_belong_to_their_session(self):
        import audit
        self.assertEqual(self.hook("guard.py", self.ev("u1")).returncode, 0)
        self.hook("redact.py", dict(self.ev("u7"), tool_response={}))  # incident of session s1
        t = self.transcript(self.sheet)
        lines = [dict(json.loads(x), sessionId="s2") for x in t.read_text(encoding="utf-8").splitlines()]
        other = self.tmp / "s2.jsonl"
        other.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        res = audit.audit(str(other), self.scope)  # session s2: the s1 incident and s1 pending are not its own
        self.assertEqual((res["incidents"], res["incidents_other_sessions"], res["pending"]), (0, 1, []))
        self.assertEqual(res["verdict"], "VIOLATION")  # ... but its own image u1 was never delivered-recorded
        res = audit.audit(str(self.transcript(self.sheet)), self.scope)  # session unknown: everything counts
        self.assertEqual(res["incidents"], 1)


class TestMediaGuardInstall(MediaGuardBase):
    def test_MG14_install_is_idempotent_and_keeps_foreign_settings(self):
        sf = self.ws / ".claude" / "settings.json"
        data = json.loads(sf.read_text(encoding="utf-8"))
        data["permissions"] = {"allow": ["Bash(ls:*)"]}
        data["hooks"]["PreToolUse"].insert(0, {"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]})
        sf.write_text(json.dumps(data), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            install_guard.install(self.ws, self.projects)
            install_guard.install(self.ws, self.projects)
        data = json.loads(sf.read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"], {"allow": ["Bash(ls:*)"]})
        pre = data["hooks"]["PreToolUse"]
        self.assertEqual(sum(install_guard._is_ours(e) for e in pre), 1)
        self.assertEqual(pre[0]["hooks"][0]["command"], "mine")
        self.assertTrue(install_guard.status(self.ws)["active"])

    def test_MG15_invalid_settings_stop_without_changes(self):
        sf = self.ws / ".claude" / "settings.json"
        sf.write_text("{oops", encoding="utf-8")
        with self.assertRaises(install_guard.GuardInstallError):
            install_guard.install(self.ws, self.projects)
        self.assertEqual(sf.read_text(encoding="utf-8"), "{oops")

    def test_MG16_uninstall_removes_only_ours_and_keeps_audit(self):
        self.hook("guard.py", {"tool_name": "Read", "tool_input": {"file_path": str(self.sheet)}})
        sf = self.ws / ".claude" / "settings.json"
        data = json.loads(sf.read_text(encoding="utf-8"))
        data["hooks"]["Stop"] = [{"hooks": [{"type": "command", "command": "mine"}]}]
        sf.write_text(json.dumps(data), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            install_guard.uninstall(self.ws)
        data = json.loads(sf.read_text(encoding="utf-8"))
        self.assertEqual(list(data["hooks"]), ["Stop"])
        self.assertFalse(self.scope_f.exists())
        self.assertTrue((self.scope_f.parent / "media_audit.jsonl").exists())
        self.assertFalse(install_guard.status(self.ws)["active"])

    def test_MG17_skill_uninstall_keeps_foreign_and_changed_skills(self):
        tgt = self.ws / ".claude" / "skills"
        foreign = tgt / "my-skill" / "SKILL.md"
        foreign.parent.mkdir(parents=True)
        foreign.write_text("# mine\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            install_skills.main(str(tgt))
            changed = tgt / "video-editing" / "SKILL.md"
            changed.write_text(changed.read_text(encoding="utf-8") + "\nmy note\n", encoding="utf-8")
            install_skills.uninstall(str(tgt))
            install_skills.uninstall(str(tgt))  # repeat = no error
        self.assertTrue(foreign.exists())
        self.assertTrue(changed.exists())
        self.assertFalse((tgt / "outdoor-video-director").exists())
        man = json.loads((tgt / install_skills.MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(list(man["skills"]), ["video-editing"])

    def test_MG18_template_defaults_match_the_public_policy(self):
        tpl = json.loads((ROOT / "templates" / "share_scope.example.json").read_text(encoding="utf-8"))
        self.assertFalse(tpl["audio_allowed"])
        self.assertFalse(tpl["originals_allowed"])
        for e in (".mp4", ".insv", ".mov", ".mp3", ".wav", ".m4a"):
            self.assertIn(e, tpl["forbidden_media_ext"])
        self.assertEqual(tpl["allowed_mcp"], [])
        self.assertTrue(all("{projects_dir}" in d for d in tpl["allowed_image_dirs"]))


if __name__ == "__main__":
    unittest.main()
