#!/usr/bin/env python3
"""
Zero-dependency catalog validator and self-test suite for ogs-frozen-stacks.

Validates repository.json against the Open Game Stack Dual-OS Mirror Schema:
1. Root fields: schema_version (integer 1, rejecting booleans), mirror_name, tools.
2. Required tool entry fields: id, version, category, info_url, archive_url,
   sha256, size_bytes, executable_path.
3. Optional platform field ("win64" or "linux-x86_64") and --require-platform mode.
4. Unique (id, version, effective_platform) tuples (omitted platform defaults to "win64").
5. Deterministic alphabetical ordering by (id, version, effective_platform).
6. Safe relative executable_path validation (no leading '/', '\\', '..', or ':').
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "repository.json"

ALLOWED_CATEGORIES: tuple[str, ...] = (
    "Engine",
    "2D",
    "3D",
    "Audio",
    "Code",
    "Level Design",
)

ALLOWED_PLATFORMS: tuple[str, ...] = (
    "win64",
    "linux-x86_64",
)

DEFAULT_PLATFORM = "win64"

ARCHIVE_URL_HOST = "github.com"
ARCHIVE_URL_PATH_PREFIX = "/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/"

TOOL_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class ValidationResults:
    """Tracks passed/failed check counts and diagnostic failure messages."""

    passed: int = 0
    failed: int = 0
    failures: list[str] = field(default_factory=list)

    def expect(self, condition: bool, message: str) -> bool:
        """Records a check outcome and returns the boolean condition."""
        if condition:
            self.passed += 1
        else:
            self.failed += 1
            self.failures.append(message)
        return condition


def is_strict_int(value: Any) -> bool:
    """Returns True only for integers, explicitly rejecting booleans."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_non_empty_str(value: Any) -> bool:
    """Returns True when value is a string containing non-whitespace characters."""
    return isinstance(value, str) and len(value.strip()) > 0


def validate_https_url(value: Any) -> tuple[bool, str]:
    """Validates that a value is a well-formed https:// URL with a valid hostname."""
    if not isinstance(value, str) or not value.strip():
        return False, "must be a non-empty string"
    if any(ch.isspace() or ord(ch) < 32 for ch in value):
        return False, "must not contain whitespace or control characters"
    parsed = urlsplit(value)
    if parsed.scheme != "https":
        return False, f"must use 'https://' scheme (got {parsed.scheme!r})"
    if not parsed.netloc or not parsed.hostname:
        return False, "must include a valid hostname"
    if "." not in parsed.hostname or any(not label for label in parsed.hostname.split(".")):
        return False, f"must include a valid domain name (got {parsed.hostname!r})"
    return True, ""


def validate_archive_url(value: Any) -> tuple[bool, str]:
    """Validates that archive_url points to an ogs-frozen-stacks GitHub Release asset."""
    ok, reason = validate_https_url(value)
    if not ok:
        return False, reason
    parsed = urlsplit(value)
    if parsed.netloc != ARCHIVE_URL_HOST:
        return False, f"must use host {ARCHIVE_URL_HOST!r} (got {parsed.netloc!r})"
    if parsed.query or parsed.fragment:
        return False, "must not contain query strings or URL fragments"
    if not parsed.path.startswith(ARCHIVE_URL_PATH_PREFIX):
        return (
            False,
            f"must start with 'https://{ARCHIVE_URL_HOST}{ARCHIVE_URL_PATH_PREFIX}'",
        )
    remainder = parsed.path[len(ARCHIVE_URL_PATH_PREFIX) :]
    segments = remainder.split("/")
    if len(segments) < 2 or any(not seg or seg in (".", "..") for seg in segments):
        return (
            False,
            "must include non-empty release tag and archive filename segments without '.' or '..'",
        )
    return True, ""


def validate_executable_path(value: Any) -> tuple[bool, str]:
    """Validates a safe relative executable_path using forward slashes only."""
    if not isinstance(value, str) or not value.strip():
        return False, "must be a non-empty string"
    if value != value.strip():
        return False, "must not have leading or trailing whitespace"
    if any(ord(ch) < 32 for ch in value):
        return False, "must not contain control characters"
    if value.startswith("/"):
        return False, "must be relative (leading '/' is not allowed)"
    if value.endswith("/"):
        return False, "must reference an executable file (trailing '/' is not allowed)"
    if "\\" in value:
        return False, "must use forward slashes '/' only (backslash '\\' is not allowed)"
    if ":" in value:
        return False, "must not contain ':' or Windows drive letters"
    segments = value.split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        return False, "must not contain empty, '.', or '..' path segments"
    return True, ""


def validate_catalog_data(data: Any, require_platform: bool = False) -> ValidationResults:
    """Validates parsed repository.json data and returns ValidationResults."""
    results = ValidationResults()

    if not results.expect(isinstance(data, dict), "Root JSON value must be an object"):
        return results

    schema_version = data.get("schema_version")
    results.expect(
        is_strict_int(schema_version) and schema_version == 1,
        f"Root field 'schema_version' must be integer 1 (got {schema_version!r})",
    )

    mirror_name = data.get("mirror_name")
    results.expect(
        is_non_empty_str(mirror_name),
        f"Root field 'mirror_name' must be a non-empty string (got {mirror_name!r})",
    )

    tools = data.get("tools")
    if not results.expect(
        isinstance(tools, list) and len(tools) > 0,
        "Root field 'tools' must be a non-empty JSON array of tool objects",
    ):
        return results

    seen_keys: dict[tuple[str, str, str], tuple[int, bool]] = {}
    sortable_entries: list[tuple[int, tuple[str, str, str]]] = []
    duplicate_detected = False

    for idx, entry in enumerate(tools):
        if not results.expect(
            isinstance(entry, dict),
            f"tools[{idx}]: entry must be a JSON object (got {type(entry).__name__})",
        ):
            continue

        raw_id = entry.get("id")
        raw_version = entry.get("version")
        label = f"tools[{idx}] ({raw_id!r}@{raw_version!r})"

        id_ok = results.expect(
            isinstance(raw_id, str) and bool(TOOL_ID_RE.fullmatch(raw_id)),
            f"{label}: 'id' must be a non-empty lowercase slug matching ^[a-z0-9]+(?:-[a-z0-9]+)*$ (got {raw_id!r})",
        )

        version_ok = results.expect(
            isinstance(raw_version, str)
            and len(raw_version) > 0
            and not any(ch.isspace() or ord(ch) < 32 for ch in raw_version),
            f"{label}: 'version' must be a non-empty string without whitespace (got {raw_version!r})",
        )

        category = entry.get("category")
        results.expect(
            isinstance(category, str) and category in ALLOWED_CATEGORIES,
            f"{label}: 'category' must be one of {ALLOWED_CATEGORIES} (got {category!r})",
        )

        info_ok, info_reason = validate_https_url(entry.get("info_url"))
        results.expect(
            info_ok,
            f"{label}: 'info_url' {info_reason} (got {entry.get('info_url')!r})",
        )

        archive_ok, archive_reason = validate_archive_url(entry.get("archive_url"))
        results.expect(
            archive_ok,
            f"{label}: 'archive_url' {archive_reason} (got {entry.get('archive_url')!r})",
        )

        sha256 = entry.get("sha256")
        results.expect(
            isinstance(sha256, str) and bool(SHA256_RE.fullmatch(sha256)),
            f"{label}: 'sha256' must be exactly 64 lowercase hexadecimal characters (got {sha256!r})",
        )

        size_bytes = entry.get("size_bytes")
        results.expect(
            is_strict_int(size_bytes) and size_bytes > 0,
            f"{label}: 'size_bytes' must be a positive integer > 0 (got {size_bytes!r})",
        )

        exe_ok, exe_reason = validate_executable_path(entry.get("executable_path"))
        results.expect(
            exe_ok,
            f"{label}: 'executable_path' {exe_reason} (got {entry.get('executable_path')!r})",
        )

        has_platform = "platform" in entry
        effective_platform: str | None = None
        if has_platform:
            platform_val = entry.get("platform")
            plat_ok = results.expect(
                isinstance(platform_val, str) and platform_val in ALLOWED_PLATFORMS,
                f"{label}: 'platform' must be one of {ALLOWED_PLATFORMS} (got {platform_val!r})",
            )
            if plat_ok:
                effective_platform = platform_val
        else:
            if require_platform:
                results.expect(
                    False,
                    f"{label}: missing required 'platform' field (--require-platform enabled)",
                )
            else:
                results.expect(
                    True,
                    f"{label}: optional 'platform' omitted (effective platform '{DEFAULT_PLATFORM}')",
                )
            effective_platform = DEFAULT_PLATFORM

        if id_ok and version_ok and effective_platform is not None:
            key = (raw_id, raw_version, effective_platform)
            if key in seen_keys:
                duplicate_detected = True
                prev_idx, prev_explicit = seen_keys[key]
                prev_note = "explicit" if prev_explicit else f"omitted (defaults to '{DEFAULT_PLATFORM}')"
                curr_note = "explicit" if has_platform else f"omitted (defaults to '{DEFAULT_PLATFORM}')"
                results.expect(
                    False,
                    f"{label}: duplicate (id, version, effective_platform) tuple {key} "
                    f"(tools[{prev_idx}] uses {prev_note}; tools[{idx}] uses {curr_note})",
                )
            else:
                seen_keys[key] = (idx, has_platform)
            sortable_entries.append((idx, key))

    if sortable_entries and not duplicate_detected:
        results.expect(
            True,
            "All tool entries have unique (id, version, effective_platform) keys",
        )

    if sortable_entries:
        expected_order = sorted(sortable_entries, key=lambda item: item[1])
        actual_keys = [item[1] for item in sortable_entries]
        expected_keys = [item[1] for item in expected_order]
        if actual_keys == expected_keys:
            results.expect(
                True,
                "All tool entries follow deterministic alphabetical ordering by (id, version, effective_platform)",
            )
        else:
            inversions = 0
            for pos in range(1, len(sortable_entries)):
                prev_idx, prev_key = sortable_entries[pos - 1]
                curr_idx, curr_key = sortable_entries[pos]
                if curr_key < prev_key:
                    inversions += 1
                    results.expect(
                        False,
                        f"Out-of-order entry at tools[{curr_idx}] {curr_key}: "
                        f"must appear before tools[{prev_idx}] {prev_key} "
                        "(alphabetical order by (id, version, effective_platform))",
                    )
            if inversions == 0:
                results.expect(
                    False,
                    "Tool entries are not deterministically ordered by (id, version, effective_platform)",
                )

    return results


def validate_repository_file(path: Path, require_platform: bool = False) -> ValidationResults:
    """Loads a JSON catalog file from disk and validates it."""
    results = ValidationResults()
    if not results.expect(path.is_file(), f"Repository catalog file not found: {path}"):
        return results

    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        results.expect(False, f"Failed reading catalog file {path}: {exc}")
        return results

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        results.expect(False, f"Invalid JSON in {path} (line {exc.lineno}, col {exc.colno}): {exc.msg}")
        return results

    return validate_catalog_data(data, require_platform=require_platform)


def _sample_tool(
    tool_id: str = "godot",
    version: str = "4.7.2",
    category: str = "Engine",
    platform: str | None = None,
    archive_name: str | None = None,
    executable_path: str = "Godot_v4.7.2-stable_win64.exe",
) -> dict[str, Any]:
    """Builds a valid sample tool entry for validator self-tests."""
    if archive_name is None:
        archive_name = f"{tool_id}-{version}-win64.zip"
    entry: dict[str, Any] = {
        "id": tool_id,
        "version": version,
        "category": category,
        "info_url": "https://godotengine.org/releases/4.7/",
        "archive_url": (
            f"https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/"
            f"releases/download/v4.0/{archive_name}"
        ),
        "sha256": "0123456789abcdef" * 4,
        "size_bytes": 12345678,
        "executable_path": executable_path,
    }
    if platform is not None:
        entry["platform"] = platform
    return entry


def _sample_catalog(tools: list[Any] | None = None) -> dict[str, Any]:
    """Builds a valid sample repository.json root object for self-tests."""
    if tools is None:
        tools = [_sample_tool()]
    return {
        "schema_version": 1,
        "mirror_name": "OGS Tool Catalog",
        "tools": tools,
    }


def run_self_tests() -> ValidationResults:
    """Executes positive and negative fixture self-tests for the validator."""
    suite = ValidationResults()

    def expect_valid(name: str, data: Any, require_platform: bool = False) -> None:
        res = validate_catalog_data(data, require_platform=require_platform)
        suite.expect(
            res.failed == 0 and res.passed > 0,
            f"Self-test '{name}' expected valid catalog, got failures: {res.failures}",
        )

    def expect_invalid(name: str, data: Any, expected_fragment: str, require_platform: bool = False) -> None:
        res = validate_catalog_data(data, require_platform=require_platform)
        has_failure = res.failed > 0
        matches_fragment = any(expected_fragment in msg for msg in res.failures)
        suite.expect(
            has_failure and matches_fragment,
            f"Self-test '{name}' expected failure containing {expected_fragment!r}, "
            f"got passed={res.passed}, failed={res.failed}, failures={res.failures}",
        )

    # 1. Positive baseline v1 catalog (omitted platform) and Dual-OS catalog (all categories + Linux archives)
    expect_valid("valid_legacy_win64", _sample_catalog())

    dual_os_tools = [
        _sample_tool("audacity", "3.7.8", "Audio", "linux-x86_64", "audacity-3.7.8-linux.AppImage", "Audacity.AppImage"),
        _sample_tool("audacity", "3.7.8", "Audio", "win64", "audacity-3.7.8-win64.zip", "audacity.exe"),
        _sample_tool("blender", "5.2", "3D", "linux-x86_64", "blender-5.2-linux-x86_64.tar.xz", "blender"),
        _sample_tool("git", "2.56.0.4", "Code", "win64", "git-2.56.0.4-win64.zip", "git-bash.exe"),
        _sample_tool("godot", "4.7.2", "Engine", "linux-x86_64", "godot-4.7.2-linux.tar.gz", "Godot_v4.7.2-stable_linux.x86_64"),
        _sample_tool("godot", "4.7.2", "Engine", "win64", "godot-4.7.2-win64.zip", "Godot_v4.7.2-stable_win64.exe"),
        _sample_tool("krita", "5.3.3", "2D", "linux-x86_64", "krita-5.3.3-linux.AppImage", "krita.AppImage"),
        _sample_tool("trenchbroom", "2026.1", "Level Design", "linux-x86_64", "trenchbroom-2026.1-linux.tar.gz", "bin/trenchbroom"),
    ]
    expect_valid("valid_dual_os_catalog", _sample_catalog(dual_os_tools), require_platform=True)

    # 2. Malformed sha256 cases
    for case_name, bad_sha in (
        ("sha256_too_short", "a" * 63),
        ("sha256_too_long", "a" * 65),
        ("sha256_uppercase", "A" * 64),
        ("sha256_non_hex", "g" * 64),
        ("sha256_non_str", 12345),
    ):
        cat = _sample_catalog()
        cat["tools"][0]["sha256"] = bad_sha
        expect_invalid(case_name, cat, "'sha256'")

    # 3. Duplicate (id, version, effective_platform) checks
    dup_explicit = _sample_catalog([
        _sample_tool("godot", "4.7.2", "Engine", "win64"),
        _sample_tool("godot", "4.7.2", "Engine", "win64"),
    ])
    expect_invalid("duplicate_explicit_platform", dup_explicit, "duplicate (id, version, effective_platform)")

    dup_implicit_vs_explicit = _sample_catalog([
        _sample_tool("godot", "4.7.2", "Engine", None),
        _sample_tool("godot", "4.7.2", "Engine", "win64"),
    ])
    expect_invalid(
        "duplicate_implicit_vs_explicit_win64",
        dup_implicit_vs_explicit,
        "duplicate (id, version, effective_platform)",
    )

    dual_os_mixed_legacy = _sample_catalog([
        _sample_tool("godot", "4.7.2", "Engine", "linux-x86_64", "godot-4.7.2-linux.tar.gz", "godot"),
        _sample_tool("godot", "4.7.2", "Engine", None, "godot-4.7.2-win64.zip", "godot.exe"),
    ])
    expect_valid("dual_os_linux_and_implicit_win64", dual_os_mixed_legacy, require_platform=False)

    # 4. Unsafe executable_path cases
    for case_name, bad_path in (
        ("exe_leading_slash", "/usr/bin/godot"),
        ("exe_backslash", "bin\\godot.exe"),
        ("exe_parent_traversal_start", "../godot.exe"),
        ("exe_parent_traversal_mid", "bin/../godot.exe"),
        ("exe_drive_letter", "C:godot.exe"),
        ("exe_drive_slash", "C:/godot.exe"),
        ("exe_empty", ""),
        ("exe_whitespace", "   "),
        ("exe_dot_segment", "./godot.exe"),
        ("exe_trailing_slash", "bin/"),
    ):
        cat = _sample_catalog()
        cat["tools"][0]["executable_path"] = bad_path
        expect_invalid(case_name, cat, "'executable_path'")

    # 5. Platform checks and --require-platform
    for case_name, bad_platform in (
        ("platform_macos", "macos"),
        ("platform_x86", "x86"),
        ("platform_empty", ""),
        ("platform_none", None),
        ("platform_int", 64),
    ):
        cat = _sample_catalog()
        cat["tools"][0]["platform"] = bad_platform
        expect_invalid(case_name, cat, "'platform'")

    expect_invalid(
        "require_platform_rejects_omitted",
        _sample_catalog([_sample_tool(platform=None)]),
        "missing required 'platform'",
        require_platform=True,
    )

    # 6. Root field validation
    expect_invalid("root_not_object", [], "Root JSON value must be an object")

    bad_schema_true = _sample_catalog()
    bad_schema_true["schema_version"] = True
    expect_invalid("root_schema_bool_true", bad_schema_true, "'schema_version'")

    bad_schema_two = _sample_catalog()
    bad_schema_two["schema_version"] = 2
    expect_invalid("root_schema_two", bad_schema_two, "'schema_version'")

    bad_schema_str = _sample_catalog()
    bad_schema_str["schema_version"] = "1"
    expect_invalid("root_schema_str", bad_schema_str, "'schema_version'")

    bad_mirror = _sample_catalog()
    bad_mirror["mirror_name"] = "   "
    expect_invalid("root_empty_mirror_name", bad_mirror, "'mirror_name'")

    bad_tools_empty = _sample_catalog([])
    expect_invalid("root_empty_tools", bad_tools_empty, "'tools'")

    bad_tools_item = _sample_catalog(["not-an-object"])
    expect_invalid("tool_entry_not_object", bad_tools_item, "must be a JSON object")

    # 7. Tool field checks (id, version, category, info_url, archive_url, size_bytes)
    bad_id = _sample_catalog()
    bad_id["tools"][0]["id"] = "Godot"
    expect_invalid("tool_id_uppercase", bad_id, "'id'")

    bad_ver = _sample_catalog()
    bad_ver["tools"][0]["version"] = ""
    expect_invalid("tool_version_empty", bad_ver, "'version'")

    bad_ver_ws = _sample_catalog()
    bad_ver_ws["tools"][0]["version"] = "4.7 2"
    expect_invalid("tool_version_whitespace", bad_ver_ws, "'version'")

    bad_cat = _sample_catalog()
    bad_cat["tools"][0]["category"] = "Video"
    expect_invalid("tool_category_invalid", bad_cat, "'category'")

    for case_name, bad_info in (
        ("info_url_http", "http://godotengine.org/"),
        ("info_url_no_host", "https:///releases"),
        ("info_url_spaces", "https://godotengine.org/my release"),
        ("info_url_double_dot", "https://godotengine..org/releases"),
    ):
        cat = copy.deepcopy(_sample_catalog())
        cat["tools"][0]["info_url"] = bad_info
        expect_invalid(case_name, cat, "'info_url'")

    for case_name, bad_archive in (
        ("archive_url_http", "http://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/v1.0/tool.zip"),
        ("archive_url_wrong_repo", "https://github.com/other-org/ogs-frozen-stacks/releases/download/v1.0/tool.zip"),
        ("archive_url_non_release", "https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/blob/main/tool.zip"),
        ("archive_url_missing_asset", "https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/v1.0/"),
        ("archive_url_query_string", "https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/v1.0/tool.zip?download=1"),
    ):
        cat = copy.deepcopy(_sample_catalog())
        cat["tools"][0]["archive_url"] = bad_archive
        expect_invalid(case_name, cat, "'archive_url'")

    for case_name, bad_size in (
        ("size_bytes_zero", 0),
        ("size_bytes_negative", -512),
        ("size_bytes_bool_true", True),
        ("size_bytes_string", "1024"),
        ("size_bytes_float", 10.5),
    ):
        cat = copy.deepcopy(_sample_catalog())
        cat["tools"][0]["size_bytes"] = bad_size
        expect_invalid(case_name, cat, "'size_bytes'")

    # 8. Deterministic ordering checks
    out_of_order_id = _sample_catalog([
        _sample_tool("blender", "5.2", "3D", "win64"),
        _sample_tool("audacity", "3.7.8", "Audio", "win64"),
    ])
    expect_invalid("ordering_by_id", out_of_order_id, "Out-of-order entry")

    out_of_order_version = _sample_catalog([
        _sample_tool("godot", "4.7.2", "Engine", "win64"),
        _sample_tool("godot", "4.3", "Engine", "win64"),
    ])
    expect_invalid("ordering_by_version", out_of_order_version, "Out-of-order entry")

    out_of_order_platform = _sample_catalog([
        _sample_tool("godot", "4.7.2", "Engine", "win64"),
        _sample_tool("godot", "4.7.2", "Engine", "linux-x86_64"),
    ])
    expect_invalid("ordering_by_platform", out_of_order_platform, "Out-of-order entry")

    return suite


def build_arg_parser() -> argparse.ArgumentParser:
    """Constructs the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Validate ogs-frozen-stacks repository.json against the Dual-OS Mirror Schema.",
    )
    parser.add_argument(
        "positional_path",
        nargs="?",
        help="Optional path to a repository.json file (defaults to repository.json at repo root).",
    )
    parser.add_argument(
        "--path",
        dest="flag_path",
        help="Explicit path to a repository.json file (defaults to repository.json at repo root).",
    )
    parser.add_argument(
        "--require-platform",
        action="store_true",
        help="Fail validation if any tool entry omits the explicit 'platform' field.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in positive and negative validator self-tests.",
    )
    return parser


def _print_summary(label: str, results: ValidationResults, success_message: str) -> int:
    """Prints a standardized validation summary and returns an exit code."""
    total = results.passed + results.failed
    print(f"{label}: {total} checks run | tests passed: {results.passed} | tests failed: {results.failed}")
    if results.failures:
        print("\nFailures:")
        for failure in results.failures:
            print(f"  - [FAIL] {failure}")
        return 1
    print(success_message)
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.positional_path and args.flag_path:
        parser.error("Cannot specify both a positional path and --path.")

    if args.self_test:
        if args.positional_path or args.flag_path or args.require_platform:
            parser.error("--self-test cannot be combined with catalog path flags or --require-platform.")
        self_test_results = run_self_tests()
        return _print_summary(
            "OGS Repository Validator Self-Test Summary",
            self_test_results,
            "All repository validator self-tests passed.",
        )

    selected_path = args.flag_path or args.positional_path
    catalog_path = Path(selected_path) if selected_path else DEFAULT_CATALOG_PATH
    validation_results = validate_repository_file(
        catalog_path,
        require_platform=args.require_platform,
    )
    return _print_summary(
        f"OGS Repository Validation Summary ({catalog_path})",
        validation_results,
        "All repository validation checks passed.",
    )


if __name__ == "__main__":
    sys.exit(main())
