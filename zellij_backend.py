"""Zellij CLI integration; shares editor commands, profiles and Git diff with Rex."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import rex_helix as common


def zellij(*args, session=None, as_json=False):
    session = session or os.environ.get("ZELLIJ_SESSION_NAME")
    if not session:
        raise RuntimeError("No Zellij session. Run inside Zellij or select --session NAME.")
    result = subprocess.run(
        [shutil.which("zellij") or "zellij", "--session", session, "action", *args],
        capture_output=True, encoding="utf-8", errors="replace", timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout) if as_json else result.stdout.strip()


def pane_id(pane):
    return "terminal_" + str(pane["id"])


def selected_profile(session, explicit):
    if explicit is not None:
        common.codex_home(explicit)  # Validate before creating a tab.
        return explicit
    if session in common.CODEX_HOMES and (Path.home() / common.CODEX_HOMES[session]).is_dir():
        return session
    return None


def layout(directory, editor=False, profile=None):
    """Quote KDL strings as JSON; commands and paths never pass through a shell."""
    directory = str(directory)
    script = str(Path(__file__).resolve())
    primary = [script, "primary"]
    if not editor:
        primary += ["--codex-home", str(common.codex_home(profile))]
    primary += [directory, "--", *( [shutil.which("hx")] if editor else common.codex_command())]
    files = [script, "files", "--yazi", shutil.which("yazi")]
    if editor:
        files += ["--editor"]
    files += [directory]
    title = "Helix + Yazi" if editor else "Codex + Yazi" + (f" [{profile}]" if profile else "")
    quote = lambda value: json.dumps(str(value), ensure_ascii=False)
    def pane(name, size, args, focus=False):
        return (f'        pane name={quote(name)} size="{size}%" command={quote(sys.executable)} '
                f'close_on_exit=true focus={str(focus).lower()} {{\n'
                f'            args {" ".join(quote(arg) for arg in args)}\n        }}\n')
    return (f'layout {{\n    tab name={quote(title)} cwd={quote(directory)} {{\n'
            '        pane split_direction="vertical" {\n'
            + pane("Helix" if editor else "Codex", 75, primary, True)
            + pane("Files", 25, files)
            + '        }\n    }\n}\n')


def launch(directory, session=None, editor=False, profile=None):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Choose a project directory")
    if editor and profile:
        raise ValueError("--profile selects Codex configuration and cannot be used with --editor")
    for program in ("zellij", "yazi", *(('hx',) if editor else ())):
        if not shutil.which(program):
            raise RuntimeError(f"{program} is not on PATH")
    session = session or os.environ.get("ZELLIJ_SESSION_NAME") or directory.name or "workspace"
    profile = None if editor else selected_profile(session, profile)
    kdl = layout(directory, editor=editor, profile=profile)
    if os.environ.get("ZELLIJ_SESSION_NAME"):
        tab = zellij("new-tab", "--layout-string", kdl, session=session)
        return {"session": session, "tab": tab}
    program = shutil.which("zellij")
    active = subprocess.run([program, "list-sessions", "--short", "--no-formatting"],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    if active.returncode == 0 and session in active.stdout.splitlines():
        zellij("new-tab", "--layout-string", kdl, session=session)
        command = [program, "attach", session]
    else:
        command = [program, "--layout-string", kdl, "attach", "--create", session]
    result = subprocess.run(command)
    if result.returncode:
        raise RuntimeError(f"Zellij exited with code {result.returncode}")
    return {"session": session}


def open_files(block, paths):
    command = common.open_command(paths)
    zellij("send-keys", "--pane-id", block, "Esc", "Esc", ":")
    zellij("paste", "--pane-id", block, command[1:])
    zellij("send-keys", "--pane-id", block, "Enter")


def review_file(anchor, paths, mode="edit"):
    panes = [p for p in zellij("list-panes", "--json", as_json=True) if not p["is_plugin"]]
    anchor = "terminal_" + str(anchor).removeprefix("terminal_")
    primary = next((p for p in panes if pane_id(p) == anchor and not p["exited"]), None)
    if primary is None:
        raise RuntimeError("The linked Zellij workspace pane is no longer available")
    label = common.EDITOR_LABEL if mode == "edit" else common.DIFF_LABEL
    tool = next((p for p in panes if p["tab_id"] == primary["tab_id"]
                 and p["title"] == label and not p["exited"]), None)
    if mode == "edit" and os.environ.get("REX_HELIX_EDITOR") == "1":
        tool = primary
    if mode == "diff":
        key = f"zellij:{os.environ.get('ZELLIJ_SESSION_NAME')}:{anchor}"
        command = common.diff_command(key, paths)
    else:
        common.open_command(paths)
        program = shutil.which("hx")
        if not program:
            raise RuntimeError("hx is not on PATH")
        command = [program, *paths]
    if tool is not None:
        block = pane_id(tool)
        if mode == "edit":
            open_files(block, paths)
        else:
            zellij("send-keys", "--pane-id", block, "Ctrl g", "R", "g")
    else:
        zellij("focus-pane-id", anchor)
        block = zellij("new-pane", "--tab-id", str(primary["tab_id"]), "--direction", "down",
                       "--name", label, "--close-on-exit", "--no-focus", "--cwd",
                       primary.get("pane_cwd") or str(Path(paths[0]).parent), "--", *command)
    zellij("focus-pane-id", block)
    if block != anchor:
        current = next(p for p in zellij("list-panes", "--json", as_json=True)
                       if not p["is_plugin"] and pane_id(p) == block)
        if not current["is_fullscreen"]:
            zellij("toggle-fullscreen", "--pane-id", block)
    return block


def run_pane():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("primary", "files"))
    parser.add_argument("--codex-home")
    parser.add_argument("--yazi")
    parser.add_argument("--editor", action="store_true")
    parser.add_argument("directory")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    # An outer Rex terminal must not advertise itself as the inner workspace.
    environment = {k: v for k, v in os.environ.items() if not k.startswith("REX_")}
    if args.role == "primary":
        if args.codex_home:
            environment["CODEX_HOME"] = args.codex_home
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
    else:
        own = str(os.environ["ZELLIJ_PANE_ID"]).removeprefix("terminal_")
        end = time.monotonic() + 10
        while True:
            panes = [p for p in zellij("list-panes", "--json", as_json=True) if not p["is_plugin"]]
            sidebar = next((p for p in panes if str(p["id"]) == own), None)
            others = [] if sidebar is None else [p for p in panes if p["tab_id"] == sidebar["tab_id"] and str(p["id"]) != own]
            if len(others) == 1:
                break
            if time.monotonic() >= end:
                raise RuntimeError("Could not find the primary pane in the new Zellij tab")
            time.sleep(0.05)
        environment.update({
            "YAZI_CONFIG_HOME": str(common.ROOT / "yazi"),
            "REX_HELIX_BACKEND": "zellij", "REX_HELIX_ANCHOR": pane_id(others[0]),
            "REX_HELIX_EDITOR": "1" if args.editor else "0",
            "REX_HELIX_SCRIPT": str(common.ROOT / "rex_helix.py"),
            "REX_HELIX_PYTHON": sys.executable,
        })
        command = [args.yazi, args.directory]
    os.chdir(args.directory)
    if os.name == "nt":
        # Windows exec starts a replacement child but exits this process. Keep
        # the wrapper alive so Zellij does not close its pane under that child.
        raise SystemExit(subprocess.call(command, env=environment))
    os.execvpe(command[0], command, environment)


if __name__ == "__main__":
    run_pane()
