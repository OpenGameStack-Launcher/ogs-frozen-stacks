---
name: Pull Request Review and Merge Workflow
description: The standard Dual-OS workflow for reviewing Pull Requests, running catalog validation, synchronizing docs, dispatching CI, merging, and cleaning up worktrees.
trigger: always_on
---

# Pull Request Review and Merge Workflow

When reviewing and merging Pull Requests in `ogs-frozen-stacks`, follow this Dual-OS workflow.

## 1. Discovery and Inspection
- Fetch open PRs using `gh pr list --state open --json number,title,headRefName,baseRefName`.
- **CRITICAL:** Never run a bare `gh pr view <ID>` command without `--json` (to avoid `read:project` token scope errors). Always inspect PR metadata and diffs using:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  gh pr view <PR_ID> --json number,title,body,state,baseRefName,headRefName,commits,files
  gh pr diff <PR_ID>
  ```
  ```powershell
  # Windows 11 (PowerShell)
  gh pr view <PR_ID> --json number,title,body,state,baseRefName,headRefName,commits,files
  gh pr diff <PR_ID>
  ```
- Audit the changes against:
  - **Acceptance Criteria & Dependencies:** All issue checklist items met; any `Depends on #X` issues closed and merged.
  - **Zero-Dependency & Dual-OS Standards:** Python 3 `stdlib` only, LF line endings (`.gitattributes`), Dual-OS shell compatibility, no `-ErrorAction` flags on external `git`/`gh` commands, and no em-dashes or en-dashes.
  - **Catalog Integrity:** Valid `sha256` (64 lowercase hex), positive `size_bytes`, valid `https://` `info_url` and release `archive_url`, safe relative `executable_path`, valid `platform` (`"win64"` / `"linux-x86_64"`), uniqueness, and deterministic alphabetical ordering.

## 2. Worktree Reuse or Creation
- First check if the resolver's worktree already exists locally (for example, `.worktrees/issue-<issue_number>`).
  - **If it exists locally:** Perform your review, validation execution, and documentation commits directly inside that existing worktree so you do not orphan it.
  - **If it does not exist locally:** Fetch the branch and create `.worktrees/review-pr-<PR_ID>`:
    ```bash
    # Ubuntu 26.04 LTS (Bash)
    git fetch origin
    git worktree add .worktrees/review-pr-<PR_ID> <headRefName>
    ```
    ```powershell
    # Windows 11 (PowerShell)
    git fetch origin
    git worktree add .worktrees/review-pr-<PR_ID> <headRefName>
    ```

## 3. Independent Validation Execution
- Inside the worktree, run the full validation and test suite:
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
- Confirm 0 failures (`tests failed: 0`, exit code `0`).

## 4. Documentation Coordination & Minor Fixes (Prior to Merge)
- Review the PR's "Handoff for PR Reviewer & Documentation Agent" section and synchronize `README.md` or `AGENTS.md` if catalog schema rules, categories, or workflows changed.
- Note any cross-repository updates needed in `OpenGameStack-Launcher/ogs-launcher` (`docs/MIRROR_SCHEMA.md`) or `OpenGameStack-Launcher/OpenGameStack-Launcher.github.io` (`tools/index.html`, `content/tools.json`).
- If review fixes or documentation updates are applied in the worktree, re-run validation, verify `git status` is clean, commit, and push to `<headRefName>`:
  ```bash
  # Ubuntu 26.04 LTS (Bash)
  git add -A
  git commit -m "docs: synchronize documentation and review updates for PR #<PR_ID>"
  git push origin HEAD:<headRefName>
  ```
  ```powershell
  # Windows 11 (PowerShell)
  git add -A
  git commit -m "docs: synchronize documentation and review updates for PR #<PR_ID>"
  git push origin HEAD:<headRefName>
  ```

## 5. CI Verification, Safe Merge & Complete Cleanup
1. Dispatch and monitor `.github/workflows/ci.yml` against `<headRefName>` (note: on the bootstrap PR introducing `ci.yml`, `workflow_dispatch` requires the workflow to exist on `main`, so verify the `pull_request` workflow run instead):
   ```bash
   # Ubuntu 26.04 LTS (Bash)
   gh workflow run ci.yml --ref <headRefName>
   sleep 8
   RUN_ID=$(gh run list --workflow=ci.yml --branch <headRefName> --event workflow_dispatch --limit 1 --json databaseId --jq ".[0].databaseId")
   gh run watch "$RUN_ID" --exit-status
   gh run view "$RUN_ID" --json jobs --jq '.jobs[] | {name, conclusion}'
   ```
   ```powershell
   # Windows 11 (PowerShell)
   gh workflow run ci.yml --ref <headRefName>
   Start-Sleep -Seconds 8
   $runId = gh run list --workflow=ci.yml --branch <headRefName> --event workflow_dispatch --limit 1 --json databaseId --jq ".[0].databaseId"
   gh run watch $runId --exit-status
   gh run view $runId --json jobs --jq '.jobs[] | {name, conclusion}'
   ```
   Confirm the CI run succeeds (`conclusion: success`, exit code `0`) before merging.
2. Return to `<repo_root>` and remove any local worktrees for this issue/PR without passing PowerShell flags (`-ErrorAction`) to external `git` commands:
   ```bash
   # Ubuntu 26.04 LTS (Bash)
   cd "$(git rev-parse --show-toplevel)"
   git worktree remove .worktrees/issue-<issue_number> --force || true
   git worktree remove .worktrees/review-pr-<PR_ID> --force || true
   rm -rf .worktrees/issue-<issue_number> .worktrees/review-pr-<PR_ID>
   git worktree prune
   ```
   ```powershell
   # Windows 11 (PowerShell)
   Set-Location (git rev-parse --show-toplevel)
   git worktree remove .worktrees/issue-<issue_number> --force 2>$null
   git worktree remove .worktrees/review-pr-<PR_ID> --force 2>$null
   if (Test-Path ".worktrees/issue-<issue_number>") { Remove-Item -Path ".worktrees/issue-<issue_number>" -Recurse -Force -ErrorAction SilentlyContinue }
   if (Test-Path ".worktrees/review-pr-<PR_ID>") { Remove-Item -Path ".worktrees/review-pr-<PR_ID>" -Recurse -Force -ErrorAction SilentlyContinue }
   if (Test-Path ".git/worktrees/issue-<issue_number>") { Remove-Item -Path ".git/worktrees/issue-<issue_number>" -Recurse -Force -ErrorAction SilentlyContinue }
   if (Test-Path ".git/worktrees/review-pr-<PR_ID>") { Remove-Item -Path ".git/worktrees/review-pr-<PR_ID>" -Recurse -Force -ErrorAction SilentlyContinue }
   git worktree prune
   ```
3. Merge the PR using a standard merge commit (never squash or rebase):
   ```bash
   # Ubuntu 26.04 LTS (Bash)
   gh pr merge <PR_ID> --merge --delete-branch
   ```
   ```powershell
   # Windows 11 (PowerShell)
   gh pr merge <PR_ID> --merge --delete-branch
   ```
4. Synchronize `main`, delete the local feature branch, run final validation on `main`, and verify the linked issue is `CLOSED`:
   ```bash
   # Ubuntu 26.04 LTS (Bash)
   git checkout main
   git pull origin main
   git branch -D <headRefName> || true
   python3 tests/validate_repository.py
   ```
   ```powershell
   # Windows 11 (PowerShell)
   git checkout main
   git pull origin main
   git branch -D <headRefName> 2>$null
   python tests/validate_repository.py
   ```
