---
name: Issue Resolution Workflow
description: The standard Dual-OS workflow for triaging, implementing, validating, and opening Pull Requests for GitHub issues in ogs-frozen-stacks.
trigger: always_on
---

# Issue Resolution Workflow

When tasked with resolving GitHub issues in `ogs-frozen-stacks`, follow these steps cleanly across Ubuntu 26.04 LTS (Bash) and Windows 11 (PowerShell). When orchestrating multi-issue creation, resolution, and PR review via subagents, activate `.agents/skills/issue-orchestration/SKILL.md`.

## 1. Triage & Select an Issue
- Fetch open issues using:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  gh issue list --state open --limit 50 --json number,title,labels,body
  ```
  ```powershell
  # Windows 11 (PowerShell)
  gh issue list --state open --limit 50 --json number,title,labels,body
  ```
- **CRITICAL:** Never run a bare `gh issue view <id>` command without `--json` (it can fail with `read:project` token scope errors). Always use:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  gh issue view <number> --json number,title,body,state,labels,assignees
  ```
  ```powershell
  # Windows 11 (PowerShell)
  gh issue view <number> --json number,title,body,state,labels,assignees
  ```
- Check for `Depends on #<number>` in the issue body. Only select an issue whose dependencies are `CLOSED` and merged into `main`.
- Prioritize foundational schema/validation/CI issues before catalog additions, starting with the lowest issue number in the highest priority tier unless directed otherwise.

## 2. Create an Isolated Worktree Branch
- Follow `.agents/rules/git_workflow.md`: always work inside `.worktrees/`, never directly on `main`:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  git fetch origin
  git worktree add .worktrees/issue-<number> -b feature/issue-<number>-<short-description> origin/main
  ```
  ```powershell
  # Windows 11 (PowerShell)
  git fetch origin
  git worktree add .worktrees/issue-<number> -b feature/issue-<number>-<short-description> origin/main
  ```
  *(Use `fix/issue-<number>-<short-description>` for bug fixes, or `docs/issue-<number>-<short-description>` for documentation-only issues).*

## 3. Implement the Change
- Meet every item in the issue's Acceptance Criteria using zero-dependency Python 3 (`stdlib` only) and valid UTF-8 with LF line endings.
- Never fabricate SHA-256 checksums or `size_bytes`. Compute actual digests from the downloaded or built release artifact:
  - Ubuntu 26.04 LTS (Bash): `sha256sum <archive>` and `stat -c%s <archive>`
  - Windows 11 (PowerShell): `(Get-FileHash -Path <archive> -Algorithm SHA256).Hash.ToLower()` and `(Get-Item <archive>).Length`
- Keep `repository.json` sorted alphabetically by `(id, version, effective_platform)` with unique keys and safe relative `executable_path` strings.
- Never use em-dashes (`U+2014`) or en-dashes (`U+2013`) in code, docs, commit messages, or PR descriptions.

## 4. Automated Validation & Unit Tests
- Add or update positive and negative test cases in `tests/validate_repository.py` and `tests/test_validate_repository.py` whenever schema or validator logic changes.
- Run the validator, built-in self-tests, and `unittest` suite inside the worktree:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  python3 tests/validate_repository.py && python3 tests/validate_repository.py --self-test && python3 -m unittest discover -s tests -v
  ```
  ```powershell
  # Windows 11 (PowerShell)
  python tests/validate_repository.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  python tests/validate_repository.py --self-test; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  python -m unittest discover -s tests -v
  ```
- All checks **MUST** pass (`tests failed: 0`, exit code `0`) before committing.

## 5. Commit & Open Pull Request
- Run `git status` inside the worktree to confirm only intended files are staged/modified and no temporary artifacts remain.
- Commit and push the branch to origin (`git push -u origin HEAD`).
- Write the PR description to `pr_body.md` using `write_file` (including `Resolves #<number>`, validation output, and a **Handoff for PR Reviewer & Documentation Agent** section), create the PR, and immediately delete `pr_body.md`:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  gh pr create --title "<type>: <short description> (Resolves #<number>)" --body-file pr_body.md --base main
  rm -f pr_body.md
  ```
  ```powershell
  # Windows 11 (PowerShell)
  gh pr create --title "<type>: <short description> (Resolves #<number>)" --body-file pr_body.md --base main
  Remove-Item -Path pr_body.md -Force -ErrorAction SilentlyContinue
  ```

## 6. Handoff Boundaries
- **Do not update project documentation** (`README.md`) during the resolver step unless the issue explicitly covers documentation; document required README or downstream consumer sync updates (`ogs-launcher/docs/MIRROR_SCHEMA.md`, `OpenGameStack-Launcher.github.io/tools/index.html`) in the PR handoff notes.
- **Do not merge the PR** from the resolver role. Leave `.worktrees/issue-<number>` intact for the PR Reviewer agent and report the PR number and URL to the orchestrator.
