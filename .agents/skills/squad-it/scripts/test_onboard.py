import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import onboard
import start


class Startup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.brief = self.root / "brief.md"
        self.brief.write_text("An unrelated test application")
        digest = hashlib.sha256(self.brief.read_bytes()).hexdigest()
        self.config = dict(project="Test project", prd=self.brief.name, sha256=digest,
                           approval={"digest": digest}, runtime="codex",
                           roles={role: "sample-" + role for role in start.ROLES},
                           jira=dict(site="sample.atlassian.net", projectKey="SAMPLE", projectId="90001",
                                     connection="sample_agents", agentAssignee={"accountId": "bot"},
                                     defaultAssignee={"accountId": "personal"}))
        self.file = self.root / "squad.config.json"
        self.file.write_text(json.dumps(self.config))
        self.action = self.root / "plan.json"
        self.plan = dict(projectKey="SAMPLE", projectId="90001", columns=onboard.DEFAULT,
                         allowDelete=False, action="add-missing-columns")
        self.action.write_text(json.dumps(self.plan))

    def test_package(self):
        archive = onboard.package(self.brief, self.config, self.root, self.action)
        with ZipFile(archive) as z:
            manifest = json.loads(z.read("manifest.json"))
            self.assertNotIn("permissions", manifest)
            for url in manifest["content_scripts"][0]["matches"]:
                self.assertTrue(url.startswith("https://sample.atlassian.net/jira/software/"))
                self.assertTrue(url.endswith("/projects/SAMPLE/boards/*"))
            self.assertNotIn(b"personal", z.read("plan.js"))
            self.assertNotIn(b"FEST", z.read("plan.js"))

    def test_category_receipt(self):
        receipt = self.root / "board-categories.json"
        report = dict(projectKey="SAMPLE", projectId="90001",
                      categories={"Testing": "In Progress"}, confirmedIds={"Testing": "101"})
        receipt.write_text(json.dumps(report))
        with ZipFile(onboard.package(self.brief, self.config, self.root, self.action)) as z:
            self.assertIn(b'"confirmedIds": {"Testing": "101"}', z.read("plan.js"))
        for changes in (dict(projectId="7"), dict(confirmedIds={"Done": "5"}),
                        dict(categories={"Testing": "Done"}), dict(confirmedIds={"Testing": "x"})):
            receipt.write_text(json.dumps({**report, **changes}))
            with self.assertRaises(ValueError):
                onboard.package(self.brief, self.config, self.root, self.action)

    def test_refuse_changed_brief(self):
        self.brief.write_text("Different request")
        with self.assertRaises(ValueError):
            onboard.board_plan(self.brief, self.config)

    def test_refuse_shared_identity(self):
        self.config["jira"]["agentAssignee"]["accountId"] = "personal"
        with self.assertRaises(ValueError):
            onboard.board_plan(self.brief, self.config)

    def test_refuse_unapproved_action(self):
        for key, value in [("allowDelete", True), ("projectId", "90000"), ("columns", ["Other"])]:
            self.action.write_text(json.dumps({**self.plan, key: value}))
            with self.assertRaises(ValueError):
                onboard.package(self.brief, self.config, self.root, self.action)

    def test_first_launch_requests_michael_once(self):
        roles = [dict(name="sample-" + r, agent="codex", cwd=str(self.root), terminal_id=r,
                      workspace_id="w9", pane_id="w9:" + r) for r in start.ROLES]
        calls = []
        target = self.root / "requested-action.json"

        def fake(*args):
            if args[:2] == ("workspace", "list"):
                return dict(workspaces=[dict(workspace_id="w9")])
            if args[:2] == ("agent", "list"):
                return dict(agents=roles)
            if args[:2] == ("agent", "get"):
                return dict(agent=dict(**roles[0], agent_status="idle", state_change_seq=4,
                                       completion_seq=5 if calls else 3))
            self.assertEqual(args[:3], ("agent", "prompt", "sample-michael"))
            calls.append(args[-1])
            (self.root / ".squad/board-action.json").write_text(json.dumps(self.plan))

        def output(args, **kwargs):
            if args[0] == "git":
                return str(self.root)
            return "Board ready\nBOARD_READY_fixed\n"

        with patch.dict(os.environ, HERDR_ENV="1"), patch.object(start, "herdr", fake), patch.object(
            start.subprocess, "check_output", side_effect=output
        ), patch.object(start.secrets, "token_hex", return_value="fixed"):
            start.launch(self.brief, self.file, target)
            start.launch(self.brief, self.file, target)
        self.assertEqual(len(calls), 1)
        self.assertEqual(json.loads(target.read_text()), self.plan)
        self.assertTrue((self.root / "SAMPLE-Board.zip").is_file())

    def test_two_starts(self):
        agents, workspaces = [], []
        def fake(*args):
            if args[:2] == ("workspace", "list"):
                return dict(workspaces=workspaces)
            if args[:2] == ("agent", "list"):
                return dict(agents=agents)
            if args[:2] == ("workspace", "create"):
                workspaces.append(dict(workspace_id="w7", label="Test project"))
                return dict(workspace=workspaces[0], root_pane=dict(pane_id="p1"))
            if args[:2] == ("tab", "create"):
                return dict(root_pane=dict(pane_id="p" + str(len(agents) + 1)))
            self.assertEqual(args[:2], ("agent", "start"))
            self.assertEqual(args[args.index("--kind") + 1], "codex")
            agents.append(dict(name=args[2], agent="codex", cwd=str(self.root),
                               terminal_id=args[2], workspace_id="w7", pane_id=args[args.index("--pane") + 1]))
            return dict(agent=agents[-1])
        with patch.dict(os.environ, HERDR_ENV="1"), patch.object(start, "herdr", fake), patch.object(
            start.subprocess, "check_output", return_value=str(self.root)
        ):
            for _ in range(2):
                start.launch(self.brief, self.file, self.action)
            self.assertEqual((len(workspaces), len(agents)), (1, 5))
            agents[0]["cwd"] = "/other"
            with self.assertRaises(RuntimeError):
                start.launch(self.brief, self.file, self.action)
