#!/usr/bin/env python3
"""Offline unit test suite for scripts/stage_linux_release.py."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import stage_linux_release  # noqa: E402
import validate_repository  # noqa: E402


def _make_sample_tar(
    archive_path: Path,
    compression: str,
    entries: list[tuple[str, bytes | None, str | None, int]],
) -> None:
    """
    Creates a .tar.gz or .tar.xz fixture.
    Each entry tuple is (name, file_bytes_or_None, symlink_target_or_None, mode).
    """
    mode_str = f"w:{compression}"
    with tarfile.open(archive_path, mode_str) as tf:
        for name, data, symlink_target, unix_mode in entries:
            info = tarfile.TarInfo(name=name)
            info.mode = unix_mode
            if symlink_target is not None:
                info.type = tarfile.SYMTYPE
                info.linkname = symlink_target
                tf.addfile(info)
            elif data is None:
                info.type = tarfile.DIRTYPE
                tf.addfile(info)
            else:
                info.type = tarfile.REGTYPE
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))


class TestStageLinuxRelease(unittest.TestCase):
    """Tests staging helpers, archive smoke checks, catalog merging, and release publishing."""

    def test_compute_sha256_and_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sample = Path(tmpdir) / "sample.bin"
            payload = b"open-game-stack-portable-payload"
            sample.write_bytes(payload)

            digest, size = stage_linux_release.compute_sha256_and_size(sample)
            self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
            self.assertEqual(size, len(payload))

            empty = Path(tmpdir) / "empty.bin"
            empty.write_bytes(b"")
            with self.assertRaises(stage_linux_release.StagingError):
                stage_linux_release.compute_sha256_and_size(empty)

    def test_compute_common_root_prefix(self) -> None:
        self.assertEqual(
            stage_linux_release.compute_common_root_prefix(
                ["blender-5.2.0-linux-x64/", "blender-5.2.0-linux-x64/blender"]
            ),
            "blender-5.2.0-linux-x64/",
        )
        self.assertEqual(
            stage_linux_release.compute_common_root_prefix(
                ["bin/git", "libexec/git-core/git"]
            ),
            "",
        )
        self.assertEqual(
            stage_linux_release.compute_common_root_prefix(
                ["README.md", "bin/git"]
            ),
            "",
        )
        self.assertEqual(stage_linux_release.compute_common_root_prefix([]), "")

    def test_smoke_check_zip_strips_wrapper_and_rejects_bad_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            zip_path = tmp / "godot.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("Godot_v4.7.2-stable_linux.x86_64/Godot_v4.7.2-stable_linux.x86_64", b"ELF")

            res = stage_linux_release.smoke_check_zip(
                zip_path,
                "Godot_v4.7.2-stable_linux.x86_64",
                tmp / "scratch_ok",
            )
            self.assertEqual(res["format"], "zip")
            self.assertEqual(res["root_prefix"], "Godot_v4.7.2-stable_linux.x86_64/")
            self.assertEqual(res["executable_verified"], "Godot_v4.7.2-stable_linux.x86_64")

            with self.assertRaises(stage_linux_release.StagingError):
                stage_linux_release.smoke_check_zip(zip_path, "missing_bin", tmp / "scratch_missing")

            bad_zip = tmp / "traversal.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../evil", b"bad")
            with self.assertRaises(stage_linux_release.StagingError):
                stage_linux_release.smoke_check_zip(bad_zip, "evil", tmp / "scratch_bad")

    def test_smoke_check_tar_gz_and_tar_xz_with_wrapper_and_root_dot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)

            # .tar.xz with single top-level wrapper folder (Blender style)
            tar_xz = tmp / "blender.tar.xz"
            _make_sample_tar(
                tar_xz,
                "xz",
                [
                    ("blender-5.2.0-linux-x64", None, None, 0o755),
                    ("blender-5.2.0-linux-x64/blender", b"#!/bin/sh\n", None, 0o755),
                ],
            )
            xz_res = stage_linux_release.smoke_check_tar(tar_xz, "blender", tmp / "scratch_xz")
            self.assertEqual(xz_res["format"], "tar.xz")
            self.assertEqual(xz_res["strip_components"], 1)
            self.assertEqual(xz_res["executable_verified"], "blender")

            # .tar.gz with leading './' and multiple top-level folders (dugite-native/VSCodium style)
            tar_gz = tmp / "git.tar.gz"
            _make_sample_tar(
                tar_gz,
                "gz",
                [
                    ("./", None, None, 0o755),
                    ("./bin", None, None, 0o755),
                    ("./bin/git", b"ELF", None, 0o755),
                    ("./libexec", None, None, 0o755),
                    ("./libexec/git-core", b"ELF", None, 0o755),
                ],
            )
            gz_res = stage_linux_release.smoke_check_tar(tar_gz, "bin/git", tmp / "scratch_gz")
            self.assertEqual(gz_res["format"], "tar.gz")
            self.assertEqual(gz_res["strip_components"], 0)
            self.assertEqual(gz_res["executable_verified"], "bin/git")

    def test_inspect_tar_archive_symlink_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)

            safe_tar = tmp / "safe_sym.tar.gz"
            _make_sample_tar(
                safe_tar,
                "gz",
                [
                    ("vscodium/codium", b"ELF", None, 0o755),
                    ("vscodium/bin", None, None, 0o755),
                    ("vscodium/bin/codium", None, "../codium", 0o777),
                ],
            )
            info = stage_linux_release.inspect_tar_archive(safe_tar)
            self.assertEqual(info["root_prefix"], "vscodium/")
            self.assertEqual(info["strip_components"], 1)

            escaping_tar = tmp / "escape_sym.tar.gz"
            _make_sample_tar(
                escaping_tar,
                "gz",
                [
                    ("vscodium/bin", None, None, 0o755),
                    ("vscodium/bin/evil", None, "../../etc/passwd", 0o777),
                ],
            )
            with self.assertRaises(stage_linux_release.StagingError):
                stage_linux_release.inspect_tar_archive(escaping_tar)

            traversal_tar = tmp / "traversal.tar.gz"
            _make_sample_tar(
                traversal_tar,
                "gz",
                [("foo/../../outside", b"x", None, 0o644)],
            )
            with self.assertRaises(stage_linux_release.StagingError):
                stage_linux_release.inspect_tar_archive(traversal_tar)

    def test_smoke_check_appimage_with_mocked_extract(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            appimage = tmp / "krita-5.3.3-linux-x86_64.AppImage"
            appimage.write_bytes(b"fake-appimage-binary")

            def fake_extract_runner(cmd: list[str], cwd: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
                self.assertEqual(cmd[1], "--appimage-extract")
                sq = Path(cwd) / "squashfs-root"
                sq.mkdir(parents=True, exist_ok=True)
                apprun = sq / "AppRun"
                apprun.write_text("#!/bin/sh\n", encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            res = stage_linux_release.smoke_check_appimage(
                appimage,
                "AppRun",
                tmp / "scratch_app",
                command_runner=fake_extract_runner,
            )
            self.assertEqual(res["format"], "AppImage")
            self.assertEqual(res["executable_verified"], "AppRun")

            def failing_runner(cmd: list[str], cwd: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="extract error")

            with self.assertRaises(stage_linux_release.StagingError):
                stage_linux_release.smoke_check_appimage(
                    appimage,
                    "AppRun",
                    tmp / "scratch_app_fail",
                    command_runner=failing_runner,
                )

    def test_download_with_fallbacks_uses_fallback_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            dst = Path(tmpdir) / "krita.AppImage"
            attempts: list[str] = []

            def fake_urlopen(req: object, timeout: int = 120) -> io.BytesIO:
                url = getattr(req, "full_url", str(req))
                attempts.append(url)
                if "primary" in url:
                    raise urllib.error.URLError("mirror unavailable")
                return io.BytesIO(b"krita-appimage-bytes")

            used = stage_linux_release.download_with_fallbacks(
                ("https://example.org/primary", "https://example.org/fallback"),
                dst,
                retries=2,
                urlopen_func=fake_urlopen,
            )
            self.assertEqual(used, "https://example.org/fallback")
            self.assertEqual(dst.read_bytes(), b"krita-appimage-bytes")
            self.assertEqual(len(attempts), 3)

    def test_merge_catalog_entries_and_cli_merge_mode(self) -> None:
        base_catalog = json.loads((REPO_ROOT / "repository.json").read_text(encoding="utf-8"))
        mock_linux_entries = [
            stage_linux_release.build_tool_entry(
                spec=spec,
                release_tag="v4.0",
                sha256="a" * 64,
                size_bytes=1024 + idx,
            )
            for idx, spec in enumerate(stage_linux_release.LINUX_TOOL_SPECS)
        ]

        merged = stage_linux_release.merge_catalog_entries(base_catalog, mock_linux_entries)
        tools = merged["tools"]
        self.assertEqual(len(tools), 18)

        git_win = [t for t in tools if t["id"] == "git" and t["platform"] == "win64"][0]
        self.assertEqual(git_win["version"], "2.56.0")
        self.assertIn("/releases/download/v3.0/git-2.56.0.4-win64.zip", git_win["archive_url"])
        self.assertEqual(git_win["sha256"], "359d6c99ff158e510f15c9378d740cbd4a2723695206f45a86c8adc596a35531")
        self.assertEqual(git_win["size_bytes"], 156695669)

        val_res = validate_repository.validate_catalog_data(merged, require_platform=True)
        self.assertEqual(val_res.failed, 0, f"Validation failures: {val_res.failures}")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            entries_file = tmp / "linux_entries.json"
            catalog_out = tmp / "merged_repository.json"
            stage_linux_release.write_json_lf(entries_file, mock_linux_entries)
            exit_code = stage_linux_release.main(
                [
                    "--merge-entries-file",
                    str(entries_file),
                    "--catalog-in",
                    str(REPO_ROOT / "repository.json"),
                    "--catalog-out",
                    str(catalog_out),
                ]
            )
            self.assertEqual(exit_code, 0)
            raw_bytes = catalog_out.read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes)

    def test_build_release_notes_and_publish_idempotency(self) -> None:
        records = [
            {
                **stage_linux_release.build_tool_entry(
                    spec=spec,
                    release_tag="v4.0",
                    sha256="b" * 64,
                    size_bytes=2048,
                ),
                "asset_name": spec.asset_name,
            }
            for spec in stage_linux_release.LINUX_TOOL_SPECS
        ]
        notes = stage_linux_release.build_release_notes("v4.0", records)
        self.assertIn("| Tool | Version | Category | Archive | Executable Path | Size (Bytes) | SHA-256 |", notes)
        self.assertIn("`godot-4.7.2-linux-x86_64.zip`", notes)
        self.assertNotIn("\u2014", notes)
        self.assertNotIn("\u2013", notes)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            notes_file = tmp / "notes.md"
            asset = tmp / "godot-4.7.2-linux-x86_64.zip"
            notes_file.write_text(notes, encoding="utf-8")
            asset.write_bytes(b"zip")

            calls_create: list[list[str]] = []

            def runner_create(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                calls_create.append(cmd)
                if cmd[:3] == ["gh", "release", "view"]:
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="release not found")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            stage_linux_release.publish_github_release(
                "OpenGameStack-Launcher/ogs-frozen-stacks",
                "v4.0",
                [asset],
                notes_file,
                command_runner=runner_create,
            )
            self.assertEqual(calls_create[1][:3], ["gh", "release", "create"])

            calls_update: list[list[str]] = []

            def runner_update(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                calls_update.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            stage_linux_release.publish_github_release(
                "OpenGameStack-Launcher/ogs-frozen-stacks",
                "v4.0",
                [asset],
                notes_file,
                command_runner=runner_update,
            )
            self.assertEqual(calls_update[1][:3], ["gh", "release", "upload"])
            self.assertIn("--clobber", calls_update[1])
            self.assertEqual(calls_update[2][:3], ["gh", "release", "edit"])


if __name__ == "__main__":
    unittest.main()
