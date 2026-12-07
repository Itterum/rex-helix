import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

import rex_helix as app


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def fixture(root):
    git(root, "init", "-q")
    (root / "a-change.txt").write_text("ORIGINAL\n")
    (root / "b-clean.txt").write_text("CLEAN\n")
    git(root, "add", ".")
    git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    (root / "a-change.txt").write_text("MODIFIED\n")


class DiffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="rex helix test ", dir=app.ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture(self.root)

    def test_diff_includes_staged_and_unstaged_relative_to_head(self):
        git(self.root, "add", "a-change.txt")
        (self.root / "a-change.txt").write_text("LATEST\n")
        diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(self.root / "a-change.txt"))
        self.assertIn("-ORIGINAL", diff)
        self.assertIn("+LATEST", diff)

    def test_new_file_uses_literal_path_and_is_entirely_added(self):
        file = self.root / "new [1] it's %file.txt"
        file.write_text("NEW_FILE_CONTENT\n")
        diff = re.sub(r"\x1b\[[0-9;]*m", "", app.git_diff(file))
        self.assertIn("+NEW_FILE_CONTENT", diff)

    def test_clean_file_has_clear_message(self):
        self.assertIn("No changes", app.git_diff(self.root / "b-clean.txt"))

    def test_non_repository_fails_without_opening_a_tool(self):
        with tempfile.TemporaryDirectory(prefix="rex-nonrepo-") as folder:
            file = Path(folder) / "plain.txt"
            file.write_text("plain\n")
            with self.assertRaises(RuntimeError):
                app.git_diff(file)


@unittest.skipUnless(os.environ.get("REX_HELIX_INTEGRATION"), "requires a running Rex server")
class WorkspaceTests(unittest.TestCase):
    def test_lazygit_uses_selected_directory_and_maximizes(self):
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=app.ROOT) as folder:
            root = Path(folder)
            fixture(root)
            created = app.rex(
                "new", "lazygit-check-" + uuid.uuid4().hex[:8], "-c", str(root),
                "--shell=none", "--json", "--", sys.executable, "-c",
                "import time; time.sleep(600)", as_json=True,
            )
            owned = created["session_id"]
            try:
                view = app.rex("session", "inspect", owned, "--json", as_json=True)
                anchor = view["windows"][0]["focused_block_id"]
                opened = app.rex(
                    "do", "-s", owned, "-b", anchor, str(app.ROOT / "rex/terminal.lua"),
                    "--action", "rex_helix_lazygit", "--json", as_json=True,
                )["block_ids"][0]
                end = time.monotonic() + 10
                while time.monotonic() < end:
                    process = app.rex("block", "call", "-b", opened, "process", as_json=True)
                    child = process.get("child") or {}
                    if child.get("cwd") and child.get("name", "").lower() in ("lazygit", "lazygit.exe"):
                        break
                    time.sleep(0.1)
                self.assertEqual(Path(child["cwd"]).resolve(), root.resolve())
                self.assertIn(child["name"].lower(), ("lazygit", "lazygit.exe"))
                view = app.rex("session", "inspect", owned, "--json", as_json=True)
                self.assertEqual(view["windows"][0]["tiled_zoomed_block_id"], opened)
                self.assertEqual(view["windows"][0]["focused_block_id"], opened)
                terminal = app.rex(
                    "do", "-s", owned, "-b", opened, str(app.ROOT / "rex/terminal.lua"),
                    "--action", "rex_helix_terminal_below", "--json", as_json=True,
                )["block_ids"][0]
                expected_shell = "pwsh" if os.name == "nt" else "bash"
                end = time.monotonic() + 10
                while time.monotonic() < end:
                    process = app.rex("block", "call", "-b", terminal, "process", as_json=True)
                    child = process.get("child") or {}
                    if child.get("name", "").lower().removesuffix(".exe") == expected_shell:
                        break
                    time.sleep(0.1)
                self.assertEqual(child.get("name", "").lower().removesuffix(".exe"), expected_shell)
                self.assertEqual(Path(child["cwd"]).resolve(), root.resolve())
            finally:
                app.rex("kill", owned)

    def test_agent_start_lazy_tools_zoom_reuse_and_unsaved_buffer(self):
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=app.ROOT) as folder:
            root = Path(folder)
            fixture(root)
            owned = app.rex("new", "workspace-check-" + uuid.uuid4().hex[:8], "--json", as_json=True)["session_id"]
            try:
                idle = [sys.executable, "-u", "-c", "import time; print('IDLE_AGENT'); time.sleep(600)"]
                with patch.object(app, "codex_command", return_value=idle):
                    pair = app.launch(root, owned)
                agent = pair["agent"]
                def window():
                    view = app.rex("session", "inspect", owned, "--json", as_json=True)
                    return next(w for w in view["windows"] if w["window_id"] == pair["window"])
                def blocks():
                    return [b for layer in window()["layers"] for b in layer["blocks"]]
                def wait_for(block, text):
                    end = time.monotonic() + 12
                    while time.monotonic() < end:
                        screen = app.rex("capture", "-b", block, "--trim")
                        if text in screen:
                            return
                        time.sleep(0.1)
                    self.fail(screen)
                self.assertEqual(len(blocks()), 2)
                self.assertNotIn("editor", pair)
                wait_for(agent, "IDLE_AGENT")
                pid = app.rex("block", "call", "-b", agent, "process", as_json=True)["child"]["pid"]
                wait_for(pair["files"], "a-change.txt")
                app.rex("send-key", "-b", pair["files"], "j", "enter")  # after .git
                end = time.monotonic() + 8
                while time.monotonic() < end:
                    editors = [b for b in blocks() if b.get("label") == app.EDITOR_LABEL]
                    if editors:
                        break
                    time.sleep(0.1)
                self.assertEqual(len(editors), 1)
                editor = editors[0]["block_id"]
                wait_for(editor, "MODIFIED")
                self.assertEqual(window()["tiled_zoomed_block_id"], editor)
                app.rex("send-key", "-b", editor, "i")
                app.rex("send", "-b", editor, data="UNSAVED_")
                app.rex("send-key", "-b", editor, "esc")
                app.rex("zoom", editor, "--off")
                app.rex("send-key", "-b", pair["files"], "g", "x")
                end = time.monotonic() + 8
                while time.monotonic() < end:
                    diffs = [b for b in blocks() if b.get("label") == app.DIFF_LABEL]
                    if diffs:
                        break
                    time.sleep(0.1)
                self.assertEqual(len(diffs), 1)
                diff = diffs[0]["block_id"]
                wait_for(diff, "+MODIFIED")
                self.assertEqual(window()["tiled_zoomed_block_id"], diff)
                app.rex("send-key", "-b", diff, "[Slash]")
                app.rex("send", "-b", diff, data="unfinished search")
                again = app.review_file(agent, [str(root / "b-clean.txt")], mode="diff")
                self.assertEqual(again, diff)
                wait_for(diff, "No changes")
                self.assertEqual(app.review_file(agent, [str(root / "b-clean.txt")]), editor)
                wait_for(editor, "CLEAN")
                self.assertEqual(app.review_file(agent, [str(root / "a-change.txt")]), editor)
                wait_for(editor, "UNSAVED_MODIFIED")
                self.assertEqual(len(blocks()), 4)
                self.assertEqual(app.rex("block", "call", "-b", agent, "process", as_json=True)["child"]["pid"], pid)
                # A second workspace in the SAME session must get its own tools.
                with patch.object(app, "codex_command", return_value=idle):
                    other = app.launch(root, owned)
                second_editor = app.review_file(other["agent"], [str(root / "b-clean.txt")])
                self.assertNotEqual(second_editor, editor)
                second_diff = app.review_file(other["agent"], [str(root / "b-clean.txt")], mode="diff")
                self.assertNotEqual(second_diff, diff)
                wait_for(second_diff, "No changes")
                wait_for(editor, "UNSAVED_MODIFIED")
                self.assertEqual(len(blocks()), 4)
                terminal = app.rex(
                    "do", "-s", owned, "-b", editor, str(app.ROOT / "rex/terminal.lua"),
                    "--action", "rex_helix_terminal_below", "--json", as_json=True,
                )["block_ids"][0]
                active = window()
                self.assertEqual(active["focused_block_id"], terminal)
                self.assertIn(active.get("tiled_zoomed_block_id"), (None, terminal))
            finally:
                app.rex("kill", owned)
