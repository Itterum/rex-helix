import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

import rex_helix as app


class ProfileValidationTests(unittest.TestCase):
    def test_missing_explicit_home_fails_before_creating_any_pane(self):
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=app.ROOT) as folder:
            with patch.object(Path, "home", return_value=Path(folder)), patch.object(app, "rex") as rex:
                with self.assertRaisesRegex(ValueError, "does not exist"):
                    app.launch(app.ROOT, session="unused", profile="personal")
                rex.assert_not_called()


@unittest.skipUnless(os.environ.get("REX_HELIX_INTEGRATION"), "requires a running Rex server")
class ProfileIntegrationTests(unittest.TestCase):
    def test_session_name_selects_existing_home_and_explicit_flag_wins(self):
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=app.ROOT) as folder:
            homes = Path(folder) / "user home"
            for name in (".codex", ".codex-personal", "custom-home"):
                (homes / name).mkdir(parents=True)
            owned = app.rex("new", "profile-check-" + uuid.uuid4().hex[:8], "--json", as_json=True)["session_id"]
            command = [sys.executable, "-u", "-c", "import os,time; print('HOME='+os.environ.get('CODEX_HOME','unset')); time.sleep(600)"]
            try:
                with patch.object(Path, "home", return_value=homes), patch.object(app, "codex_command", return_value=command), patch.dict(os.environ, {"CODEX_HOME": str(homes / "custom-home")}):
                    for label, explicit, expected in (
                        ("work", None, ".codex"),
                        ("personal", None, ".codex-personal"),
                        ("work", "personal", ".codex-personal"),
                        ("other", None, "custom-home"),
                        ("personal", None, "custom-home"),
                    ):
                        # The last case verifies a missing automatic profile.
                        if label == "personal" and expected == "custom-home":
                            (homes / ".codex-personal").rmdir()
                        app.rex("session", "rename", owned, label)
                        pair = app.launch(app.ROOT, owned, profile=explicit)
                        end = time.monotonic() + 10
                        while time.monotonic() < end:
                            screen = app.rex("capture", "-b", pair["agent"], "--trim", "--unwrap")
                            if "HOME=" in screen:
                                break
                            time.sleep(0.1)
                        self.assertIn("HOME=" + str((homes / expected).resolve()), screen)
                        if expected != "custom-home":
                            view = app.rex("session", "inspect", owned, "--json", as_json=True)
                            window = next(w for w in view["windows"] if w["window_id"] == pair["window"])
                            self.assertIn(explicit or label, window["label"])
            finally:
                app.rex("kill", owned)

    def test_work_personal_and_inherited_homes_are_isolated(self):
        with tempfile.TemporaryDirectory(prefix="rex helix test ", dir=app.ROOT) as folder:
            homes = Path(folder) / "user home"
            for name in (".codex", ".codex-personal", "custom-home"):
                (homes / name).mkdir(parents=True)
            owned = app.rex("new", "profile-check-" + uuid.uuid4().hex[:8], "--json", as_json=True)["session_id"]
            original = os.environ.get("CODEX_HOME")
            try:
                command = [sys.executable, "-u", "-c", "import os,time; print('HOME='+os.environ.get('CODEX_HOME','unset')); time.sleep(600)"]
                pairs = []
                with patch.object(Path, "home", return_value=homes), patch.object(app, "codex_command", return_value=command):
                    for profile, name in (("work", ".codex"), ("personal", ".codex-personal"), (None, "custom-home")):
                        expected = str((homes / name).resolve())
                        with patch.dict(os.environ, {"CODEX_HOME": str(homes / "custom-home")}):
                            pair = app.launch(app.ROOT, owned, profile=profile)
                        pairs.append((pair, expected))
                for pair, expected in pairs:
                    end = time.monotonic() + 10
                    while time.monotonic() < end:
                        screen = app.rex("capture", "-b", pair["agent"], "--trim", "--unwrap")
                        if "HOME=" + expected in screen:
                            break
                        time.sleep(0.1)
                    self.assertIn("HOME=" + expected, screen)
                self.assertEqual(os.environ.get("CODEX_HOME"), original)
                view = app.rex("session", "inspect", owned, "--json", as_json=True)
                for pair, profile in zip(pairs[:2], ("work", "personal")):
                    window = next(w for w in view["windows"] if w["window_id"] == pair[0]["window"])
                    self.assertIn(profile, window["label"])
            finally:
                app.rex("kill", owned)
