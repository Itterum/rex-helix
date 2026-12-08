import unittest
import os
from pathlib import Path
import tempfile
import subprocess
import time
import uuid
from unittest.mock import patch

import rex_helix


class BridgeTests(unittest.TestCase):
    def test_editor_first_open_reuses_anchor_without_maximizing(self):
        with patch.object(rex_helix, "workspace_window", return_value={"layers": [{"blocks": []}]}), \
             patch.object(rex_helix, "rex", return_value={"child": {"name": "hx"}}) as call, \
             patch.object(rex_helix.shutil, "which", return_value="hx"), \
             patch.object(rex_helix, "open_files") as open_files:
            self.assertEqual(rex_helix.review_file("block:editor", ["file.txt"]), "block:editor")
            open_files.assert_called_once_with("block:editor", ["file.txt"])
            self.assertFalse(any(args[0] in ("zoom", "split") for args, _ in call.call_args_list))

    def test_windows_paths_are_literal_helix_arguments(self):
        self.assertEqual(
            rex_helix.open_command(["D:/test/a b.txt", "D:/тест/it's %sh{bad}.txt"]),
            ':open -- "D:/test/a b.txt" "D:/тест/it\'s %%sh{bad}.txt"',
        )

    def test_control_characters_are_rejected(self):
        with self.assertRaises(ValueError):
            rex_helix.open_command(["D:/bad\nname"])

    def test_closed_editor_gets_no_input(self):
        with patch.object(rex_helix, "rex", return_value={"last_exit": {"exit_code": 0}}) as call:
            with self.assertRaises(RuntimeError):
                rex_helix.open_files("block:closed", ["D:/file.txt"])
            self.assertEqual(call.call_count, 1)


@unittest.skipUnless(os.environ.get("REX_HELIX_INTEGRATION"), "requires a running Rex server")
class IntegrationTests(unittest.TestCase):
    def test_git_plugins_and_opening_search_result_in_helix(self):
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=rex_helix.ROOT) as directory:
            root = Path(directory)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init", "-q")
            for name in ("a-clean.txt", "b-mod.txt", "d-stage.txt"):
                (root / name).write_text("ORIGINAL_CONTENT\n")
            git("add", ".")
            git("-c", "user.name=Rex Test", "-c", "user.email=rex-test@example.invalid", "commit", "-qm", "fixture")
            (root / "b-mod.txt").write_text("MODIFIED_GIT_FILE\n")
            (root / "c-new.txt").write_text("UNTRACKED_CONTENT\n")
            (root / "d-stage.txt").write_text("STAGED_CONTENT\n")
            git("add", "d-stage.txt")
            owned = rex_helix.rex("new", "check-" + uuid.uuid4().hex[:8], "--json", as_json=True)["session_id"]
            try:
                pair = rex_helix.launch(root, owned, editor=True)
                def wait_for(block, check):
                    end = time.monotonic() + 12
                    while time.monotonic() < end:
                        screen = rex_helix.rex("capture", "-b", block, "--trim")
                        if check(screen):
                            return screen
                        time.sleep(0.1)
                    self.fail(screen)
                wait_for(pair["editor"], lambda s: "NORMAL" in s)
                status = wait_for(pair["files"], lambda s: "b-mod.txt" in s and any("b-mod.txt" in line and " M" in line for line in s.splitlines()))
                self.assertRegex(status, r"c-new\.txt[^\r\n]*\?")
                self.assertRegex(status, r"d-stage\.txt[^\r\n]*S")
                rex_helix.rex("send-key", "-b", pair["files"], "g", "j")
                time.sleep(0.2)  # Let the plugin start its character prompt.
                rex_helix.rex("send-key", "-b", pair["files"], "c")
                wait_for(pair["files"], lambda s: "c-new.txt" in s.rstrip().splitlines()[-1])
                rex_helix.rex("send-key", "-b", pair["files"], "g", "v")
                changed = wait_for(pair["files"], lambda s: "Git changes" in s and "b-mod.txt" in s)
                self.assertNotIn("a-clean.txt", changed)
                self.assertIn("c-new.txt", changed)
                self.assertIn("d-stage.txt", changed)
                rex_helix.rex("send-key", "-b", pair["files"], "g", "j")
                time.sleep(0.2)
                rex_helix.rex("send-key", "-b", pair["files"], "b")
                wait_for(pair["files"], lambda s: "b-mod.txt" in s.rstrip().splitlines()[-1])
                rex_helix.rex("send-key", "-b", pair["files"], "enter")
                wait_for(pair["editor"], lambda s: "MODIFIED_GIT_FILE" in s)
                rex_helix.rex("send-key", "-b", pair["files"], "ctrl+s")
                wait_for(pair["files"], lambda s: "a-clean.txt" in s and "Git changes" not in s)
            finally:
                rex_helix.rex("kill", owned)

    def test_yazi_opens_literal_paths_and_preserves_unsaved_buffers(self):
        session = None
        pair = None
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=rex_helix.ROOT) as directory:
            root = Path(directory)
            folder = root / "src"
            folder.mkdir()
            (folder / "a it's %sh{oops} файл.txt").write_text("FIRST_FILE_MARKER\n", encoding="utf-8")
            (folder / "b second.txt").write_text("SECOND_FILE_MARKER\n", encoding="utf-8")
            try:
                session = rex_helix.rex("new", "check-" + uuid.uuid4().hex[:8], "--json", as_json=True)["session_id"]
                pair = rex_helix.launch(root, session, editor=True)
                view = rex_helix.rex("session", "inspect", session, "--json", as_json=True)
                window = next(w for w in view["windows"] if w["window_id"] == pair["window"])
                split = window["layers"][0]["layout"]["split"]
                self.assertEqual(split["before"]["block_id"], pair["editor"])
                self.assertEqual(split["after"]["block_id"], pair["files"])
                self.assertAlmostEqual(split["ratio"], 0.75)

                def wait_for(block, text):
                    end = time.monotonic() + 10
                    while time.monotonic() < end:
                        screen = rex_helix.rex("capture", "-b", block, "--trim")
                        if text in screen:
                            return screen
                        time.sleep(0.1)
                    self.fail(f"Missing {text!r}: {screen}")

                wait_for(pair["editor"], "NORMAL")
                wait_for(pair["files"], "src")
                rex_helix.rex("send-key", "-b", pair["files"], "enter")
                wait_for(pair["files"], "oops")
                rex_helix.rex("send-key", "-b", pair["files"], "enter")
                wait_for(pair["editor"], "FIRST_FILE_MARKER")
                view = rex_helix.rex("session", "inspect", session, "--json", as_json=True)
                window = next(w for w in view["windows"] if w["window_id"] == pair["window"])
                self.assertIsNone(window.get("tiled_zoomed_block_id"))
                rex_helix.rex("send-key", "-b", pair["editor"], "i")
                rex_helix.rex("send", "-b", pair["editor"], data="UNSAVED_EDIT_")
                rex_helix.rex("send-key", "-b", pair["editor"], "esc")
                rex_helix.rex("send-key", "-b", pair["files"], "j", "enter")
                wait_for(pair["editor"], "SECOND_FILE_MARKER")
                view = rex_helix.rex("session", "inspect", session, "--json", as_json=True)
                window = next(w for w in view["windows"] if w["window_id"] == pair["window"])
                self.assertIsNone(window.get("tiled_zoomed_block_id"))
                self.assertEqual(sum(len(layer["blocks"]) for layer in window["layers"]), 2)
                rex_helix.open_files(pair["editor"], [str(folder / "a it's %sh{oops} файл.txt")])
                wait_for(pair["editor"], "UNSAVED_EDIT_FIRST_FILE_MARKER")
                self.assertEqual((folder / "a it's %sh{oops} файл.txt").read_text(), "FIRST_FILE_MARKER\n")
                other_session = rex_helix.rex("new", "check-" + uuid.uuid4().hex[:8], "--json", as_json=True)["session_id"]
                try:
                    other = rex_helix.launch(root, other_session, editor=True)
                    wait_for(other["editor"], "NORMAL")
                    wait_for(other["files"], "src")
                    rex_helix.rex("send-key", "-b", other["files"], "enter")
                    wait_for(other["files"], "oops")
                    rex_helix.rex("send-key", "-b", other["files"], "j", "enter")
                    wait_for(other["editor"], "SECOND_FILE_MARKER")
                    self.assertIn("UNSAVED_EDIT_FIRST_FILE_MARKER", rex_helix.rex("capture", "-b", pair["editor"], "--trim"))
                finally:
                    rex_helix.rex("kill", other_session)
            finally:
                if session:
                    rex_helix.rex("kill", session)


if __name__ == "__main__":
    unittest.main()
