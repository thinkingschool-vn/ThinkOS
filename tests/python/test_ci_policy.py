"""Rules of .github/workflows for a private repository that pays for its minutes and must never publish by itself.

    python tests/run.py ci_policy      (no network)

ThinkOS is a fork: the upstream workflows pushed images, installers, mirrors and release commits to accounts that are not
ours. They were removed on 2026-12-31. This keeps them, and any workflow like them, from coming back unnoticed.
"""
from _paths import ROOT  # noqa: F401
import re
import unittest

import yaml

FOLDER = ROOT / ".github" / "workflows"
FILES = {p.name: p.read_text(encoding="utf-8") for p in sorted(FOLDER.iterdir())}
WORKFLOWS = {name: yaml.safe_load(text) for name, text in FILES.items()}
JOBS = WORKFLOWS["ci.yml"]["jobs"]
ON_PR = {"rust", "python-nhanh", "js"}
BY_HAND = {"python-day-du", "windows"}


def commands(job):
    return "\n".join(step.get("run", "") for step in JOBS[job]["steps"])


class EveryWorkflow(unittest.TestCase):
    def test_ci_is_the_only_workflow(self):
        self.assertEqual(list(FILES), ["ci.yml"], "a new workflow needs a decision: extend this list on purpose")

    def test_the_token_can_only_read_code(self):
        for name, workflow in WORKFLOWS.items():
            self.assertEqual(workflow["permissions"], {"contents": "read"}, name)
            for job, body in workflow["jobs"].items():
                self.assertNotIn("permissions", body, job)

    def test_no_secret_and_no_privileged_trigger(self):
        for name, text in FILES.items():
            for word in ("secrets.", "secrets[", "github.token", "pull_request_target", "workflow_run", "id-token"):
                self.assertNotIn(word, text, name)

    def test_nothing_is_published(self):
        for name, text in FILES.items():
            for word in ("docker push", "docker/", "gh release", "git push", "tools/image/", "tools/mirror/",
                         "tools/release.py", "publish-desktop", "git.javisos.com", "ghcr.io"):
                self.assertNotIn(word, text, name)

    def test_every_action_is_pinned_to_a_commit_with_its_version(self):
        pinned = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+")
        for name, text in FILES.items():
            used = re.findall(r"\buses:\s*(.+?)\s*$", text, re.M)
            self.assertTrue(used, name)
            for line in used:
                self.assertRegex(line, f"^{pinned.pattern}$", name)

    def test_checkout_leaves_no_token_behind(self):
        for job, body in JOBS.items():
            for step in body["steps"]:
                if step.get("uses", "").startswith("actions/checkout@"):
                    self.assertIs(step["with"]["persist-credentials"], False, job)

    def test_every_job_has_a_time_limit(self):
        for job, body in JOBS.items():
            self.assertLessEqual(body["timeout-minutes"], 60, job)

    def test_an_older_run_of_the_same_pr_is_cancelled(self):
        concurrency = WORKFLOWS["ci.yml"]["concurrency"]
        self.assertIs(concurrency["cancel-in-progress"], True)
        self.assertIn("github.event.pull_request.number", concurrency["group"])

    def test_no_long_dashes(self):
        for path in sorted((ROOT / ".github").rglob("*")):
            if path.is_file():
                self.assertNotRegex(path.read_text(encoding="utf-8"), "[\u2013\u2014]", path.name)


class PullRequestJobs(unittest.TestCase):
    def test_which_job_runs_when(self):
        self.assertEqual(set(JOBS), ON_PR | BY_HAND | {"quet-khoa"})
        for job in ON_PR:
            self.assertNotIn("if", JOBS[job], job)
        for job in BY_HAND:
            self.assertEqual(JOBS[job]["if"], "${{ github.event_name == 'workflow_dispatch' }}", job)
        self.assertEqual(JOBS["quet-khoa"]["if"], "${{ github.event_name == 'pull_request' }}")

    def test_no_step_may_fail_quietly(self):
        for job, body in JOBS.items():
            for item in [body, *body["steps"]]:
                self.assertNotIn("continue-on-error", item, job)

    def test_rust_job(self):
        run = commands("rust")
        for command in ("cargo fmt --all --check", "--locked -- -D warnings", "cargo test --workspace --locked"):
            self.assertIn(command, run)
        # The same black-box suite as for Python alone, against the Rust server in front of it.
        self.assertIn("THINKOS_CONTRACT_SERVER_CMD", run)
        self.assertIn("pytest -q tests/contract", run)

    def test_quick_python_job(self):
        run = commands("python-nhanh")
        for command in ("compileall -q server system/plugins", "import main", "pytest -q tests/contract"):
            self.assertIn(command, run)

    def test_secret_scan_covers_the_commits_of_the_pr_with_a_checked_download(self):
        run = commands("quet-khoa")
        self.assertIn("sha256sum --check", run)
        self.assertIn('--log-opts="$BASE..$HEAD"', run)
        self.assertIn("--redact", run)
        checkout = JOBS["quet-khoa"]["steps"][0]["with"]
        self.assertEqual(checkout["ref"], "${{ github.event.pull_request.head.sha }}")
        self.assertEqual(checkout["fetch-depth"], 0)


class FullPythonSuite(unittest.TestCase):
    def test_every_shard_runs_and_the_count_matches(self):
        job = JOBS["python-day-du"]
        shards = job["strategy"]["matrix"]["shard"]
        self.assertEqual(shards, list(range(1, len(shards) + 1)))
        self.assertIs(job["strategy"]["fail-fast"], False)
        self.assertIn("--shard ${{ matrix.shard }}/%d " % len(shards), commands("python-day-du"))
        self.assertIn("/%d)" % len(shards), job["name"])

    def test_it_has_the_history_the_rollback_tests_need(self):
        self.assertEqual(JOBS["python-day-du"]["steps"][0]["with"]["fetch-depth"], 0)


if __name__ == "__main__":
    unittest.main()
