# ARKLAND Development Quality Rules

## Permanent Quality Rules

These rules apply to ALL development tasks in the ARKLAND repository.

### 1. Code Quality Standards
- All code must pass static analysis (Pyright, Ruff, Mypy where applicable)
- Zero tolerance for `type: ignore` without justification comment
- All functions must have type hints
- All public APIs must have docstrings
- No `Any` types without justification

### 2. Testing Requirements
- Unit tests required for all new functionality
- Integration tests for cross-component changes
- Regression tests for bug fixes
- Tests must pass before any commit
- Minimum 80% coverage for new code

### 3. Architecture Principles
- Separation of concerns: UI, business logic, data access
- Dependency injection over global state
- Event-driven architecture for async operations
- Circuit breakers for external dependencies
- Graceful degradation over hard failures

### 4. Security
- No hardcoded secrets, tokens, or passwords
- All external inputs validated and sanitized
- RCON passwords never logged
- Tokens stored in encrypted credential vault

### 5. Observability
- Structured logging with correlation IDs
- Metrics for all critical paths
- Health checks for all services
- Audit trail for all destructive operations

### 5. VS Code Diagnostics
- Zero errors in Problems panel before commit
- Warnings must have justification or be fixed
- Run `Ctrl+Shift+P` → "Developer: Reload Window" after changes
- Run `Python: Run All Tests` before push

### 6. Documentation
- Update AGENTS.md when new patterns established
- Update CLAUDE.md when architecture changes
- Changelog entries for all user-facing changes
- Architecture decision records for major changes

### 7. Rollback Strategy
- Every deployment must have rollback plan
- Database migrations must be reversible
- Config changes must be backward compatible
- Feature flags for risky deployments

## Multi-agent and release workflow

- The coordinating agent remains accountable for integration, evidence, and the final release gate. When using workers, assign disjoint responsibilities and do not let multiple workers mutate the same files or compile the same plugin concurrently.
- Keep C++ plugin builds serial. Use `scripts/run_plugin_build.ps1` to create a per-plugin exclusive lock, persistent log, and result JSON containing the process exit code. A pre-existing DLL is never evidence of a successful build; a build failure blocks packaging that plugin.
- Each build report records plugin/version, exact build command, exit code, log/result paths, output DLL size/hash, configuration/manifest state, and any runtime-only checks still pending.
- Tests that inspect manager state must redirect all filesystem state to pytest temporary directories. Never access or mutate the operator's real AppData/production state from automated tests.
- Keep production actions separate from code/release work. Database writes/migrations, server installs or updates, service starts/restarts, destructive cleanup, registry cleanup, and overwriting live configuration require explicit scope-specific authorization. A release authorization alone is not authorization to install it on active servers.
- Remote audits are read-only unless the task explicitly authorizes a bounded operation. Authorized backups must use newly created, timestamped destinations independent of the source, preserve originals, and record size plus SHA-256 for every copy.
- Maintain a dated continuity report for long-running work: completed checks, in-progress process/log identifiers, failures, unresolved gates, and prohibited actions. Do not label partial output as a passing full suite or successful publication.
- Persistent task-role definitions and release/audit safeguards are documented in [docs/ARKLAND_MULTI_AGENT_WORKFLOW.md](docs/ARKLAND_MULTI_AGENT_WORKFLOW.md). Keep dated operational evidence in a separate continuity report and do not publish host details, backup locations, or infrastructure fingerprints.

## Recovery Phase 1 policies (approved 2026-12-21, unpublished recovery work)

Source: operator prompt in [docs/PROMPTS/FASE_01_PLANO_DE_RECUPERACAO_E_INTEGRIDADE.md](docs/PROMPTS/FASE_01_PLANO_DE_RECUPERACAO_E_INTEGRIDADE.md). Evidence and limitations: `docs/audits/ARKLAND_RECOVERY_PHASE_01.md`. These rules add to the sections above; where one conflicts with an older rule, see "Open conflicts for the operator" below. A rule is only "enforced" when a mechanism is named; documentation alone is not enough.

### 8. Git continuity and preservation of work
- Never publish from a branch whose ancestry to `origin/main` is not proven. `scripts/check_release_continuity.py` (modes `release`, `ci`, `pre-push`, `audit`) is read-only and fail-closed: stale/unreachable remote ref, missing ancestry, unreconciled divergence, reused version, moved or inconsistent tag, dirty tree, merge/rebase in progress or an active agent lock all BLOCK.
- Force-push, branch deletion, history rewrite, `git clean`, `git reset --hard`, `git gc`, `git prune`, and deleting branches, stashes, worktrees or historical files require explicit operator authorization. Never discard work done by another session.
- Before any risky operation, preserve first: permanent refs under `refs/preserve/` for orphan commits and stashes, plus an independent `git bundle` whose recovery was proven in a temporary repository. A ref or stash alone is not a backup.
- Local hooks (`.githooks/pre-push`, installed by `scripts/install_git_hooks.ps1`) can be bypassed with `--no-verify`. They are NOT protection against remote overwrite; that depends on GitHub settings (proposal in `docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md`, not applied).

### 9. Test isolation (credentials and real data)
- Tests must never touch the operator's real AppData, profile, SSH keys, credential files, databases, server directories, Discord or external networks. `python -m pytest` loads `ark_test_isolation.plugin` (via `pytest.ini`) before any conftest: exclusive sandbox, scrubbed environment, active guard for writes, network, subprocesses and server/service commands. If isolation cannot be established the session aborts (fail-closed).
- Do not run `pytest --noconftest -o addopts=` or otherwise remove the plugin. Before running any suite by hand, also redirect `APPDATA`, `LOCALAPPDATA`, `USERPROFILE`, `HOME`, `TEMP` and `TMP` to an empty temporary directory.
- The guard prevents accidents; it is not a security sandbox. Tests that fail because of the guard are real defects to fix in the test, not reasons to disable the guard.
- Use sentinel files and fake credentials (`FAKE-NOT-A-SECRET-0001`) to validate protections, never the operator's data.

### 10. Credential safety
- Never print, log, copy into reports, commit, upload or restore credential values (API keys, tokens, RCON/MySQL passwords, `WebApiKey`). Reports state only present / absent / empty / structurally invalid / not verifiable.
- Never rotate or restore credentials without specific authorization. If exposure is suspected, report that rotation is needed; do not perform it.
- `scripts/check_secrets.py` (pre-commit hook and release gate) blocks real configuration files and secret-shaped values. `.gitignore` does not protect files already tracked: tracked operational configs are listed in `docs/audits/CREDENTIAL_PROTECTION.md`.

### 11. Versioning, changelog, traceability and release gates
- Official version stays as released. Recovery work is recorded in `docs/RECOVERY_CHANGELOG.md` (not an official changelog, not a release). Never reuse a published version, recreate historical tags, or rewrite history to simulate consistency; document historical inconsistencies instead.
- A release must be traceable: version, commit, tree, tag, changelog, build configuration, dependencies, binaries, installers and validation reports. `scripts/release_manifest.py` records versions, commit/tree, tool versions and SHA-256 of artifacts and blocks a reused version, a dirty tree or a binary whose hash differs from the manifest.
- Every changelog entry needs a commit, test or behavioral evidence (`scripts/check_changelog_evidence.py`). Existence of a file or symbol does not prove functional equivalence; that stays a human review.
- `scripts/check_release_gates.py` orchestrates continuity, secrets, changelog, test integrity, static baseline, strict-zero, full suite, plugin builds and manifest. Missing script, output or evidence is a FAIL. The gates only block; they never publish. See `docs/audits/RELEASE_GATES.md`.

### 12. Regression protection and static analysis
- Changes that weaken tests (deleted tests, fewer assertions, new skip/xfail, looser tolerances, suppressed errors, suites removed from the pipeline) must carry a justification and review evidence (`scripts/check_test_integrity.py`, `docs/audits/test_change_justifications.json`, `Test-Change:` trailer). Legitimate test changes are not blocked.
- The final policy is zero legitimate errors in static analysis, compilation and validation. Until then `scripts/static_analysis_baseline.py` tracks the current counts and blocks any increase or new diagnostic; the baseline does not approve existing errors. `--strict-zero` is the definitive release block. Do not use blanket suppressions, artificial exclusions, disabled rules or typing changes made only to hide diagnostics.

### 13. Multi-agent coordination
- At most three concurrent subagents. One session owns each area; scopes are explicit and disjoint; each agent uses its own worktree and an identifiable branch; commits are small and thematic. Start/end of tasks and the files being changed are registered with `scripts/agent_task_registry.py` (policy: `docs/AGENT_COORDINATION.md`).
- Check for conflicts before integration. Preserve interrupted work. Never assume files changed by another session are disposable. An area is not complete if its subagent was interrupted before delivering evidence; the coordinating agent reproduces critical validations and owns the final delivery.
- Independent review is required before approval. Record agent limits and interruptions in the continuity report.

### 14. Authorization of critical operations
- Merge to `main`, push, release generation, version changes, installers, deploy, plugin updates in production, restarts, real-database writes, production configuration changes and SSH access each need specific operator authorization. One approval does not extend to the next step. Evidence of validation (commands, results, logs) is mandatory before any "done" claim; partial or interrupted runs are reported as such.

### Open conflicts for the operator
1. "Zero errors in the Problems panel before commit" (section 5) and "Tests must pass before any commit" (section 2) cannot be met today: static analysis has thousands of existing diagnostics and some existing tests fail. Interim rule enforced by the gates: no increase and no new diagnostics, with strict-zero blocking release. Decision needed on when to make zero mandatory for commits.
2. "Minimum 80% coverage for new code" has no enforcing mechanism yet.
3. "Run `Python: Run All Tests` before push" must use the isolated runner described in section 9, never an unisolated IDE run.
4. Section numbering above already repeats "5."; renumbering was left untouched to avoid silent edits.
