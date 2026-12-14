---
name: Security & Catalog Integrity Rules
description: Rules enforcing SHA-256 verification, safe relative executable paths, trusted release URLs, zero-dependency Python tooling, and secret exclusion.
trigger: always_on
---

# Security & Catalog Integrity Rules

**CRITICAL DIRECTIVES FOR ALL AGENTS:**

1. **CRYPTOGRAPHIC INTEGRITY (`sha256` & `size_bytes`)**:
   - Every tool entry in `repository.json` is fetched and verified by OGS Launcher before archive extraction.
   - Never guess, copy-paste from another version, or fabricate `sha256` or `size_bytes`. Always compute exact SHA-256 lowercase hex digests and byte sizes directly from the exact uploaded GitHub Release archive file.

2. **SAFE `executable_path` & PATH TRAVERSAL PROTECTION**:
   - `executable_path` must be a non-empty relative path inside the extracted archive using forward slashes (`/`) only.
   - Leading `/`, trailing `/`, backslashes (`\`), `.` or `..` path traversal segments, control characters, and `:` drive letters are strictly forbidden.

3. **TRUSTED HTTPS RELEASE URLS**:
   - `info_url` must use `https://` with a valid hostname.
   - `archive_url` must use `https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/<tag>/<filename>` without query strings, fragments, or traversal segments.

4. **ZERO-DEPENDENCY PYTHON STDLIB TOOLING**:
   - Validation and maintenance scripts in `tests/` must depend strictly on the Python 3 standard library. Never introduce third-party `pip` packages, external downloaders, or network calls inside schema validation tests.

5. **NEVER COMMIT SECRETS, ARCHIVES, OR LOCAL WORKSPACE ARTIFACTS**:
   - Never commit API tokens, GitHub PATs, private keys, `.venv/`, `.worktrees/`, `__pycache__/`, `*.pyc`, or personal filesystem paths.
   - Frozen binary tool archives must be attached to tagged GitHub Releases (`releases/download/<tag>/...`), never committed directly to Git history.
