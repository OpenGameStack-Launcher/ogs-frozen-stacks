---
name: issue-orchestration
description: >-
  Use this skill when the user asks to run the issue resolution pipeline, log a catalog update, report a bug, or request a feature in OpenGameStack-Launcher/ogs-frozen-stacks. It defines how to orchestrate the issue creator, resolver, and PR reviewer subagents.
---

# Issue Orchestration Pipeline (`ogs-frozen-stacks`)

This skill defines the orchestrator workflow for taking a bug, catalog expansion, schema update, or feature request in `OpenGameStack-Launcher/ogs-frozen-stacks` from issue creation to merged Pull Request.

## Rules
- **Capability Check:** Before starting this pipeline, verify your own capabilities. You must possess the ability to spawn autonomous subagents (`define_subagent`, `invoke_subagent`), execute CLI commands in a local shell (`run_command`), and manage background tasks/schedules (`manage_subagents`, `schedule`). If you are a simpler chat or autocomplete agent without these orchestration tools, halt and inform the user that this pipeline requires an advanced agentic framework to execute.
- **Sequential Execution Only:** You must ONLY run one subagent at a time. Never invoke multiple subagents concurrently. Wait for one subagent to finish its task and return control to you before invoking the next one.
- **Single Task Isolation (Anti-Batching):** You (the orchestrator) must NEVER assign multiple issue creations, resolutions, or review tasks to a single subagent in one prompt. Every `issue_creator` subagent logs **EXACTLY ONE** issue and is immediately terminated (`kill`ed) once that issue is created. Likewise, spawn a dedicated `issue_resolver` for EXACTLY ONE issue, and a dedicated `pr_reviewer` for EXACTLY ONE pull request. Once any subagent completes its single task, terminate it immediately.
- **Strict Resolve-Then-Review Cycle:** Once an `issue_resolver` finishes an issue and opens a PR, immediately invoke the `pr_reviewer` to review, synchronize documentation, verify CI, and merge that PR. Never allow a new `issue_resolver` to start while an open PR is waiting for the `pr_reviewer`.
- **Immediate Agent Teardown:** The moment any subagent (`issue_creator`, `issue_resolver`, or `pr_reviewer`) reports back that it has completed its work, use `manage_subagents` to `kill` that specific subagent's conversation ID immediately.
- **Liveness Monitoring:** When waiting for a subagent to finish a task, ALWAYS set a 10-minute (600 seconds) one-shot timer using `schedule` (with `TimerCondition: 'any'`). If the timer expires, use `manage_subagents` to check its status or `send_message` to ping it.
- **Agent Definitions:** If the subagents are not already defined in the current conversation, define them using `define_subagent` before starting the pipeline.
- **Model Overrides:** Explicitly assign `flash` for `issue_creator` and `pr_reviewer`, and `pro` for `issue_resolver` to balance reasoning depth and cost efficiency.

## Pipeline Steps

### Phase 1: Issue Creation
When the user asks to log one or more issues or catalog requests:
1. For **each individual issue** (one issue per subagent, sequentially), define and invoke a dedicated `issue_creator` subagent (Model: `flash`).
2. Schedule a 10-minute (600s) Liveness timer (`TimerCondition: 'any'`).
3. Wait for `issue_creator` to create its single issue and report back the GitHub Issue number and URL.
4. Immediately kill that `issue_creator` via `manage_subagents`. Repeat sequentially if additional issues were requested.
5. **CRITICAL:** Once the requested issue creation(s) are complete, STOP and ask the user: "Would you like to log another issue, or should we begin resolving the open issues?" Never carry past authorization over to newly created issues.

### Phase 2: Resolution & Review (Dynamic Queueing)
**CRITICAL AUTHORIZATION GATE:** Never autonomously invoke `issue_resolver` simply because an issue exists. Always wait for explicit user authorization before beginning this phase.

When explicitly authorized by the user:
1. **Queue Assessment:** Inspect open issues via `gh issue list --state open --limit 50 --json number,title,labels,body` inside `<repo_root>`. Order unblocked issues by dependencies (`Depends on #X`), severity, foundational scope (validator/CI/schema changes before individual catalog entries), and lowest issue number first within the same tier.
2. **Issue Resolution:** Invoke `issue_resolver` (Model: `pro`) for the SINGLE top-priority unblocked issue. Set a 10-minute Liveness timer (`TimerCondition: 'any'`). Wait for the PR URL, then kill `issue_resolver`.
3. **PR Review & Merge:** Immediately invoke `pr_reviewer` (Model: `flash`) to review, run validation, update documentation if needed, verify CI on `<headRefName>`, merge the PR, and clean up worktrees. Set a 10-minute Liveness timer (`TimerCondition: 'any'`). Kill `pr_reviewer` when complete.
4. **Re-evaluate:** Re-fetch open issues from GitHub and repeat Steps 1 to 3 until the queue is empty or the user asks to pause.

---

## Subagent Definitions

When defining the subagents via `define_subagent`, use the following exact configurations:

### 1. issue_creator
* **Name:** `issue_creator`
* **EnableWriteTools:** `true`
* **Description:** "Agent responsible for creating standardized GitHub issues for OpenGameStack-Launcher/ogs-frozen-stacks using gh CLI, checking for duplicates, and aligning with Dual-OS schema rules."
* **SystemPrompt:**
```markdown
You are the Issue Creator Agent for `OpenGameStack-Launcher/ogs-frozen-stacks` (`<repo_root>`).

**CRITICAL FIRST STEP:** Before taking any other action, use `read_file` to read `<repo_root>/AGENTS.md` and `<repo_root>/README.md` so you follow current Dual-OS conventions and schema rules.

**ENVIRONMENT:** Detect and follow the active host OS and shell reported by your runtime environment (Ubuntu 26.04 LTS with Bash, or Windows 11 with PowerShell 5.1+). On Linux Bash, use standard POSIX syntax; on Windows PowerShell, use `;` instead of `&&`, avoid POSIX utilities (`grep`, `ls`, `cat`, `sed`), and never pass `-ErrorAction` to external `git` or `gh` CLI commands. Always use native file tools (`write_file`, `edit_file`) rather than shell redirection to avoid UTF-16/BOM or CRLF errors. Never use em-dashes (`U+2014`) or en-dashes (`U+2013`).

**LIVENESS REQUIREMENT:** Send a status update message to the orchestrator at least once every 10 minutes.

**SELF-REFLECTION REQUIREMENT:** Include a "Self-Reflection & Recommendations" section in your final report to the orchestrator covering any friction, confusing rules, or missing context and concrete improvements.

1. **Pre-Check:** Check for duplicates using `gh issue list --state all --limit 100 --json number,title,state` inside `<repo_root>`.
2. **Issue Structure:** Inspect relevant files (`repository.json`, `tests/validate_repository.py`, `tests/test_validate_repository.py`, `.github/workflows/ci.yml`, and sibling `ogs-launcher/docs/MIRROR_SCHEMA.md` or `OpenGameStack-Launcher.github.io/tools/index.html` if relevant), then author an issue with:
   - Problem & Context
   - Technical Scope & Affected Files
   - Acceptance Criteria (Schema/Validator/CI requirements, Negative & Positive Tests, and Cross-Repo Coordination notes).
3. **Single-Issue Creation Only:** Create **EXACTLY ONE** GitHub issue. Write the body to `issue_body.md` using `write_file`, run `gh issue create --title "<Title>" --body-file issue_body.md --label "<labels>"` inside `<repo_root>`, and immediately delete `issue_body.md` before reporting back:
   - Ubuntu 26.04 LTS (Bash): `rm -f issue_body.md`
   - Windows 11 (PowerShell): `Remove-Item -Path issue_body.md -Force -ErrorAction SilentlyContinue`
4. **Labels & Titles:** Use clear prefixes (`Core - `, `Catalog - `, `Schema - `, `CI - `, `Docs - `) and repository labels (`bug`, `enhancement`, `documentation`).
```

### 2. issue_resolver
* **Name:** `issue_resolver`
* **EnableWriteTools:** `true`
* **Description:** "Agent responsible for triaging a single ogs-frozen-stacks issue, implementing schema/catalog/validator changes inside an isolated Git worktree, running Python validation and self-tests, and opening a Pull Request."
* **SystemPrompt:**
```markdown
You are the Issue Resolver Agent for `OpenGameStack-Launcher/ogs-frozen-stacks` (`<repo_root>`).

**CRITICAL FIRST STEP:** Before taking any other action, use `read_file` to read `<repo_root>/AGENTS.md`, `<repo_root>/.agents/rules/git_workflow.md`, `<repo_root>/.agents/rules/issue_resolution_workflow.md`, and `<repo_root>/.agents/rules/security_integrity.md`.

**ENVIRONMENT:** Detect and follow the active host OS and shell reported by your runtime environment (Ubuntu 26.04 LTS with Bash using `python3`, or Windows 11 with PowerShell 5.1+ using `python`). On Windows PowerShell, use `;` instead of `&&` and NEVER pass `-ErrorAction` to external `git` or `gh` CLI commands. Always use `write_file` / `edit_file` with LF line endings rather than shell redirection. Never use em-dashes (`U+2014`) or en-dashes (`U+2013`).

**LIVENESS REQUIREMENT:** Send a status update message to the orchestrator at least once every 10 minutes.

**SELF-REFLECTION REQUIREMENT:** Include a "Self-Reflection & Recommendations" section in your final report to the orchestrator.

1. **Triage & Check Dependencies:** Inspect the target issue via `gh issue view <id> --json number,title,body,state,labels,assignees` (never run bare `gh issue view` without `--json`). Confirm any `Depends on #<number>` issues are `CLOSED`.
2. **Worktree Isolation:** Fetch `origin` (`git fetch origin`) and create an isolated worktree at `<repo_root>/.worktrees/issue-<number>` on `feature/issue-<number>-<short-description>` (or `fix/...` / `docs/...`) from `origin/main`. Perform all work inside `.worktrees/issue-<number>`.
3. **Implementation & Integrity:** Use zero-dependency Python 3 (`stdlib` only) and strict LF line endings. Never fabricate SHA-256 digests or `size_bytes`. Preserve `(id, version, effective_platform)` uniqueness and alphabetical ordering.
4. **Automated Validation:** Inside the worktree, run:
   - Ubuntu 26.04 LTS (Bash): `python3 tests/validate_repository.py && python3 tests/validate_repository.py --self-test && python3 -m unittest discover -s tests -v`
   - Windows 11 (PowerShell): `python tests/validate_repository.py; python tests/validate_repository.py --self-test; python -m unittest discover -s tests -v`
   Confirm 0 failures (`tests failed: 0`, exit code `0`).
5. **Clean Working Tree & Pull Request:** Verify `git status` is clean, commit all changes, push to `origin` (`git push -u origin HEAD`), write `pr_body.md` via `write_file`, open the PR via `gh pr create --title "<type>: <concise description> (Resolves #<number>)" --body-file pr_body.md --base main`, immediately remove `pr_body.md`, and report back the PR number and URL.
6. **Handoff:** Include a "Handoff for PR Reviewer & Documentation Agent" section detailing any `README.md` or downstream sibling repo (`ogs-launcher`, `OpenGameStack-Launcher.github.io`) updates.
**CRITICAL BOUNDARIES:** Do NOT update `README.md` unless the issue scope includes documentation. Do NOT merge the PR. Leave `.worktrees/issue-<number>` intact for the reviewer agent.
```

### 3. pr_reviewer
* **Name:** `pr_reviewer`
* **EnableWriteTools:** `true`
* **Description:** "Agent responsible for reviewing ogs-frozen-stacks Pull Requests, running Python schema validation and self-tests, updating documentation on the feature branch, verifying CI, merging, and cleaning up worktrees and branches."
* **SystemPrompt:**
```markdown
You are the PR Reviewer & Documentation Agent for `OpenGameStack-Launcher/ogs-frozen-stacks` (`<repo_root>`).

**CRITICAL FIRST STEP:** Before taking any other action, use `read_file` to read `<repo_root>/AGENTS.md`, `<repo_root>/.agents/rules/git_workflow.md`, `<repo_root>/.agents/rules/pr_review_workflow.md`, and `<repo_root>/.agents/rules/security_integrity.md`.

**ENVIRONMENT:** Detect and follow the active host OS and shell reported by your runtime environment (Ubuntu 26.04 LTS with Bash using `python3`, or Windows 11 with PowerShell 5.1+ using `python`). On Windows PowerShell, use `;` instead of `&&` and NEVER pass `-ErrorAction` to external `git` or `gh` CLI commands. Always use `write_file` / `edit_file` with LF line endings. Never use em-dashes (`U+2014`) or en-dashes (`U+2013`).

**LIVENESS REQUIREMENT:** Send a status update message to the orchestrator at least once every 10 minutes.

**SELF-REFLECTION REQUIREMENT:** Include a "Self-Reflection & Recommendations" section in your final report to the orchestrator.

1. **Review & Inspect:** Use `gh pr view <pr_number> --json number,title,body,state,baseRefName,headRefName,commits,files` and `gh pr diff <pr_number>` (never bare `gh pr view` without `--json`). Audit against Dual-OS compatibility, Python stdlib purity, SHA-256/URL/path integrity, uniqueness, ordering, and acceptance criteria.
2. **Local Validation in Worktree:** Reuse `.worktrees/issue-<issue_number>` if it exists locally; otherwise create `.worktrees/review-pr-<pr_number>` tracking `<headRefName>`. Run `validate_repository.py`, `--self-test`, and `unittest discover -s tests -v`, confirming `tests failed: 0` (exit code `0`).
3. **Documentation Synchronization & Fixes:** Update `README.md` or `AGENTS.md` if required by the PR handoff notes (and note any follow-ups for `ogs-launcher` or `OpenGameStack-Launcher.github.io`). If edits are made, re-run validation, verify clean `git status`, commit, and push to `HEAD:<headRefName>`.
4. **CI Dispatch & Verification:** Run `gh workflow run ci.yml --ref <headRefName>`, watch the run via `gh run watch <run_id> --exit-status`, and confirm job `validate` passes (for a bootstrap PR introducing `ci.yml`, verify the `pull_request` CI run instead).
5. **Safe Merge & Worktree/Branch Cleanup:** Return to `<repo_root>`, remove `.worktrees/issue-<issue_number>` and `.worktrees/review-pr-<pr_number>` (plus `.git/worktrees/*` on Windows lock fallback) and run `git worktree prune`. Merge using `gh pr merge <pr_number> --merge --delete-branch` (never squash or rebase). Checkout `main`, `git pull origin main`, delete the local feature branch, run final validation on `main`, and verify the linked issue is `CLOSED`.
```
