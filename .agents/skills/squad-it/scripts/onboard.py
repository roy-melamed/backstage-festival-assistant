"""Generate an identity-checked board installer from a private squad config."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

SKILL = Path(__file__).resolve().parent.parent
DEFAULT = json.loads((SKILL / "workflow.json").read_text())


def board_plan(prd, config):
    digest = hashlib.sha256(prd.read_bytes()).hexdigest()
    if config["approval"].get("digest") != digest or config["sha256"] != digest:
        raise ValueError("Brief changed since approval")
    if config["runtime"] != "codex" or prd.name != config["prd"]:
        raise ValueError("Unexpected runtime or brief")
    site = config["jira"]
    if not re.fullmatch(r"[a-z0-9-]+\.atlassian\.net", site["site"]):
        raise ValueError("Expected a Jira Cloud site")
    if not re.fullmatch("[A-Z][A-Z0-9]+", site["projectKey"]) or not site["projectId"].isdecimal():
        raise ValueError("Unverified Jira project")
    owner = site["agentAssignee"]["accountId"]
    if not owner or owner == site["defaultAssignee"]["accountId"]:
        raise ValueError("Use a separate Agents identity")
    columns = site.get("columns", DEFAULT)
    if not columns or len(set(x.strip().casefold() for x in columns if x.strip())) != len(columns):
        raise ValueError("Ambiguous columns")
    return dict(site=site["site"], projectKey=site["projectKey"], projectId=site["projectId"],
                account=owner, columns=columns)


def package(prd, config, directory, action_file):
    plan = board_plan(prd, config)
    action = json.loads(action_file.read_text())
    if any(plan[k] != action.get(k) for k in ("projectKey", "projectId", "columns")):
        raise ValueError("Michael's action must match the approved project")
    if action.get("allowDelete") is not False or action.get("action") != "add-missing-columns":
        raise ValueError("Only additive board setup is supported")
    plan.update(action="add-missing-columns", allowDelete=False)
    # Only Michael's verified project-specific receipt may identify earlier additions.
    receipt = action_file.with_name("board-categories.json")
    if receipt.is_file():
        report = json.loads(receipt.read_text())
        if receipt.is_symlink() or any(report.get(k) != plan[k] for k in ("projectKey", "projectId")):
            raise ValueError("Wrong project for category reconciliation")
        ids = report["confirmedIds"]
        allowed = {n: ("Done" if n in ("Deployed to Production", "Removed from MVP", "Demo verified") else "In Progress")
                   for n in DEFAULT if n not in ("To Do", "In Progress", "Done")}
        if (not set(ids) <= set(allowed).intersection(plan["columns"])
                or len(set(ids.values())) != len(ids)
                or any(not re.fullmatch(r"[0-9]+", v) or report["categories"].get(k) != allowed[k]
                       for k, v in ids.items())):
            raise ValueError("Invalid category reconciliation scope")
        plan["confirmedIds"] = ids
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    source = (SKILL / "scripts/board.js").read_text()
    paths = ["https://" + plan["site"] + "/jira/software/" + segment + "projects/" +
             plan["projectKey"] + "/boards/*" for segment in ("", "c/")]
    manifest = dict(manifest_version=3, name="Michael - " + plan["projectKey"] + " board setup",
                    version="1.5.0", content_scripts=[dict(matches=paths, js=["plan.js", "board.js"])])
    bundle = directory / (plan["projectKey"] + "-Board.zip")
    with ZipFile(bundle.with_suffix(".part"), "w", ZIP_DEFLATED) as out:
        out.writestr("manifest.json", json.dumps(manifest, indent=2))
        out.writestr("plan.js", "const MICHAEL_BOARD_PLAN = " + json.dumps(plan) + ";\n")
        out.writestr("board.js", source)
    bundle.with_suffix(".part").replace(bundle)
    return bundle


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    for key in ("brief", "private_config", "output", "action"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    print(package(args.brief.resolve(), json.loads(args.private_config.read_text()), args.output, args.action))
