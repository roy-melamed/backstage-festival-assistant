"""Idempotent Herdr onboarding for a verified project and its private registry."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
from onboard import SKILL, board_plan, package

ROLES = ("michael", "jim", "dwight", "ryan", "pam")


def herdr(*args):
    return json.loads(subprocess.check_output(["herdr", *args], text=True, timeout=42))["result"]


def atomic(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def launch(brief, private_config, action):
    if os.environ.get("HERDR_ENV") != "1":
        raise RuntimeError("Start in the designated Herdr workspace")
    brief, private_config = brief.resolve(), private_config.resolve()
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"],
                                       text=True, cwd=brief.parent).strip())
    cfg = json.loads(private_config.read_text())
    local = json.loads(brief.with_name("squad.config.json").read_text())
    plan = board_plan(brief, cfg)
    for key in ("roles", "approval", "sha256", "project", "runtime"):
        if local[key] != cfg[key]:
            raise ValueError("Project identity mismatch")
    for key in ("projectKey", "projectId", "site", "connection"):
        if local["jira"][key] != cfg["jira"][key]:
            raise ValueError("Space mismatch")
    for role in ROLES:
        profile = SKILL / "roles" / (role + ".md")
        if not profile.is_file() or "$squad-it" not in profile.read_text():
            raise ValueError("Missing role definition for " + role)
    names = cfg["roles"]
    if set(names) != set(ROLES) or len(set(names.values())) != len(ROLES) or any(
        not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name) for name in names.values()
    ):
        raise ValueError("Expected five distinct Herdr roles")
    base = private_config.parent
    with (base / "startup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        registry = base / "onboard.json"
        identity = dict(root=str(root), projectId=plan["projectId"], site=plan["site"])
        state = json.loads(registry.read_text()) if registry.exists() else dict(identity=identity, roles={})
        if state["identity"] != identity:
            raise ValueError("Use a separate registry for every project")
        import hashlib
        version = hashlib.sha256((SKILL / "scripts/board.js").read_bytes() + action.read_bytes()).hexdigest()
        if state.get("board") != plan or state.get("version") != version or not (base / (plan["projectKey"] + "-Board.zip")).exists():
            print("Administrator helper", package(brief, cfg, base, action))
            state["board"] = plan
            state["version"] = version
            atomic(registry, state)
        current = herdr("workspace", "list")["workspaces"]
        agents = {a.get("name"): a for a in herdr("agent", "list")["agents"] if a.get("name")}
        existing = [agents[name] for name in names.values() if name in agents]
        if existing:
            for a in existing:
                if a["agent"] != "codex" or Path(a["cwd"]).resolve() != root:
                    raise RuntimeError("Role name already used outside this project")
            if len({a["workspace_id"] for a in existing}) != 1:
                raise RuntimeError("Roles span several workspaces")
            if state.get("workspace", existing[0]["workspace_id"]) != existing[0]["workspace_id"]:
                raise RuntimeError("Changed workspace, reconcile it before restoring")
            state["workspace"] = existing[0]["workspace_id"]
        if "workspace" not in state:
            if any(w["label"] == cfg["project"] for w in current):
                raise RuntimeError("An existing workspace needs reconciliation")
            created = herdr("workspace", "create", "--label", cfg["project"], "--cwd", str(root), "--no-focus")
            state["workspace"] = created["workspace"]["workspace_id"]
            state["initial_pane"] = created["root_pane"]["pane_id"]
            atomic(registry, state)
        for role in ROLES:
            name = names[role]
            if name in agents:
                a = agents[name]
                old = state["roles"].get(role, {})
                if old.get("terminal", a["terminal_id"]) != a["terminal_id"]:
                    raise RuntimeError("Changed terminal for " + role)
            else:
                if role in state["roles"]:
                    raise RuntimeError("Reconcile the recorded session for " + role)
                pane = state.pop("initial_pane", None)
                if pane is None:
                    pane = herdr("tab", "create", "--workspace", state["workspace"], "--cwd", str(root),
                                 "--label", role.title(), "--no-focus")["root_pane"]["pane_id"]
                state["roles"][role] = dict(pane=pane, state="starting")
                atomic(registry, state)
                a = herdr("agent", "start", name, "--kind", "codex", "--pane", pane, "--timeout", "30000",
                          "--", "--no-daemon", "--cd", str(root), "--sandbox", "workspace-write",
                          "--ask-for-approval", "on-request", "--no-alt-screen")["agent"]
            state["roles"][role] = dict(pane=a["pane_id"], terminal=a["terminal_id"], name=name)
            atomic(registry, state)
        print("Verified workspace", state["workspace"], "roles", ", ".join(state["roles"]))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    for parameter in ("brief", "private_config", "action"):
        parser.add_argument(parameter, type=Path)
    args = parser.parse_args()
    launch(args.brief, args.private_config, args.action)
