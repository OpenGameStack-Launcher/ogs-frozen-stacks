# Open Game Stack Frozen Stacks (`ogs-frozen-stacks`)

**"Sovereignty Over Subscription."**

`OpenGameStack-Launcher/ogs-frozen-stacks` is the canonical frozen tool catalog (`repository.json`) and GitHub Releases archive mirror for the Open Game Stack ecosystem. It stores pinned, portable, checksum-verified open-source game development tool releases so studios and solo developers can reproduce exact toolchains long-term without vendor lock-in or silent breaking updates.

Currently, `repository.json` ships 11 frozen `win64` entries across releases `v1.0`, `v2.0`, and `v3.0` (covering Audacity, Blender, GIMP, Git, Godot, Krita, and VSCodium) and provides Dual-OS (`win64` and `linux-x86_64`) schema validation ahead of the `v4.0` cross-platform catalog expansion.

---

## Ecosystem Consumers

- **OGS Launcher (`OpenGameStack-Launcher/ogs-launcher`):** Reads `repository.json` as a remote mirror source, filters entries by active host OS (`win64` or `linux-x86_64`), verifies SHA-256 digests prior to extraction, and launches tools via `executable_path`. See `docs/MIRROR_SCHEMA.md` in `ogs-launcher` for launcher-side mirror parsing and fallback behavior.
- **Open Game Stack Website (`OpenGameStack-Launcher/OpenGameStack-Launcher.github.io`):** The catalog page (`tools/index.html`) dynamically fetches `https://raw.githubusercontent.com/OpenGameStack-Launcher/ogs-frozen-stacks/main/repository.json` to display live frozen tool versions and archive links alongside its offline-resilient static fallback HTML.

---

## Dual-OS `repository.json` Schema

### Root Fields

| Field | Type | Required | Description |
|------|------|----------|-------------|
| `schema_version` | Integer | Yes | Must equal integer `1` (booleans rejected). |
| `mirror_name` | String | Yes | Non-empty human-readable catalog name (for example, `"OGS Tool Catalog"`). |
| `tools` | Array | Yes | Non-empty JSON array of tool entry objects. |

### Tool Entry Fields

| Field | Type | Required | Description |
|------|------|----------|-------------|
| `id` | String | Yes | Lowercase tool slug matching `^[a-z0-9]+(?:-[a-z0-9]+)*$` (for example, `"godot"`, `"material-maker"`). |
| `version` | String | Yes | Non-empty version string without whitespace (for example, `"4.7.2"`, `"2.56.0.4"`). |
| `platform` | String | Conditional | Target platform identifier: `"win64"` or `"linux-x86_64"`. Optional for legacy `v1.0` through `v3.0` entries (defaults to `"win64"`), and mandatory under `--require-platform`. |
| `category` | String | Yes | Must be one of `"Engine"`, `"2D"`, `"3D"`, `"Audio"`, `"Code"`, or `"Level Design"`. |
| `info_url` | String | Yes | Valid `https://` URL pointing to the official tool or release page. |
| `archive_url` | String | Yes | Valid `https://` release asset URL starting with `https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/` with `<tag>/<filename>` segments. |
| `sha256` | String | Yes | Exact 64-character lowercase hexadecimal SHA-256 checksum (`^[0-9a-f]{64}$`). |
| `size_bytes` | Integer | Yes | Positive integer archive size in bytes (`> 0`, booleans rejected). |
| `executable_path` | String | Yes | Safe relative path inside the extracted tool bundle using `/` separators only (no leading `/`, no `\`, no `.` or `..` segments, and no `:` drive letters). |

### Uniqueness, Ordering, and `--require-platform` Migration

- **Uniqueness:** Every entry must have a unique `(id, version, effective_platform)` tuple, where omitted `platform` resolves to an effective platform of `"win64"`. Having both `"linux-x86_64"` and `"win64"` entries for the same `(id, version)` is valid; mixing an omitted `platform` entry and an explicit `"win64"` entry for the same `(id, version)` is rejected as a duplicate.
- **Deterministic Ordering:** Entries in `tools` must be sorted in ascending alphabetical order by `(id, version, effective_platform)`. Because `"linux-x86_64"` sorts before `"win64"`, Linux entries precede Windows entries when both share the same `(id, version)`.
- **Migration Path (`--require-platform`):** Existing `v1.0` through `v3.0` entries omit `"platform"` for backward compatibility with single-OS mirrors and pass default validation cleanly. Starting with `v4.0` Dual-OS releases, entries should declare `"platform"` explicitly (`"win64"` or `"linux-x86_64"`). Once all legacy entries are tagged with `"platform"`, validation can be tightened using `--require-platform`.
- **Cross-Repo Alignment Note:** `ogs-launcher/docs/MIRROR_SCHEMA.md` currently documents `Engine`, `2D`, `3D`, `Audio`, and `Code` alongside `"macos"` support. Once `v4.0` `platform` tagging and `Level Design` additions land, coordinate a follow-up documentation update in `ogs-launcher` and `OpenGameStack-Launcher.github.io`.

---

## Supported Portable Archive Formats

Frozen archives mirror upstream portable binaries without system installers or registry modifications:

- **Windows (`win64`):** `.zip` portable archives.
- **Linux (`linux-x86_64`):** `.zip`, `.tar.gz`, `.tar.xz`, and `.AppImage` bundles (`ogs-launcher` `BaseHydrator.extract_archive_suffix()` also handles `.tgz` suffixes safely).

---

## Validation & Local Testing

All validation tooling uses the Python 3 standard library only (`tests/validate_repository.py` and `tests/test_validate_repository.py`) with zero third-party packages.

### Ubuntu 26.04 LTS (Bash)

```bash
# Validate repository.json (default mode, allows legacy omitted platform -> win64)
python3 tests/validate_repository.py

# Validate a specific catalog file
python3 tests/validate_repository.py --path path/to/repository.json

# Enforce explicit "platform" on every tool entry (for v4.0+ migration checks)
python3 tests/validate_repository.py --require-platform

# Run built-in positive and negative validator self-tests
python3 tests/validate_repository.py --self-test

# Run the full unittest suite
python3 -m unittest discover -s tests -v
```

### Windows 11 (PowerShell)

```powershell
# Validate repository.json (default mode, allows legacy omitted platform -> win64)
python tests/validate_repository.py

# Validate a specific catalog file
python tests/validate_repository.py --path path\to\repository.json

# Enforce explicit "platform" on every tool entry (for v4.0+ migration checks)
python tests/validate_repository.py --require-platform

# Run built-in positive and negative validator self-tests
python tests/validate_repository.py --self-test

# Run the full unittest suite
python -m unittest discover -s tests -v
```

---

## Line-Ending Policy

`.gitattributes` enforces LF (`eol=lf`) line endings across `.json`, `.py`, `.sh`, `.yml`, `.yaml`, and `.md` files so contributors on Windows 11 and Ubuntu 26.04 LTS never introduce CRLF drift.
