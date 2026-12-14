# AI Agent Guidelines for Open Game Stack Frozen Stacks (`ogs-frozen-stacks`)

Welcome to the **Open Game Stack Frozen Stacks** repository (`OpenGameStack-Launcher/ogs-frozen-stacks`). This file is the primary entry point for AI coding agents working in this workspace.

## 1. Project Mission & Core Architecture

**Vision:** "Sovereignty Over Subscription." This repository hosts the canonical frozen tool catalog (`repository.json`) and GitHub Releases archive mirror for portable, checksum-verified open-source game development tools across **Windows 11 (`win64`)** and **Ubuntu 26.04 LTS (`linux-x86_64`)**.

All catalog updates, validator changes, and workflow changes must strictly preserve these four architectural pillars:
1. **Zero External Runtime Dependencies:** All validation scripts (`tests/validate_repository.py`, `tests/test_validate_repository.py`) must use the Python 3 standard library (`stdlib`) only. Never introduce `pip` dependencies or build steps.
2. **Cryptographic & Path Integrity:** Every tool entry in `repository.json` must have a verified 64-character lowercase hexadecimal `sha256` digest, accurate positive `size_bytes`, a release download `archive_url` hosted under `https://github.com/OpenGameStack-Launcher/ogs-frozen-stacks/releases/download/...`, an `https://` `info_url`, and a safe relative `executable_path` (forward slashes `/` only, no leading `/`, no `\`, no `..` traversal, no `:` drive letters). Never fabricate or estimate hashes or byte sizes.
3. **Dual-OS Backward Compatibility & Deterministic Ordering:** Legacy `v1.0` through `v3.0` entries omit `"platform"` and resolve to `"win64"` by default. Dual-OS entries declare explicit `"platform"` values (`"win64"` or `"linux-x86_64"`). All entries must have unique `(id, version, effective_platform)` keys and remain sorted alphabetically by `(id, version, effective_platform)`.
4. **Cross-Repository Consumer Alignment:** `repository.json` is directly consumed by:
   - **OGS Launcher (`OpenGameStack-Launcher/ogs-launcher`):** Reads `repository.json` for remote mirror hydration and platform filtering (`docs/MIRROR_SCHEMA.md`).
   - **Open Game Stack Website (`OpenGameStack-Launcher/OpenGameStack-Launcher.github.io`):** Fetches `repository.json` dynamically in `tools/index.html` and verifies parity in `tests/validate_site.py`.
   Whenever tool versions, categories (`Engine`, `2D`, `3D`, `Audio`, `Code`, `Level Design`), or schema rules change, note downstream sync requirements for those sibling repositories in your PR handoff.

---

## 2. Environment & Shell Rules (Dual-OS)

Detect and follow the active host operating system and shell reported by your runtime environment:

- **Ubuntu 26.04 LTS (Bash):**
  - Use `python3` to run validation scripts and unit tests.
  - Standard POSIX/Bash syntax (`&&`, `rm -f`, `sha256sum`) is supported.
  - Ensure all `.json`, `.py`, `.sh`, `.yml`, `.yaml`, and `.md` files retain strict LF (`\n`) line endings.
- **Windows 11 (PowerShell 5.1+):**
  - Use `python` to run validation scripts and unit tests.
  - Use `;` instead of `&&` for command chaining (Windows PowerShell 5.1 does not support `&&` or `||`).
  - Never use POSIX utilities (`grep`, `ls`, `cat`, `sed`, `awk`) in PowerShell; use native PowerShell cmdlets (`Select-String`, `Get-ChildItem`, `Get-Content`, `Get-FileHash`) or built-in agent tools.
  - **CRITICAL:** Never pass PowerShell parameters (such as `-ErrorAction SilentlyContinue`) to external CLI executables like `git` or `gh`. Use `2>$null` or inspect `$LASTEXITCODE` instead. Only use `-ErrorAction` on native PowerShell cmdlets such as `Remove-Item`.
- **Native File & Search Tools (Both OSes):**
  - Never generate or modify `.json`, `.py`, `.sh`, `.yml`, `.yaml`, or `.md` files using shell redirection (`>`, `Out-File`, or `Set-Content` without UTF-8 encoding), as UTF-16 LE, UTF-8 BOMs, or CRLF line endings can corrupt repository artifacts. Always use native agent file tools (`read_file`, `write_file`, `edit_file`).
- **Writing Style (No Em-Dashes or En-Dashes):**
  - Never use em-dashes (`U+2014`) or en-dashes (`U+2013`) in documentation, code comments, JSON fields, commit messages, issue bodies, or PR descriptions. Use commas, colons, parentheses, or separate sentences instead.
- **GitHub CLI (`gh`) Token Scope Guardrail:**
  - Never run bare `gh issue view <id>` or `gh pr view <id>` commands, as they can fail with `read:project` token scope errors. Always pass explicit `--json` fields:
    - `gh issue view <id> --json number,title,body,state,labels,assignees`
    - `gh pr view <id> --json number,title,body,state,baseRefName,headRefName,commits,files`

---

## 3. Validation & Testing Commands

Run all validation checks from the root of your active worktree before committing or opening a PR:

### Ubuntu 26.04 LTS (Bash)
```bash
python3 tests/validate_repository.py
python3 tests/validate_repository.py --self-test
python3 -m unittest discover -s tests -v
```

### Windows 11 (PowerShell)
```powershell
python tests/validate_repository.py
python tests/validate_repository.py --self-test
python -m unittest discover -s tests -v
```

When validating a catalog where every entry explicitly defines `"platform"`, also run:
```bash
# Ubuntu 26.04 LTS (Bash)
python3 tests/validate_repository.py --require-platform
```
```powershell
# Windows 11 (PowerShell)
python tests/validate_repository.py --require-platform
```

All checks must report `tests failed: 0` and exit with status code `0`.

---

## 4. Workflows, Rules & Skills

This repository uses the standard Open Game Stack multi-agent workflow:

### Agent Rules (`.agents/rules/`)
- **Git Worktree Workflow (`.agents/rules/git_workflow.md`):** Enforces isolated worktrees under `.worktrees/` (never work directly on `main`), clean `git status` checks, and Dual-OS cleanup.
- **Issue Resolution Workflow (`.agents/rules/issue_resolution_workflow.md`):** Step-by-step instructions for triaging issues, implementing schema/validator/catalog changes, running tests, and opening PRs.
- **PR Review Workflow (`.agents/rules/pr_review_workflow.md`):** Step-by-step instructions for reviewing PRs, running validation suites, synchronizing docs, dispatching `ci.yml`, merging via merge commit, and cleaning up worktrees.
- **Security & Catalog Integrity (`.agents/rules/security_integrity.md`):** Zero-dependency tooling, SHA-256 verification, safe `executable_path` and `archive_url` rules, and secret exclusion.

### Agent Skills (`.agents/skills/`)
- **Issue Orchestration (`.agents/skills/issue-orchestration/SKILL.md`):** Defines sequential single-task orchestration for `issue_creator`, `issue_resolver`, and `pr_reviewer` subagents with 10-minute liveness checks and user authorization gates.
