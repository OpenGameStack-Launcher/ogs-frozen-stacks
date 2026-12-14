#!/usr/bin/env python3
"""
Zero-dependency Linux release staging and packaging script for ogs-frozen-stacks.

Downloads official upstream Linux x86_64 portable tool bundles, verifies archive
integrity and OGS ToolExtractor-compatible layout via isolated extraction smoke
checks, computes exact SHA-256 digests and byte sizes, creates or updates a
tagged GitHub Release via `gh`, and builds/merges Dual-OS repository.json entries.

Uses the Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import posixpath
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "repository.json"
DEFAULT_REPO_SLUG = "OpenGameStack-Launcher/ogs-frozen-stacks"
DEFAULT_RELEASE_TAG = "v4.0"
USER_AGENT = "ogs-frozen-stacks-packager/1.0 (+https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks)"

TOOL_ENTRY_KEY_ORDER: tuple[str, ...] = (
    "id",
    "version",
    "platform",
    "category",
    "info_url",
    "archive_url",
    "sha256",
    "size_bytes",
    "executable_path",
)


@dataclass(frozen=True)
class LinuxToolSpec:
    """Declarative specification for one upstream Linux x86_64 frozen tool."""

    tool_id: str
    version: str
    category: str
    info_url: str
    asset_name: str
    executable_path: str
    upstream_urls: tuple[str, ...]
    platform: str = "linux-x86_64"


LINUX_TOOL_SPECS: tuple[LinuxToolSpec, ...] = (
    LinuxToolSpec(
        tool_id="audacity",
        version="3.7.8",
        category="Audio",
        info_url="https://www.audacityteam.org/blog/audacity-3-7/",
        asset_name="audacity-3.7.8-linux-x86_64.AppImage",
        executable_path="AppRun",
        upstream_urls=(
            "https://github.com/audacity/audacity/releases/download/Audacity-3.7.8/audacity-linux-3.7.8-x64-22.04.AppImage",
        ),
    ),
    LinuxToolSpec(
        tool_id="blender",
        version="5.2",
        category="3D",
        info_url="https://www.blender.org/download/releases/5-2/",
        asset_name="blender-5.2-linux-x86_64.tar.xz",
        executable_path="blender",
        upstream_urls=(
            "https://download.blender.org/release/Blender5.2/blender-5.2.0-linux-x64.tar.xz",
        ),
    ),
    LinuxToolSpec(
        tool_id="gimp",
        version="3.2.4",
        category="2D",
        info_url="https://www.gimp.org/news/2026/04/19/gimp-3.2.4-released/",
        asset_name="gimp-3.2.4-linux-x86_64.AppImage",
        executable_path="AppRun",
        upstream_urls=(
            "https://download.gimp.org/gimp/v3.2/linux/GIMP-3.2.4-x86_64.AppImage",
        ),
    ),
    LinuxToolSpec(
        tool_id="git",
        version="2.56.0",
        category="Code",
        info_url="https://github.com/desktop/dugite-native/releases/tag/v2.56.0-2",
        asset_name="git-2.56.0-linux-x86_64.tar.gz",
        executable_path="bin/git",
        upstream_urls=(
            "https://github.com/desktop/dugite-native/releases/download/v2.56.0-2/dugite-native-v2.56.0-a44aeca-ubuntu-x64.tar.gz",
        ),
    ),
    LinuxToolSpec(
        tool_id="godot",
        version="4.7.2",
        category="Engine",
        info_url="https://godotengine.org/releases/4.7/",
        asset_name="godot-4.7.2-linux-x86_64.zip",
        executable_path="Godot_v4.7.2-stable_linux.x86_64",
        upstream_urls=(
            "https://github.com/godotengine/godot/releases/download/4.7.2-stable/Godot_v4.7.2-stable_linux.x86_64.zip",
        ),
    ),
    LinuxToolSpec(
        tool_id="krita",
        version="5.3.3",
        category="2D",
        info_url="https://krita.org/en/posts/2026/krita-5.3.3-released/",
        asset_name="krita-5.3.3-linux-x86_64.AppImage",
        executable_path="AppRun",
        upstream_urls=(
            "https://download.kde.org/stable/krita/5.3.3/krita-5.3.3-x86_64.AppImage",
            "https://download.kde.org/Attic/krita/5.3.3/krita-5.3.3-x86_64.AppImage",
        ),
    ),
    LinuxToolSpec(
        tool_id="vscodium",
        version="1.143.17232",
        category="Code",
        info_url="https://github.com/VSCodium/vscodium/releases/tag/1.143.17232",
        asset_name="vscodium-1.143.17232-linux-x86_64.tar.gz",
        executable_path="bin/codium",
        upstream_urls=(
            "https://github.com/VSCodium/vscodium/releases/download/1.143.17232/VSCodium-linux-x64-1.143.17232.tar.gz",
        ),
    ),
)


class StagingError(RuntimeError):
    """Raised when downloading, validating, extracting, or publishing a tool fails."""


def detect_archive_format(path_or_name: str | Path) -> str:
    """Detects supported archive format matching OGS ToolExtractor conventions."""
    lower_name = str(path_or_name).strip().lower()
    if lower_name.endswith(".tar.gz"):
        return "tar.gz"
    if lower_name.endswith(".tar.xz"):
        return "tar.xz"
    if lower_name.endswith(".tgz"):
        return "tgz"
    if lower_name.endswith(".appimage"):
        return "AppImage"
    if lower_name.endswith(".zip"):
        return "zip"
    raise StagingError(f"Unsupported archive format for {path_or_name!r}")


def compute_sha256_and_size(file_path: Path, chunk_size: int = 1024 * 1024) -> tuple[str, int]:
    """Computes lowercase SHA-256 hex digest and exact byte size of file_path."""
    if not file_path.is_file():
        raise StagingError(f"Cannot hash missing file: {file_path}")
    hasher = hashlib.sha256()
    total_bytes = 0
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
            total_bytes += len(chunk)
    if total_bytes <= 0:
        raise StagingError(f"Staged archive is empty (0 bytes): {file_path}")
    return hasher.hexdigest().lower(), total_bytes


def compute_common_root_prefix(paths: list[str]) -> str:
    """
    Computes a single common top-level directory prefix ending with '/'.
    Mirrors OGS Launcher ToolExtractor._compute_common_root_prefix().
    """
    if not paths:
        return ""
    candidate = ""
    saw_root_file = False
    for raw in paths:
        clean = str(raw)
        if not clean:
            continue
        if clean.endswith("/"):
            trimmed_dir = clean.rstrip("/")
            if not trimmed_dir:
                continue
            slash_idx = trimmed_dir.find("/")
            dir_first = (trimmed_dir + "/") if slash_idx == -1 else trimmed_dir[: slash_idx + 1]
            if candidate == "":
                candidate = dir_first
            elif candidate != dir_first:
                return ""
            continue
        if "/" not in clean:
            saw_root_file = True
            break
        first = clean[: clean.find("/") + 1]
        if candidate == "":
            candidate = first
        elif candidate != first:
            return ""
    if saw_root_file:
        return ""
    return candidate


def _is_safe_archive_rel_path(path_text: str) -> bool:
    """Rejects empty, absolute, drive-letter, or '..' traversal paths."""
    if not path_text:
        return False
    if path_text.startswith("/") or path_text.startswith("\\") or ":" in path_text:
        return False
    slash_path = path_text.replace("\\", "/")
    return ".." not in slash_path.split("/")


def _is_within_root(target: Path, root: Path) -> bool:
    """Returns True when target path resides inside or equals resolved root."""
    try:
        resolved_root = root.resolve()
        resolved_target = target.resolve()
        return resolved_target == resolved_root or resolved_target.is_relative_to(resolved_root)
    except OSError:
        return False


def _validate_resolved_executable(root_dir: Path, executable_path: str, require_exec_bit: bool) -> Path:
    """Verifies executable_path exists safely inside root_dir and is a runnable file."""
    if not _is_safe_archive_rel_path(executable_path) or executable_path.endswith("/"):
        raise StagingError(f"Unsafe executable_path declaration: {executable_path!r}")
    candidate = root_dir.joinpath(*executable_path.split("/"))
    if not candidate.exists() and not candidate.is_symlink():
        top_entries = sorted(p.name for p in root_dir.iterdir())[:20]
        bin_entries = []
        bin_dir = root_dir / "bin"
        if bin_dir.is_dir():
            bin_entries = sorted(p.name for p in bin_dir.iterdir())[:20]
        raise StagingError(
            f"Executable '{executable_path}' not found in extracted layout under {root_dir}. "
            f"Top entries={top_entries}, bin/={bin_entries}"
        )
    resolved_root = root_dir.resolve()
    resolved_candidate = candidate.resolve()
    if not resolved_candidate.is_relative_to(resolved_root) or resolved_candidate == resolved_root:
        raise StagingError(
            f"Executable '{executable_path}' resolves outside extracted root: {resolved_candidate}"
        )
    if not resolved_candidate.is_file():
        raise StagingError(
            f"Executable '{executable_path}' is not a regular file: {resolved_candidate}"
        )
    if require_exec_bit and os.name == "posix":
        mode = resolved_candidate.stat().st_mode
        if not (mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)):
            raise StagingError(
                f"Executable '{executable_path}' lacks Unix executable permission bits (mode={oct(mode)})"
            )
    return resolved_candidate


def smoke_check_zip(archive_path: Path, executable_path: str, scratch_dir: Path) -> dict[str, Any]:
    """Extracts a .zip archive with common root stripping and verifies executable_path."""
    extract_root = scratch_dir / "zip_extract"
    extract_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        infos = zf.infolist()
        if not infos:
            raise StagingError(f"Zip archive is empty: {archive_path}")
        normalized_names = [info.filename.replace("\\", "/") for info in infos]
        for raw_name in normalized_names:
            if not _is_safe_archive_rel_path(raw_name):
                raise StagingError(f"Unsafe path in zip archive: {raw_name!r}")
        root_prefix = compute_common_root_prefix(normalized_names)
        file_count = 0
        for info, raw_name in zip(infos, normalized_names):
            relative = raw_name
            if root_prefix and relative.startswith(root_prefix):
                relative = relative[len(root_prefix) :]
            if not relative:
                continue
            target = extract_root.joinpath(*[p for p in relative.split("/") if p])
            if not _is_within_root(target, extract_root):
                raise StagingError(f"Zip entry escapes target directory: {raw_name!r}")
            if info.is_dir() or relative.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            file_count += 1

    # ToolExtractor restores 0755 permissions on Linux after ZIPReader extraction.
    resolved_exe = _validate_resolved_executable(extract_root, executable_path, require_exec_bit=False)
    return {
        "format": "zip",
        "root_prefix": root_prefix,
        "strip_components": 1 if root_prefix else 0,
        "file_count": file_count,
        "executable_verified": str(resolved_exe.relative_to(extract_root.resolve()).as_posix()),
    }


def _strip_leading_dot_slashes(slash_path: str) -> tuple[str, int]:
    """Normalizes leading './' prefixes and returns (normalized_path, dot_prefix_count)."""
    if slash_path in (".", "./"):
        return "", 1
    dots = 0
    norm = slash_path
    while norm.startswith("./"):
        norm = norm[2:]
        dots += 1
    if norm in ("", "."):
        norm = ""
    return norm, dots


def _is_tar_symlink_safe(rel_link_dir: str, link_target: str) -> bool:
    """Checks that a tar symlink target stays inside the extracted root."""
    if not link_target or not link_target.strip():
        return False
    if ":" in link_target or link_target.startswith("\\"):
        return False
    clean_target = link_target.replace("\\", "/")
    if clean_target.startswith("/"):
        return False
    joined = posixpath.normpath(posixpath.join(rel_link_dir or ".", clean_target))
    return joined != ".." and not joined.startswith("../")


def _is_tar_hardlink_safe(link_target: str, root_prefix: str, strip_components: int) -> bool:
    """Checks that a tar hardlink target stays inside the extracted root."""
    if not link_target or not link_target.strip():
        return False
    if link_target.startswith("/") or link_target.startswith("\\") or ":" in link_target:
        return False
    slash_target = link_target.replace("\\", "/")
    if ".." in slash_target.split("/"):
        return False
    norm_target, _ = _strip_leading_dot_slashes(slash_target)
    if not norm_target:
        return False
    if strip_components > 0 and root_prefix:
        if not norm_target.startswith(root_prefix):
            return False
        norm_target = norm_target[len(root_prefix) :]
        if not norm_target:
            return False
    return True


def inspect_tar_archive(archive_path: Path) -> dict[str, Any]:
    """
    Inspects a .tar.gz, .tgz, or .tar.xz archive using ToolExtractor's safety
    and single-top-level-directory stripping rules.
    """
    entries: list[dict[str, Any]] = []
    non_root_paths: list[str] = []

    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            raw_path = member.name
            if not raw_path:
                raise StagingError("Empty path in tar archive")
            if raw_path.startswith("/") or raw_path.startswith("\\"):
                raise StagingError(f"Absolute path disallowed in tar archive: {raw_path!r}")
            if ":" in raw_path:
                raise StagingError(f"Drive colon disallowed in tar archive path: {raw_path!r}")
            slash_path = raw_path.replace("\\", "/")
            if ".." in slash_path.split("/"):
                raise StagingError(f"Path traversal '..' disallowed in tar archive: {raw_path!r}")

            if member.isreg():
                entry_type = "-"
            elif member.isdir():
                entry_type = "d"
            elif member.issym():
                entry_type = "l"
            elif member.islnk():
                entry_type = "h"
            else:
                raise StagingError(f"Disallowed tar entry type ({member.type!r}) for {raw_path!r}")

            norm_path, dot_count = _strip_leading_dot_slashes(slash_path)
            if entry_type == "d" and norm_path and not norm_path.endswith("/"):
                norm_path += "/"
            elif entry_type == "l" and norm_path.endswith("/"):
                norm_path = norm_path.rstrip("/")

            entries.append(
                {
                    "type": entry_type,
                    "raw_path": raw_path,
                    "norm_path": norm_path,
                    "dot_prefix_count": dot_count,
                    "link_target": member.linkname,
                }
            )
            if norm_path:
                non_root_paths.append(norm_path)

    if not entries or not non_root_paths:
        raise StagingError(f"Tar archive contains no extractable entries: {archive_path}")

    root_prefix = compute_common_root_prefix(non_root_paths)
    strip_components = 0
    if root_prefix:
        dot_counts = {
            e["dot_prefix_count"] for e in entries if e["norm_path"]
        }
        if len(dot_counts) == 1:
            strip_components = next(iter(dot_counts)) + 1
        else:
            root_prefix = ""

    file_count = 0
    for entry in entries:
        norm_path = entry["norm_path"]
        entry_type = entry["type"]
        link_target = entry["link_target"]
        if not norm_path:
            if entry_type in ("l", "h"):
                raise StagingError("Tar link cannot target archive root")
            continue

        rel_path = norm_path
        if strip_components > 0 and root_prefix and rel_path.startswith(root_prefix):
            rel_path = rel_path[len(root_prefix) :]
        if not rel_path or rel_path == "/":
            if entry_type in ("l", "h"):
                raise StagingError("Tar link cannot replace target root directory")
            continue

        if entry_type == "l":
            link_dir = posixpath.dirname(rel_path.rstrip("/"))
            if not _is_tar_symlink_safe(link_dir, link_target):
                raise StagingError(f"Tar symlink escapes target directory: {rel_path} -> {link_target}")
        elif entry_type == "h":
            if not _is_tar_hardlink_safe(link_target, root_prefix, strip_components):
                raise StagingError(f"Tar hardlink escapes target directory: {rel_path} -> {link_target}")

        if entry_type != "d":
            file_count += 1

    return {
        "root_prefix": root_prefix,
        "strip_components": strip_components,
        "file_count": file_count,
        "entries": entries,
    }


def _extract_tar_with_system_tar(archive_path: Path, extract_root: Path, strip_components: int) -> None:
    """Extracts a tarball on Linux using /bin/tar (matching ToolExtractor)."""
    tar_bin = "/bin/tar" if Path("/bin/tar").exists() else (shutil.which("tar") or "tar")
    cmd = [tar_bin, "-xf", str(archive_path), "-C", str(extract_root), "--no-same-owner"]
    if strip_components > 0:
        cmd.append(f"--strip-components={strip_components}")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise StagingError(
            f"tar extraction failed (exit={proc.returncode}) for {archive_path}: "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )


def _extract_tar_with_python(archive_path: Path, extract_root: Path, root_prefix: str, strip_components: int) -> None:
    """Fallback tarball extraction using stdlib tarfile (used on Windows/offline unit tests)."""
    with tarfile.open(archive_path, "r:*") as tf:
        for member in tf.getmembers():
            slash_path = member.name.replace("\\", "/")
            norm_path, _ = _strip_leading_dot_slashes(slash_path)
            if member.isdir() and norm_path and not norm_path.endswith("/"):
                norm_path += "/"
            if not norm_path:
                continue
            rel_path = norm_path
            if strip_components > 0 and root_prefix and rel_path.startswith(root_prefix):
                rel_path = rel_path[len(root_prefix) :]
            if not rel_path or rel_path == "/":
                continue
            parts = [p for p in rel_path.split("/") if p]
            target = extract_root.joinpath(*parts)
            if not _is_within_root(target, extract_root):
                raise StagingError(f"Tar entry escapes target directory: {member.name!r}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isreg():
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted = tf.extractfile(member)
                if extracted is None:
                    raise StagingError(f"Failed reading tar member: {member.name!r}")
                with extracted, target.open("wb") as dst:
                    shutil.copyfileobj(extracted, dst)
                if os.name == "posix" and member.mode:
                    os.chmod(target, member.mode & 0o777)
            elif member.issym():
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.symlink(member.linkname, target)
                except OSError as exc:
                    if os.name == "posix":
                        raise StagingError(f"Failed creating symlink {target}: {exc}") from exc
            elif member.islnk():
                link_norm, _ = _strip_leading_dot_slashes(member.linkname.replace("\\", "/"))
                if strip_components > 0 and root_prefix and link_norm.startswith(root_prefix):
                    link_norm = link_norm[len(root_prefix) :]
                src_target = extract_root.joinpath(*[p for p in link_norm.split("/") if p])
                if src_target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_target, target)


def smoke_check_tar(archive_path: Path, executable_path: str, scratch_dir: Path) -> dict[str, Any]:
    """Inspects and extracts a .tar.gz/.tgz/.tar.xz archive and verifies executable_path."""
    fmt = detect_archive_format(archive_path)
    inspection = inspect_tar_archive(archive_path)
    extract_root = scratch_dir / "tar_extract"
    extract_root.mkdir(parents=True, exist_ok=True)

    root_prefix = str(inspection["root_prefix"])
    strip_components = int(inspection["strip_components"])
    if sys.platform.startswith("linux"):
        _extract_tar_with_system_tar(archive_path, extract_root, strip_components)
    else:
        _extract_tar_with_python(archive_path, extract_root, root_prefix, strip_components)

    resolved_exe = _validate_resolved_executable(extract_root, executable_path, require_exec_bit=True)
    return {
        "format": fmt,
        "root_prefix": root_prefix,
        "strip_components": strip_components,
        "file_count": int(inspection["file_count"]),
        "executable_verified": str(resolved_exe.relative_to(extract_root.resolve()).as_posix()),
    }


def smoke_check_appimage(
    archive_path: Path,
    executable_path: str,
    scratch_dir: Path,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Unpacks an .AppImage via --appimage-extract and verifies executable_path inside squashfs-root."""
    staging_dir = scratch_dir / "appimage_staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    staged_appimage = staging_dir / archive_path.name
    shutil.copy2(archive_path, staged_appimage)
    if os.name == "posix":
        os.chmod(staged_appimage, 0o755)

    runner = command_runner or subprocess.run
    proc = runner(
        [str(staged_appimage), "--appimage-extract"],
        cwd=str(staging_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise StagingError(
            f"AppImage --appimage-extract failed (exit={proc.returncode}) for {archive_path.name}: "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )

    squashfs_root = staging_dir / "squashfs-root"
    if not squashfs_root.is_dir():
        raise StagingError(
            f"AppImage extraction did not produce squashfs-root for {archive_path.name}"
        )

    # ToolExtractor applies 0755 to AppRun after flattening squashfs-root, so validate file existence.
    resolved_exe = _validate_resolved_executable(squashfs_root, executable_path, require_exec_bit=False)
    file_count = sum(1 for item in squashfs_root.rglob("*") if item.is_file() or item.is_symlink())
    return {
        "format": "AppImage",
        "root_prefix": "squashfs-root/",
        "strip_components": 1,
        "file_count": file_count,
        "executable_verified": str(resolved_exe.relative_to(squashfs_root.resolve()).as_posix()),
    }


def smoke_check_archive(
    archive_path: Path,
    executable_path: str,
    scratch_dir: Path,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Dispatches extraction and executable_path verification based on archive format."""
    fmt = detect_archive_format(archive_path)
    if fmt == "zip":
        return smoke_check_zip(archive_path, executable_path, scratch_dir)
    if fmt in ("tar.gz", "tgz", "tar.xz"):
        return smoke_check_tar(archive_path, executable_path, scratch_dir)
    if fmt == "AppImage":
        return smoke_check_appimage(archive_path, executable_path, scratch_dir, command_runner=command_runner)
    raise StagingError(f"Unsupported archive format: {fmt!r}")


def download_with_fallbacks(
    urls: tuple[str, ...],
    destination: Path,
    retries: int = 3,
    timeout_sec: int = 120,
    urlopen_func: Callable[..., Any] | None = None,
) -> str:
    """
    Downloads an upstream asset atomically via a .part file with retries and fallback URLs.
    Returns the URL that succeeded.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.with_name(destination.name + ".part")
    opener = urlopen_func or urllib.request.urlopen
    errors: list[str] = []

    for url in urls:
        for attempt in range(1, retries + 1):
            if part_path.exists():
                part_path.unlink()
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with opener(req, timeout=timeout_sec) as resp, part_path.open("wb") as out_file:
                    shutil.copyfileobj(resp, out_file, length=1024 * 1024)
                if part_path.stat().st_size <= 0:
                    raise StagingError(f"Downloaded 0 bytes from {url}")
                part_path.replace(destination)
                return url
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, StagingError) as exc:
                errors.append(f"{url} (attempt {attempt}/{retries}): {exc}")
                if part_path.exists():
                    part_path.unlink()
                if attempt < retries:
                    time.sleep(min(2 ** attempt, 8))

    raise StagingError("All upstream download attempts failed:\n  " + "\n  ".join(errors))


def build_tool_entry(
    spec: LinuxToolSpec,
    release_tag: str,
    sha256: str,
    size_bytes: int,
    repo_slug: str = DEFAULT_REPO_SLUG,
) -> dict[str, Any]:
    """Builds a normalized Dual-OS tool entry object for repository.json."""
    return {
        "id": spec.tool_id,
        "version": spec.version,
        "platform": spec.platform,
        "category": spec.category,
        "info_url": spec.info_url,
        "archive_url": f"https://github.com/{repo_slug}/releases/download/{release_tag}/{spec.asset_name}",
        "sha256": sha256,
        "size_bytes": size_bytes,
        "executable_path": spec.executable_path,
    }


def _normalize_tool_entry_keys(entry: dict[str, Any]) -> dict[str, Any]:
    """Orders tool entry fields consistently with repository.json Dual-OS conventions."""
    ordered: dict[str, Any] = {}
    for key in TOOL_ENTRY_KEY_ORDER:
        if key in entry:
            ordered[key] = entry[key]
    for key, val in entry.items():
        if key not in ordered:
            ordered[key] = val
    return ordered


def merge_catalog_entries(
    catalog: dict[str, Any],
    linux_entries: list[dict[str, Any]],
    normalize_git_version: bool = True,
) -> dict[str, Any]:
    """
    Updates an existing repository.json payload into Dual-OS v4.0 format:
    - Tags legacy entries omitting 'platform' with 'win64'.
    - Normalizes Windows git '2.56.0.4' -> '2.56.0' while preserving its archive_url,
      sha256, and size_bytes.
    - Upserts staged Linux entries by (id, version, platform).
    - Sorts all entries deterministically by (id, version, platform).
    """
    merged = copy.deepcopy(catalog)
    existing_tools = merged.get("tools", [])
    if not isinstance(existing_tools, list):
        raise StagingError("Catalog 'tools' field must be a list")

    by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for raw_entry in existing_tools:
        if not isinstance(raw_entry, dict):
            raise StagingError(f"Invalid tool entry in catalog: {raw_entry!r}")
        entry = copy.deepcopy(raw_entry)
        if not entry.get("platform"):
            entry["platform"] = "win64"
        if (
            normalize_git_version
            and entry.get("id") == "git"
            and entry.get("platform") == "win64"
            and entry.get("version") == "2.56.0.4"
        ):
            entry["version"] = "2.56.0"
        key = (str(entry["id"]), str(entry["version"]), str(entry["platform"]))
        by_key[key] = _normalize_tool_entry_keys(entry)

    for raw_linux in linux_entries:
        linux_entry = copy.deepcopy(raw_linux)
        if not linux_entry.get("platform"):
            linux_entry["platform"] = "linux-x86_64"
        key = (str(linux_entry["id"]), str(linux_entry["version"]), str(linux_entry["platform"]))
        by_key[key] = _normalize_tool_entry_keys(linux_entry)

    merged["tools"] = [by_key[k] for k in sorted(by_key.keys())]
    return merged


def build_release_notes(release_tag: str, staged_records: list[dict[str, Any]]) -> str:
    """Generates Markdown release notes including a SHA-256 verification table."""
    lines = [
        f"Adds portable Linux x86_64 (`linux-x86_64`) tool bundles for Ubuntu 26.04 LTS to the OGS Tool Catalog (`{release_tag}`).",
        "",
        "### Packaged Linux x86_64 Assets & SHA-256 Checksums",
        "",
        "| Tool | Version | Category | Archive | Executable Path | Size (Bytes) | SHA-256 |",
        "|------|---------|----------|---------|-----------------|--------------|---------|",
    ]
    for record in sorted(staged_records, key=lambda r: (r["id"], r["version"])):
        lines.append(
            f"| `{record['id']}` | `{record['version']}` | {record['category']} | "
            f"`{record['asset_name']}` | `{record['executable_path']}` | "
            f"{record['size_bytes']} | `{record['sha256']}` |"
        )
    lines.extend(
        [
            "",
            "### Extraction Notes",
            "",
            "- `.AppImage` bundles (`audacity`, `gimp`, `krita`) are unpacked at install time via `--appimage-extract` without requiring `libfuse2`, launching `AppRun`.",
            "- `.tar.xz` (`blender`), `.tar.gz` (`git`, `vscodium`), and `.zip` (`godot`) bundles are validated against path-traversal and symlink escapes with single-root directory stripping.",
        ]
    )
    return "\n".join(lines) + "\n"


def publish_github_release(
    repo_slug: str,
    release_tag: str,
    asset_paths: list[Path],
    notes_path: Path,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> None:
    """Creates or idempotently updates the target GitHub Release and uploads all assets."""
    runner = command_runner or subprocess.run
    title = f"OGS Standard Frozen Stacks {release_tag}"

    view_proc = runner(
        ["gh", "release", "view", release_tag, "--repo", repo_slug, "--json", "tagName"],
        capture_output=True,
        text=True,
        check=False,
    )
    asset_args = [str(p) for p in asset_paths]

    if view_proc.returncode != 0:
        cmd = [
            "gh",
            "release",
            "create",
            release_tag,
            *asset_args,
            "--repo",
            repo_slug,
            "--title",
            title,
            "--notes-file",
            str(notes_path),
        ]
        proc = runner(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise StagingError(
                f"gh release create failed (exit={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
    else:
        upload_cmd = [
            "gh",
            "release",
            "upload",
            release_tag,
            *asset_args,
            "--repo",
            repo_slug,
            "--clobber",
        ]
        upload_proc = runner(upload_cmd, capture_output=True, text=True, check=False)
        if upload_proc.returncode != 0:
            raise StagingError(
                f"gh release upload failed (exit={upload_proc.returncode}): "
                f"{upload_proc.stderr.strip() or upload_proc.stdout.strip()}"
            )
        edit_cmd = [
            "gh",
            "release",
            "edit",
            release_tag,
            "--repo",
            repo_slug,
            "--title",
            title,
            "--notes-file",
            str(notes_path),
        ]
        edit_proc = runner(edit_cmd, capture_output=True, text=True, check=False)
        if edit_proc.returncode != 0:
            raise StagingError(
                f"gh release edit failed (exit={edit_proc.returncode}): "
                f"{edit_proc.stderr.strip() or edit_proc.stdout.strip()}"
            )


def select_tool_specs(tool_filter: str | None) -> tuple[LinuxToolSpec, ...]:
    """Filters LINUX_TOOL_SPECS by optional comma-separated tool IDs."""
    if not tool_filter or not tool_filter.strip():
        return LINUX_TOOL_SPECS
    requested = [item.strip() for item in tool_filter.split(",") if item.strip()]
    spec_map = {spec.tool_id: spec for spec in LINUX_TOOL_SPECS}
    unknown = [name for name in requested if name not in spec_map]
    if unknown:
        raise StagingError(f"Unknown tool ID(s) in --tools: {', '.join(unknown)}")
    return tuple(spec_map[name] for name in requested)


def stage_tools(
    specs: tuple[LinuxToolSpec, ...],
    work_dir: Path,
    release_tag: str,
    repo_slug: str,
    reuse_existing: bool = False,
    keep_downloads: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[Path]]:
    """
    Downloads, smoke-checks, hashes, and prepares metadata for each tool spec.
    Returns (catalog_entries, staging_records, asset_paths).
    """
    downloads_dir = work_dir / "downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    catalog_entries: list[dict[str, Any]] = []
    staging_records: list[dict[str, Any]] = []
    asset_paths: list[Path] = []

    for spec in specs:
        asset_path = downloads_dir / spec.asset_name
        if reuse_existing and asset_path.is_file() and asset_path.stat().st_size > 0:
            used_url = spec.upstream_urls[0]
            print(f"[{spec.tool_id}] Reusing existing staged file: {asset_path}")
        else:
            print(f"[{spec.tool_id}] Downloading {spec.asset_name} from {spec.upstream_urls[0]}")
            used_url = download_with_fallbacks(spec.upstream_urls, asset_path)
            print(f"[{spec.tool_id}] Downloaded from {used_url}")

        sha256, size_bytes = compute_sha256_and_size(asset_path)
        print(f"[{spec.tool_id}] size_bytes={size_bytes}, sha256={sha256}")

        with tempfile.TemporaryDirectory(prefix=f"smoke_{spec.tool_id}_", dir=str(work_dir)) as tmp_str:
            smoke_result = smoke_check_archive(asset_path, spec.executable_path, Path(tmp_str))
        print(
            f"[{spec.tool_id}] Smoke check passed: format={smoke_result['format']}, "
            f"strip_components={smoke_result['strip_components']}, "
            f"files={smoke_result['file_count']}, "
            f"exe={smoke_result['executable_verified']}"
        )

        entry = build_tool_entry(
            spec=spec,
            release_tag=release_tag,
            sha256=sha256,
            size_bytes=size_bytes,
            repo_slug=repo_slug,
        )
        catalog_entries.append(entry)
        staging_records.append(
            {
                **entry,
                "asset_name": spec.asset_name,
                "upstream_url": used_url,
                "smoke_check": smoke_result,
            }
        )
        asset_paths.append(asset_path)

    if not keep_downloads:
        # Caller keeps asset_paths until release upload completes; cleanup is handled by caller.
        pass

    return catalog_entries, staging_records, asset_paths


def validate_catalog_with_repo_validator(catalog_data: dict[str, Any]) -> None:
    """Runs repository validator checks (--require-platform) when tests/validate_repository.py exists."""
    tests_dir = REPO_ROOT / "tests"
    validator_file = tests_dir / "validate_repository.py"
    if not validator_file.is_file():
        return
    if str(tests_dir) not in sys.path:
        sys.path.insert(0, str(tests_dir))
    import validate_repository  # type: ignore[import-not-found]

    results = validate_repository.validate_catalog_data(catalog_data, require_platform=True)
    if results.failed > 0:
        raise StagingError(
            "Merged repository.json failed schema validation:\n  " + "\n  ".join(results.failures)
        )


def write_json_lf(path: Path, payload: Any) -> None:
    """Writes formatted JSON with UTF-8 encoding and strict LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2) + "\n"
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def write_text_lf(path: Path, text: str) -> None:
    """Writes text with UTF-8 encoding and strict LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def build_arg_parser() -> argparse.ArgumentParser:
    """Builds the CLI argument parser for scripts/stage_linux_release.py."""
    parser = argparse.ArgumentParser(
        description="Stage, smoke-test, and publish Linux x86_64 frozen tool bundles for ogs-frozen-stacks.",
    )
    parser.add_argument(
        "--release-tag",
        default=DEFAULT_RELEASE_TAG,
        help=f"Target GitHub Release tag (default: {DEFAULT_RELEASE_TAG}).",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO_SLUG,
        help=f"GitHub repository slug (default: {DEFAULT_REPO_SLUG}).",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="Working directory for temporary downloads and extraction smoke checks.",
    )
    parser.add_argument(
        "--entries-out",
        type=Path,
        default=None,
        help="Optional output path to write generated Linux repository.json entries as a JSON array.",
    )
    parser.add_argument(
        "--notes-out",
        type=Path,
        default=None,
        help="Optional output path to write Markdown release notes with SHA-256 table.",
    )
    parser.add_argument(
        "--catalog-in",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="Input repository.json path used when building merged Dual-OS output.",
    )
    parser.add_argument(
        "--catalog-out",
        type=Path,
        default=None,
        help="Optional output path to write merged Dual-OS repository.json.",
    )
    parser.add_argument(
        "--update-catalog",
        action="store_true",
        help="Update --catalog-in in place with Dual-OS platform tags and staged Linux entries.",
    )
    parser.add_argument(
        "--merge-entries-file",
        type=Path,
        default=None,
        help="Merge precomputed Linux entries JSON file into repository.json without downloading upstream tools.",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Create or update the GitHub Release and upload staged Linux assets via gh CLI.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run download, smoke check, and JSON/notes generation without publishing to GitHub Releases.",
    )
    parser.add_argument(
        "--reuse-existing",
        action="store_true",
        help="Reuse already downloaded archives in --work-dir/downloads if present.",
    )
    parser.add_argument(
        "--keep-downloads",
        action="store_true",
        help="Retain downloaded archives in --work-dir after staging completes.",
    )
    parser.add_argument(
        "--tools",
        default="",
        help="Optional comma-separated subset of tool IDs to stage (default: all 7 tools).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.merge_entries_file is not None:
        linux_entries = json.loads(args.merge_entries_file.read_text(encoding="utf-8"))
        if not isinstance(linux_entries, list):
            raise StagingError(f"--merge-entries-file must contain a JSON array: {args.merge_entries_file}")
        base_catalog = json.loads(args.catalog_in.read_text(encoding="utf-8"))
        merged = merge_catalog_entries(base_catalog, linux_entries, normalize_git_version=True)
        validate_catalog_with_repo_validator(merged)
        out_path = args.catalog_out or (args.catalog_in if args.update_catalog else None)
        if out_path is None:
            raise StagingError("Specify --catalog-out or --update-catalog when using --merge-entries-file.")
        write_json_lf(out_path, merged)
        print(f"Merged Dual-OS catalog written to {out_path} ({len(merged['tools'])} entries).")
        return 0

    specs = select_tool_specs(args.tools)
    created_temp_dir: tempfile.TemporaryDirectory[str] | None = None
    if args.work_dir is not None:
        work_dir = args.work_dir
        work_dir.mkdir(parents=True, exist_ok=True)
    else:
        created_temp_dir = tempfile.TemporaryDirectory(prefix="ogs_stage_linux_")
        work_dir = Path(created_temp_dir.name)

    try:
        catalog_entries, staging_records, asset_paths = stage_tools(
            specs=specs,
            work_dir=work_dir,
            release_tag=args.release_tag,
            repo_slug=args.repo,
            reuse_existing=args.reuse_existing,
            keep_downloads=args.keep_downloads,
        )

        notes_text = build_release_notes(args.release_tag, staging_records)
        notes_path = args.notes_out or (work_dir / f"{args.release_tag}_release_notes.md")
        write_text_lf(notes_path, notes_text)

        if args.entries_out is not None:
            write_json_lf(args.entries_out, catalog_entries)
            print(f"Wrote staged Linux entries to {args.entries_out}")

        if args.catalog_out is not None or args.update_catalog:
            base_catalog = json.loads(args.catalog_in.read_text(encoding="utf-8"))
            merged_catalog = merge_catalog_entries(base_catalog, catalog_entries, normalize_git_version=True)
            validate_catalog_with_repo_validator(merged_catalog)
            target_catalog_path = args.catalog_out or args.catalog_in
            write_json_lf(target_catalog_path, merged_catalog)
            print(f"Wrote merged Dual-OS catalog to {target_catalog_path}")

        if args.publish and not args.dry_run:
            print(f"Publishing release {args.release_tag} on {args.repo}...")
            publish_github_release(
                repo_slug=args.repo,
                release_tag=args.release_tag,
                asset_paths=asset_paths,
                notes_path=notes_path,
            )
            print(f"Successfully published GitHub Release {args.release_tag}.")
        elif args.dry_run:
            print("Dry-run enabled: skipped GitHub Release creation/upload.")

        if not args.keep_downloads:
            downloads_dir = work_dir / "downloads"
            if downloads_dir.exists():
                shutil.rmtree(downloads_dir, ignore_errors=True)
    finally:
        if created_temp_dir is not None:
            created_temp_dir.cleanup()

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except StagingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
