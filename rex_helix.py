"""An isolated Yazi sidebar for an existing Helix pane in Rex (Windows)."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def rex(*args, data=None, as_json=False):
    result = subprocess.run(
        [shutil.which("rex") or "rex", "--autostart=false", *args],
        input=data, capture_output=True, encoding="utf-8", errors="replace",
        timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout) if as_json else result.stdout


def open_command(paths):
    # Windows forbids double quotes and controls in file names. Double percent
    # prevents Helix from interpreting a file name as an editor/shell expansion.
    if not paths or any('"' in p or any(ord(c) < 32 for c in p) for p in paths):
        raise ValueError("Invalid file name")
    return ':open -- ' + ' '.join('"' + p.replace('%', '%%') + '"' for p in paths)


def open_files(block, paths):
    command = open_command(paths)
    process = rex("block", "call", "-b", block, "process", as_json=True)
    running = process.get("foreground") or process.get("child") or {}
    if process.get("last_exit") is not None or running.get("name", "").lower() not in {"hx", "hx.exe", "helix", "helix.exe"}:
        raise RuntimeError("The linked Helix editor is no longer running. Start a new pair.")
    # Two Esc presses leave insert mode, a picker, or a command prompt.
    rex("send-key", "-b", block, "esc", "esc")
    # ':' must be a key event: a pasted colon in normal mode is file content.
    rex("send-key", "-b", block, "shift+[Semicolon]")
    rex("send", "-b", block, "--submit", data=command[1:])
    rex("focus", block)


def launch(directory, session=None):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Choose a project directory")
    for program in ("rex", "hx", "yazi"):
        if not shutil.which(program):
            raise RuntimeError(f"{program} is not on PATH")
    if not session:
        session = rex("whoami", "--json", as_json=True).get("session_id")
    if not session:
        sessions = rex("ls", "--json", as_json=True)["sessions"]
        if len(sessions) != 1:
            raise RuntimeError("Pass --session NAME to choose a Rex session (see rex ls).")
        session = sessions[0]["session_id"]
    editor = rex(
        "window", "new", "-s", session, "Helix + Yazi", "-c", str(directory),
        "--shell=none", "--json", "--", shutil.which("hx"), as_json=True,
    )
    block = editor["block_ids"][0]
    try:
        sidebar = rex(
            "split", "-b", block, "--split=right", "--ratio=25", "-c", str(directory),
            "--label", "Files", "--shell=none", "--json",
            "--env", f"YAZI_CONFIG_HOME={ROOT / 'yazi'}",
            "--env", f"REX_HELIX_BLOCK={block}",
            "--env", f"REX_HELIX_SCRIPT={Path(__file__).resolve()}",
            "--env", f"REX_HELIX_PYTHON={sys.executable}",
            "--", shutil.which("yazi"), str(directory), as_json=True,
        )
    except Exception:
        print(f"Helix was created as {block}; could not create the sidebar.", file=sys.stderr)
        raise
    # Apply the size after the Windows client has created both panes as well.
    view = rex("session", "inspect", session, "--json", as_json=True)
    rex("api", "call", "session.resize_pane", json.dumps({
        "session_id": view["session_id"], "direction": "horizontal",
        "before_block_id": block, "after_block_id": sidebar["block_ids"][0], "ratio": 0.75,
    }))
    return {"editor": block, "files": sidebar["block_ids"][0], "window": editor["window_id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default=".")
    parser.add_argument("--session", help="Rex session name or ID")
    parser.add_argument("--open", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.open:
            block = os.environ.get("REX_HELIX_BLOCK")
            if not block:
                raise RuntimeError("No linked Helix pane. Launch Yazi through rex_helix.py.")
            open_files(block, args.open)
        else:
            print(json.dumps(launch(args.directory, args.session), indent=2))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
