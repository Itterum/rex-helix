#!/usr/bin/env python3
"""Codex + Yazi in Rex or Zellij, with an on-demand Helix editor and Git diff."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
EDITOR_LABEL = "rex-helix:editor"
DIFF_LABEL = "rex-helix:diff"
CODEX_HOMES = {"work": ".codex", "personal": ".codex-personal"}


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
    # Reject names that cannot be passed in a quoted Helix command. Double percent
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


def codex_command():
    program = shutil.which("codex")
    if not program:
        raise RuntimeError("codex is not on PATH")
    if Path(program).suffix.lower() in {".cmd", ".bat"}:
        # npm's .cmd shim cannot be started directly by CreateProcess.
        script = Path(program).parent / "node_modules/@openai/codex/bin/codex.js"
        node = shutil.which("node")
        if node and script.is_file():
            return [node, str(script)]
        return ["pwsh.exe", "-NoProfile", "-Command", "& '" + program.replace("'", "''") + "'"]
    return [program]


def git_diff(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Select a file to view its diff")
    command = ["git", "--literal-pathspecs", "-c", "core.quotepath=false", "-C", str(path.parent)]
    def run(*args):
        return subprocess.run(command + list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    root = run("rev-parse", "--show-toplevel")
    if root.returncode:
        raise RuntimeError("This file is not in a Git repository: " + root.stderr.strip())
    head = run("rev-parse", "--verify", "HEAD")
    tracked = run("ls-files", "--error-unmatch", "--", str(path))
    flags = ["--no-pager", "diff", "--no-ext-diff", "--no-textconv", "--color=always"]
    if head.returncode == 0 and tracked.returncode == 0:
        result = run(*flags, "HEAD", "--", str(path))
    else:
        result = run(*flags, "--no-index", "--", os.devnull, str(path))
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.strip())
    relative = os.path.relpath(path, root.stdout.strip())
    return f"Changes against HEAD (saved files): {relative}\n\n" + (result.stdout or "No changes relative to HEAD.\n")


def workspace_window(anchor):
    view = rex("session", "inspect", anchor, "--json", as_json=True)
    for window in view["windows"]:
        if any(b["block_id"] == anchor for layer in window["layers"] for b in layer["blocks"]):
            return window
    raise RuntimeError("The linked workspace pane is no longer available")


def diff_command(key, paths):
    if len(paths) != 1:
        raise ValueError("Select one file for diff")
    content = git_diff(paths[0])
    cache_base = (os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) if os.name == "nt" else (
        os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    )
    cache = Path(cache_base) / "rex-helix/diffs"
    cache.mkdir(parents=True, exist_ok=True)
    snapshot = cache / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".patch")
    snapshot.write_text(content, encoding="utf-8")
    program = shutil.which("less")
    if not program:
        raise RuntimeError("less is not on PATH (it is included with Git for Windows)")
    return [program, "-R", "-+F", "--", str(snapshot)]


def review_file(anchor, paths, mode="edit"):
    window = workspace_window(anchor)
    label = EDITOR_LABEL if mode == "edit" else DIFF_LABEL
    block = next((b["block_id"] for layer in window["layers"] for b in layer["blocks"] if b.get("label") == label), None)
    if mode == "edit" and not block:
        process = rex("block", "call", "-b", anchor, "process", as_json=True)
        if (process.get("child") or {}).get("name", "").lower() in {"hx", "hx.exe", "helix", "helix.exe"}:
            block = anchor  # Support an already-open editor-first workspace.
    if mode == "diff":
        command = diff_command(anchor, paths)  # Validate Git before creating any pane.
    else:
        open_command(paths)  # Validate names even when opening a new editor.
        program = shutil.which("hx")
        if not program:
            raise RuntimeError("hx is not on PATH")
        command = [program, *paths]
    if block:
        if mode == "edit":
            open_files(block, paths)
        else:
            process = rex("block", "call", "-b", block, "process", as_json=True)
            if (process.get("child") or {}).get("name", "").lower() not in {"less", "less.exe"}:
                raise RuntimeError("The diff pane is no longer running less; close it and try again")
            rex("send-key", "-b", block, "ctrl+g", "shift+r", "g")
    else:
        process = rex("block", "call", "-b", anchor, "process", as_json=True)
        cwd = (process.get("child") or {}).get("cwd") or str(Path(paths[0]).parent)
        created = rex(
            "split", "-b", anchor, "--split=below", "--ratio=45", "--label", label,
            "--shell=none", "--focus=false", "-c", cwd, "--env", "LESSCHARSET=utf-8",
            "--env", f"PATH={os.environ.get('PATH', '')}",
            "--json", "--", *command, as_json=True,
        )
        block = created["block_ids"][0]
    if block != anchor:
        rex("zoom", block, "--on")
    rex("focus", block)
    return block


def codex_home(profile=None):
    if profile is not None:
        if profile not in CODEX_HOMES:
            raise ValueError(f"Unknown Codex profile: {profile}")
        home = Path.home() / CODEX_HOMES[profile]
        if not home.is_dir():
            raise ValueError(f"Codex home does not exist: {home}. Set up this configuration first.")
    else:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    return home.resolve()


def launch(directory, session=None, editor=False, profile=None):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Choose a project directory")
    if editor and profile:
        raise ValueError("--profile selects Codex configuration and cannot be used with --editor")
    home = None if editor else codex_home(profile)
    for program in ("rex", "yazi", *(('hx',) if editor else ())):
        if not shutil.which(program):
            raise RuntimeError(f"{program} is not on PATH")
    if not session:
        session = rex("whoami", "--json", as_json=True).get("session_id")
    if not session:
        sessions = rex("ls", "--json", as_json=True)["sessions"]
        if len(sessions) != 1:
            raise RuntimeError("Pass --session NAME to choose a Rex session (see rex ls).")
        session = sessions[0]["session_id"]
    if not editor and profile is None:
        selected = rex("session", "inspect", session, "--json", as_json=True)
        session = selected["session_id"]
        name = selected.get("label")
        if name in CODEX_HOMES and (Path.home() / CODEX_HOMES[name]).is_dir():
            profile = name
            home = codex_home(profile)
    command = [shutil.which("hx")] if editor else codex_command()
    title = "Helix + Yazi" if editor else "Codex + Yazi" + (f" [{profile}]" if profile else "")
    environment = [] if home is None else ["--env", f"CODEX_HOME={home}"]
    primary = rex(
        "window", "new", "-s", session, title, "-c", str(directory),
        "--shell=none", "--json", "--env", f"PATH={os.environ.get('PATH', '')}",
        *environment, "--", *command, as_json=True,
    )
    block = primary["block_ids"][0]
    try:
        sidebar = rex(
            "split", "-b", block, "--split=right", "--ratio=25", "-c", str(directory),
            "--label", "Files", "--shell=none", "--focus=false", "--json",
            "--env", f"PATH={os.environ.get('PATH', '')}",
            "--env", f"YAZI_CONFIG_HOME={ROOT / 'yazi'}",
            "--env", f"REX_HELIX_BLOCK={block}",
            "--env", f"REX_HELIX_ANCHOR={block}",
            "--env", "REX_HELIX_BACKEND=rex",
            "--env", f"REX_HELIX_SCRIPT={Path(__file__).resolve()}",
            "--env", f"REX_HELIX_PYTHON={sys.executable}",
            "--", shutil.which("yazi"), str(directory), as_json=True,
        )
    except Exception:
        print(f"The primary pane was created as {block}; could not create the sidebar.", file=sys.stderr)
        raise
    # Apply the size after the Windows client has created both panes as well.
    view = rex("session", "inspect", session, "--json", as_json=True)
    rex("api", "call", "session.resize_pane", json.dumps({
        "session_id": view["session_id"], "direction": "horizontal",
        "before_block_id": block, "after_block_id": sidebar["block_ids"][0], "ratio": 0.75,
    }))
    rex("focus", block)
    return {"editor" if editor else "agent": block, "files": sidebar["block_ids"][0], "window": primary["window_id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default=".")
    parser.add_argument("--session", help="target session: Rex name/ID or Zellij name")
    parser.add_argument("--backend", choices=("rex", "zellij"), default=(
        os.environ.get("REX_HELIX_BACKEND") or ("zellij" if os.environ.get("ZELLIJ") else "rex")
    ), help="pane manager (auto-detected inside Zellij, otherwise Rex)")
    parser.add_argument("--editor", action="store_true", help="start with Helix instead of Codex")
    parser.add_argument("--profile", "-p", choices=CODEX_HOMES, help="Codex home: work=~/.codex, personal=~/.codex-personal")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--open", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    actions.add_argument("--diff", nargs="+", metavar="FILE", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.backend == "zellij":
            import zellij_backend as backend
        else:
            backend = sys.modules[__name__]
        if args.open or args.diff:
            block = os.environ.get("REX_HELIX_ANCHOR") or os.environ.get("REX_HELIX_BLOCK")
            if not block:
                raise RuntimeError("No linked workspace pane. Launch Yazi through rex_helix.py.")
            backend.review_file(block, args.open or args.diff, mode="diff" if args.diff else "edit")
        else:
            print(json.dumps(backend.launch(args.directory, args.session, editor=args.editor, profile=args.profile), indent=2))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
