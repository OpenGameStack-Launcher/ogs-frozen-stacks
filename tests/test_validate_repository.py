#!/usr/bin/env python3
"""Companion unittest suite for tests/validate_repository.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
VALIDATOR_SCRIPT = TESTS_DIR / "validate_repository.py"

if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import validate_repository  # noqa: E402


class TestValidateRepository(unittest.TestCase):
    """Covers validator unit self-tests, canonical repository.json, and CLI modes."""

    def test_builtin_self_tests_pass(self) -> None:
        results = validate_repository.run_self_tests()
        self.assertEqual(results.failed, 0, f"Self-tests failed: {results.failures}")
        self.assertGreater(results.passed, 0)

    def test_canonical_repository_json_passes_default_validation(self) -> None:
        repo_json = REPO_ROOT / "repository.json"
        results = validate_repository.validate_repository_file(repo_json, require_platform=False)
        self.assertEqual(results.failed, 0, f"repository.json validation failed: {results.failures}")
        self.assertGreater(results.passed, 0)

    def test_canonical_repository_json_passes_require_platform(self) -> None:
        repo_json = REPO_ROOT / "repository.json"
        results = validate_repository.validate_repository_file(repo_json, require_platform=True)
        self.assertEqual(results.failed, 0, f"repository.json validation failed: {results.failures}")
        self.assertGreater(results.passed, 0)
        catalog = json.loads(repo_json.read_text(encoding="utf-8"))
        tools = catalog["tools"]
        self.assertEqual(len(tools), 18)
        self.assertEqual(sum(1 for item in tools if item.get("platform") == "win64"), 11)
        self.assertEqual(sum(1 for item in tools if item.get("platform") == "linux-x86_64"), 7)

    def test_cli_default_exits_zero(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_SCRIPT)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("tests failed: 0", proc.stdout)

    def test_cli_require_platform_exits_zero_and_rejects_omitted_fixture(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_SCRIPT), "--require-platform"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("tests failed: 0", proc.stdout)

        with tempfile.TemporaryDirectory() as tmpdir:
            legacy_catalog = Path(tmpdir) / "legacy_repo.json"
            payload = validate_repository._sample_catalog([
                validate_repository._sample_tool(platform=None),
            ])
            legacy_catalog.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            fail_proc = subprocess.run(
                [sys.executable, str(VALIDATOR_SCRIPT), "--path", str(legacy_catalog), "--require-platform"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(fail_proc.returncode, 0)
            self.assertIn("missing required 'platform'", fail_proc.stdout)

    def test_cli_self_test_exits_zero(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_SCRIPT), "--self-test"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("tests failed: 0", proc.stdout)

    def test_cli_path_and_positional_path_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_catalog = Path(tmpdir) / "custom_repo.json"
            payload = validate_repository._sample_catalog([
                validate_repository._sample_tool(
                    tool_id="godot",
                    version="4.7.2",
                    category="Engine",
                    platform="linux-x86_64",
                    archive_name="godot-4.7.2-linux.tar.gz",
                    executable_path="Godot_v4.7.2-stable_linux.x86_64",
                )
            ])
            tmp_catalog.write_text(json.dumps(payload, indent=2), encoding="utf-8")

            flag_proc = subprocess.run(
                [sys.executable, str(VALIDATOR_SCRIPT), "--path", str(tmp_catalog), "--require-platform"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(flag_proc.returncode, 0, flag_proc.stdout + flag_proc.stderr)
            self.assertIn("tests failed: 0", flag_proc.stdout)

            pos_proc = subprocess.run(
                [sys.executable, str(VALIDATOR_SCRIPT), str(tmp_catalog), "--require-platform"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(pos_proc.returncode, 0, pos_proc.stdout + pos_proc.stderr)
            self.assertIn("tests failed: 0", pos_proc.stdout)

    def test_cli_missing_and_invalid_json_files_fail_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_file = Path(tmpdir) / "missing.json"
            missing_proc = subprocess.run(
                [sys.executable, str(VALIDATOR_SCRIPT), "--path", str(missing_file)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing_proc.returncode, 0)
            self.assertIn("tests failed: 1", missing_proc.stdout)

            bad_json = Path(tmpdir) / "broken.json"
            bad_json.write_text("{not valid json", encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(VALIDATOR_SCRIPT), "--path", str(bad_json)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)
            self.assertIn("Invalid JSON", bad_proc.stdout)


if __name__ == "__main__":
    unittest.main()
