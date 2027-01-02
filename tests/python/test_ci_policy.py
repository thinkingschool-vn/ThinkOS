"""Rules of .github/workflows for a private repository that pays for its minutes and must never publish by itself.

    python tests/run.py ci_policy      (no network)

ThinkOS is a fork: the upstream workflows pushed images, installers, mirrors and release commits to accounts that are not
ours. They were removed on 2026-12-31. This keeps them, and any workflow like them, from coming back unnoticed.

rust-binaries.yml (2027-01-01, docs/dev/rust/dot-6-dac-ta.md section 3) is the one exception, and a narrow one: run by
hand, it leaves the programs in a DRAFT release, which nobody can download until a person publishes it.
"""
from _paths import ROOT  # noqa: F401
import re
import sys
import unittest

import yaml

FOLDER = ROOT / ".github" / "workflows"
FILES = {p.name: p.read_text(encoding="utf-8") for p in sorted(FOLDER.iterdir())}
WORKFLOWS = {name: yaml.safe_load(text) for name, text in FILES.items()}
JOBS = WORKFLOWS["ci.yml"]["jobs"]
ON_PR = {"rust", "python-nhanh", "js"}
BY_HAND = {"python-day-du", "windows", "image"}
BINARIES = "rust-binaries.yml"


def commands(job):
    return "\n".join(step.get("run", "") for step in JOBS[job]["steps"])


class EveryWorkflow(unittest.TestCase):
    def test_these_are_the_only_workflows(self):
        self.assertEqual(list(FILES), ["ci.yml", BINARIES], "a new workflow needs a decision: extend this list on purpose")

    def test_the_token_can_only_read_code(self):
        writers = {}
        for name, workflow in WORKFLOWS.items():
            self.assertEqual(workflow["permissions"], {"contents": "read"}, name)
            for job, body in workflow["jobs"].items():
                if "permissions" in body:
                    writers[name, job] = body["permissions"]
        self.assertEqual(writers, {(BINARIES, "draft"): {"contents": "write"}})

    def test_no_secret_and_no_privileged_trigger(self):
        for name, text in FILES.items():
            if name == BINARIES:                    # its use of the token is checked in RustBinaries
                text = text.replace("GH_TOKEN: ${{ github.token }}", "", 2)
            for word in ("secrets.", "secrets[", "github.token", "pull_request_target", "workflow_run", "id-token"):
                self.assertNotIn(word, text, name)

    def test_nothing_is_published(self):
        for name, text in FILES.items():
            if name == BINARIES:                    # the draft, checked in RustBinaries
                text = text.replace('gh release create "$TAG" --draft ', "", 1)
            for word in ("docker push", "docker/", "gh release", "git push", "tools/image/", "tools/mirror/",
                         "tools/release.py", "publish-desktop", "git.javisos.com", "ghcr.io"):
                self.assertNotIn(word, text, name)

    def test_the_image_check_keeps_its_image_on_the_runner(self):
        self.assertIn("python3 tools/image_smoke.py --build ", commands("image"))
        script = (ROOT / "tools" / "image_smoke.py").read_text(encoding="utf-8")
        for word in ("push", "login", "--output", "registry"):
            self.assertNotIn(word, script)

    def test_every_action_is_pinned_to_a_commit_with_its_version(self):
        pinned = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+")
        for name, text in FILES.items():
            used = re.findall(r"\buses:\s*(.+?)\s*$", text, re.M)
            self.assertTrue(used, name)
            for line in used:
                self.assertRegex(line, f"^{pinned.pattern}$", name)

    def test_checkout_leaves_no_token_behind(self):
        for workflow in WORKFLOWS.values():
            for job, body in workflow["jobs"].items():
                for step in body["steps"]:
                    if step.get("uses", "").startswith("actions/checkout@"):
                        self.assertIs(step["with"]["persist-credentials"], False, job)

    def test_every_job_has_a_time_limit(self):
        for workflow in WORKFLOWS.values():
            for job, body in workflow["jobs"].items():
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


class RustBinaries(unittest.TestCase):
    """The workflow that builds thinkos-server for download."""
    FLOW = WORKFLOWS.get(BINARIES, {})
    JOBS = FLOW.get("jobs", {})

    def rows(self, job):
        return self.JOBS[job]["strategy"]["matrix"]["include"]

    def script(self, job):
        return "\n".join(step.get("run", "") for step in self.JOBS[job]["steps"])

    def test_only_a_person_starts_it(self):
        self.assertEqual(self.FLOW[True], {"workflow_dispatch": None})       # YAML reads the key `on` as true

    def test_the_five_platforms_are_built_and_tried_on_the_same_kind_of_machine(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import rust_prebuilt
        for job in ("build", "try"):
            self.assertEqual(sorted(row["platform"] for row in self.rows(job)), sorted(rust_prebuilt.PLATFORMS))
            for row in self.rows(job):
                self.assertEqual("thinkos-server-" + row["platform"] + row.get("suffix", ""),
                                 rust_prebuilt.file_name(row["platform"]))
                # A fixed version: the runner decides which systems the program starts on.
                self.assertRegex(row["runner"], r"^(windows|ubuntu|macos)-\d")
        machine = {job: {row["platform"]: row["runner"] for row in self.rows(job)} for job in ("build", "try")}
        self.assertEqual(machine["build"], machine["try"])

    def test_windows_brings_its_own_c_library(self):
        row = next(row for row in self.rows("build") if row["platform"] == "windows-x64")
        self.assertIn("target-feature=+crt-static", row["rustflags"])
        self.assertIn("vcruntime", self.script("build"))

    def test_a_program_is_tried_without_the_source_and_before_the_draft(self):
        self.assertFalse([s for s in self.JOBS["try"]["steps"] if "checkout" in s.get("uses", "")])
        self.assertIn('[ "$said" = "thinkos-server $ID" ]', self.script("try"))
        self.assertIn("try", self.JOBS["draft"]["needs"])
        self.assertIn("build", self.JOBS["try"]["needs"])

    def test_the_build_is_from_the_locked_source_without_a_cache(self):
        self.assertIn("cargo build --release --locked -p thinkos-server", self.script("build"))
        self.assertNotIn("cache", "".join(s.get("uses", "") for j in self.JOBS.values() for s in j["steps"]))

    def test_only_a_commit_of_main_is_built(self):
        checkout, step = self.JOBS["build-id"]["steps"][:2]
        self.assertEqual(checkout["with"]["fetch-depth"], 0)                 # with origin/main
        self.assertIn('git merge-base --is-ancestor "$GITHUB_SHA" origin/main', step["run"])
        self.assertIn("exit 1", step["run"])
        for job in set(self.JOBS) - {"build-id"}:
            self.assertIn("build-id", self.JOBS[job]["needs"], job)

    def test_there_is_one_draft_for_one_id(self):
        # One run at a time, whatever it was started from, and the list of releases is read before the draft is made.
        self.assertEqual(self.FLOW["concurrency"]["group"], "rust-binaries")
        script = self.script("draft")
        self.assertIn('grep -Fxq "$TAG"', script)
        self.assertLess(script.index('gh api --paginate "repos/$GITHUB_REPOSITORY/releases"'), script.index("gh release create"))

    def test_it_ends_in_a_draft_and_only_that_job_has_the_token(self):
        self.assertEqual(FILES[BINARIES].count("gh release"), 1)
        self.assertEqual(FILES[BINARIES].count("github.token"), 2)            # the list of releases, and the draft
        self.assertEqual(sum("GH_TOKEN" in step.get("env", {}) for step in self.JOBS["draft"]["steps"]), 2)
        self.assertIn('gh release create "$TAG" --draft ', self.script("draft"))
        self.assertIn("rust_prebuilt.py", self.script("draft"))

    def test_nothing_from_outside_is_pasted_into_a_script(self):
        for job in self.JOBS:
            self.assertNotIn("${{", self.script(job), job)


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
