---
name: Git Workflow Rules
description: Rules for Git worktree isolation, branch naming, clean working tree verification, and Dual-OS worktree/branch cleanup.
trigger: always_on
---

# Git Workflow Rules

When working on `ogs-frozen-stacks`, follow these Git workflow rules to prevent merge conflicts, file locks, and orphaned branches:

1. **Use Git Worktrees (Never Work Directly on `main`)**:
   - Instead of checking out feature or fix branches directly in the main repository root (`<repo_root>`), **ALWAYS** use isolated Git worktrees inside `.worktrees/`.
   - First, fetch the latest remote changes:
     ```bash
     # Ubuntu 26.04 LTS (Bash)
     git fetch origin
     ```
     ```powershell
     # Windows 11 (PowerShell)
     git fetch origin
     ```
   - Create your worktree based on `origin/main` (use `fix/issue-<number>-<short-description>`, `feature/issue-<number>-<short-description>`, or `docs/issue-<number>-<short-description>`):
     ```bash
     # Ubuntu 26.04 LTS (Bash)
     git worktree add .worktrees/issue-<number> -b feature/issue-<number>-<short-description> origin/main
     ```
     ```powershell
     # Windows 11 (PowerShell)
     git worktree add .worktrees/issue-<number> -b feature/issue-<number>-<short-description> origin/main
     ```
   - For reviewing a remote PR when `.worktrees/issue-<number>` does not already exist locally:
     ```bash
     # Ubuntu 26.04 LTS (Bash)
     git worktree add .worktrees/review-pr-<pr_number> <remote-branch-name>
     ```
     ```powershell
     # Windows 11 (PowerShell)
     git worktree add .worktrees/review-pr-<pr_number> <remote-branch-name>
     ```
   - Run all validation commands and commits inside that worktree directory.

2. **Clean Working Tree Check & Line Endings**:
   - Ensure `.gitattributes` LF rules are respected across `.json`, `.py`, `.sh`, `.yml`, `.yaml`, and `.md` files.
   - After running `git commit` and BEFORE pushing or creating a Pull Request, run `git status` inside the worktree.
   - Confirm there are **no modified files** and **no untracked files** remaining (delete temporary scratch files such as `pr_body.md` and `issue_body.md` immediately after use).

3. **Complete Worktree & Branch Cleanup (Dual-OS Lock Safe)**:
   - Worktrees and temporary local branches must never be left lingering after a PR is merged or a task is finished.
   - **CRITICAL:** Never pass PowerShell flags such as `-ErrorAction SilentlyContinue` to external `git` CLI commands (`git worktree remove`, `git branch -D`). Use `2>$null` for external commands in PowerShell, and use `-ErrorAction SilentlyContinue` only on native PowerShell cmdlets (`Remove-Item`).
   - **Ubuntu 26.04 LTS (Bash):**
     ```bash
     cd "$(git rev-parse --show-toplevel)"
     git worktree remove .worktrees/issue-<number> --force || true
     git worktree remove .worktrees/review-pr-<pr_number> --force || true
     rm -rf .worktrees/issue-<number> .worktrees/review-pr-<pr_number>
     git worktree prune
     git checkout main
     git pull origin main
     git branch -D <branch-name> || true
     ```
   - **Windows 11 (PowerShell):**
     *(If read-only Git object or index locks prevent removal on Windows, also remove `.git/worktrees/issue-<number>` or `.git/worktrees/review-pr-<pr_number>` before pruning.)*
     ```powershell
     Set-Location (git rev-parse --show-toplevel)
     git worktree remove .worktrees/issue-<number> --force 2>$null
     git worktree remove .worktrees/review-pr-<pr_number> --force 2>$null
     if (Test-Path ".worktrees/issue-<number>") { Remove-Item -Path ".worktrees/issue-<number>" -Recurse -Force -ErrorAction SilentlyContinue }
     if (Test-Path ".worktrees/review-pr-<pr_number>") { Remove-Item -Path ".worktrees/review-pr-<pr_number>" -Recurse -Force -ErrorAction SilentlyContinue }
     if (Test-Path ".git/worktrees/issue-<number>") { Remove-Item -Path ".git/worktrees/issue-<number>" -Recurse -Force -ErrorAction SilentlyContinue }
     if (Test-Path ".git/worktrees/review-pr-<pr_number>") { Remove-Item -Path ".git/worktrees/review-pr-<pr_number>" -Recurse -Force -ErrorAction SilentlyContinue }
     git worktree prune
     git checkout main
     git pull origin main
     git branch -D <branch-name> 2>$null
     ```
