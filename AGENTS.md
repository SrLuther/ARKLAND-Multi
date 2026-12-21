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
- Tests must pass before any commit (final policy; during recovery see section 15)
- Minimum 80% coverage for new code (target kept; measurement and its limits: section 17)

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

### 5A. VS Code Diagnostics
(Renumbered from a second "5." to keep sections 6-14 and their cross-references stable; no rule was removed.)
- Zero errors in Problems panel before commit (final policy; the temporary recovery exception is section 15)
- Warnings must have justification or be fixed
- Run `Ctrl+Shift+P` → "Developer: Reload Window" after changes
- Before push, run the whole suite ONLY through the official isolated runner (`python scripts/run_tests_isolated.py`, section 18). The IDE command `Python: Run All Tests` and a bare `pytest` run are not official and produce no evidence.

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

## Recovery Phase 1.1 governance (operator decisions of 2026-12-21, unpublished recovery work)

Source: operator prompt in [docs/PROMPTS/FASE_01_1_CONSOLIDACAO_HOMOLOGACAO_E_FORTALECIMENTO_DAS_PROTECOES.md](docs/PROMPTS/FASE_01_1_CONSOLIDACAO_HOMOLOGACAO_E_FORTALECIMENTO_DAS_PROTECOES.md) (decisions 14.1-14.7). These sections add to sections 1-14 and do not replace them. They resolve the conflicts that were listed as "Open conflicts" in Phase 1.

### 15. Temporary recovery commit policy (valid ONLY during the recovery plan)
- Local recovery commits may be made even while pre-existing static-analysis diagnostics or pre-existing test failures remain, but only if the commit: introduces no new legitimate error; introduces no new known functional failure; does not reduce test effectiveness; does not compromise isolation; hides no existing problem; has a delimited scope; carries evidence; and is identified as unpublished recovery work (message/trailer such as `phase 1.1, unpublished`).
- This exception is temporary and is NOT approval of the existing errors. It does not apply to release, tag, push or publication. Its end condition (date or milestone) is still to be set by the operator (see "Open conflicts").
- Enforced by: `scripts/static_analysis_baseline.py` (no increase; `compare` blocks any NEW diagnostic individually), `scripts/check_test_integrity.py`, `scripts/validator_integrity.py`. Not enforced by a commit hook in the shared repositories (hooks are not installed there; section 8).

### 16. Definitive release policy (not relaxed to fit the current state)
- Zero legitimate static-analysis errors; zero compilation errors; required suites passing (isolated runner evidence); skipped tests justified; valid manifest; proven Git continuity; consistent changelog; evidence bound to the evaluated commit/tree AND to the validators that judged it (`scripts/validator_integrity.py`); independent review; express operator authorization.
- `scripts/check_release_gates.py` (modes `release`/`prepare`) enforces the automatable items and is fail-closed. Gates never publish. Freshness of the remote ref is only provable with remote access, which the recovery phases do not use: offline gate runs therefore BLOCK release by design (`--remote-proof offline`, the default).
- Independent review is self-declared locally (`docs/audits/protection_change_register.json`); real enforcement needs GitHub (CODEOWNERS/required reviews), which is pending authorization.

### 17. Test coverage (target 80%)
- The 80% target for new code is kept. A coverage percentage may only be reported when it comes from a reproducible measurement (tool, version, command, scope, exclusions recorded). Never invent percentages; never exclude components to raise it; absence of a trustworthy measurement is NOT automatic approval.
- Status on 2026-12-21: BLOCKED. `coverage`/`pytest-cov` are not installed in the local interpreter and installing them needs network/authorization. No coverage measurement exists, so the rule is documented but not enforced (see matrix).

### 18. Official test execution
- Every official test run uses `python scripts/run_tests_isolated.py [--suite tests|arkshop|all] [--evidence-out PATH] [-- <allowed pytest args>]`. It refuses arguments that disable the guard (`--noconftest`, `-o addopts=`, ...), proves the guard is active, and writes the evidence consumed by the release gates.
- Replace any "Run All Tests"/`pytest` instruction with the runner. Running `python -m pytest` by hand (guard still loaded through `pytest.ini`) is allowed only for local development and never counts as evidence. The runner limits are documented in its docstring and are not an operating-system sandbox.

### 19. Agent coordination (restated decisions)
- At most three concurrent subagents; disjoint file scopes; activity recorded with `scripts/agent_task_registry.py`; interrupted work is preserved; never discard work by other sessions; independent review before approval; the coordinating agent owns the final delivery and reproduces the critical validations itself. Details: `docs/AGENT_COORDINATION.md`.
- Validators and their evidence are protected by `scripts/validator_integrity.py`: a change to a critical file (list in `docs/audits/validator_integrity_manifest.json`) needs a reviewed entry in `docs/audits/protection_change_register.json` and a renewed trust anchor. Agents must not edit validators and the manifest/anchor in the same unreviewed step.

### 20. Enforcement matrix (documentation alone is not protection)
Legend: yes / no / partial. "Active" = observed working in the shared repositories today. Statuses are claims of the implementing agent unless the principal agent's report says it reproduced them.

| Rule | Documented | Implemented | Tested | Effectively active | Needs authorization | Needs human review |
|---|---|---|---|---|---|---|
| 1 Type hints/docstrings/no `Any` | yes | partial (tracking only) | yes (baseline) | partial: release gate only | no | yes |
| 1 No new `type: ignore`/`noqa` hiding errors | yes | partial (`check_test_integrity`, config checks) | yes | partial: release gate | no | yes |
| 2 Tests must pass before commit | yes | no for commits (release gate only) | n/a | no (temporary exception, section 15) | no | yes |
| 2 Coverage >= 80% | yes | no (BLOCKED, section 17) | no | no | tool install | yes |
| 2 Test-weakening detection | yes | yes (`check_test_integrity`) | yes | partial: release gate; hook not installed | no | yes |
| 3 Architecture principles | yes | no | no | no | no | yes |
| 4 No secrets / RCON passwords never logged | yes | yes (`check_secrets`) | yes | partial: release gate; pre-commit hook not installed in shared repos | hook install in shared repos | yes |
| 4 Tokens in an encrypted vault | yes | no | no | no | rotation/remediation | yes |
| 5 Observability | yes | no | no | no | no | yes |
| 5A Zero Problems-panel errors | yes | partial (baseline blocks increases) | yes | partial: release gate | no | yes |
| 6 Documentation/changelog | yes | yes (`check_changelog_evidence`) | yes | partial: release gate | no | yes |
| 7 Rollback strategy | yes | no | no | no | no | yes |
| 8 Git continuity | yes | yes (`check_release_continuity`) | yes | partial: release gate; pre-push hook not installed | hook install; remote proof | yes |
| 8 Force-push/delete/history rewrite prevention on the remote | yes | no | no | no | GitHub rulesets (pending) | yes |
| 9 Test isolation | yes | yes (`ark_test_isolation`, `run_tests_isolated.py`) | yes | yes when run through `pytest.ini`/runner; not OS sandbox | no | yes |
| 10 Credential safety | yes | partial | yes | partial | rotation | yes |
| 11 Manifest/traceability | yes | yes (`release_manifest`) | yes | partial: release gate | no | yes |
| 12 Static baseline (individual) | yes | yes (`static_analysis_baseline.py compare`) | yes | partial: manual/release | no | yes |
| 13 Agent coordination | yes | partial (cooperative registry) | yes | partial | no | yes |
| 14 Authorization of critical operations | yes | no (cannot be automated) | n/a | n/a | yes, each step | yes |
| Validator integrity / evidence binding | yes | yes (`validator_integrity.py`) | yes (adversarial) | NO until the principal creates the trust anchor | anchor creation | yes (independent review is self-declared) |
| Local hooks | yes | yes | yes (disposable repos) | NO (not installed in real repos) | install in shared repos | yes |

### Open conflicts for the operator (not covered by the decisions above)
1. End condition of the temporary exception in section 15 (date/milestone) and whether recovery commits must still pass `check_secrets` and the static no-increase check through installed hooks.
2. Coverage (section 17): authorization to install `coverage`/`pytest-cov` (or a vetted offline wheel) and a decision on how "80% for new code" is measured (diff coverage vs. whole-file).
3. Section 4 says tokens live in an encrypted credential vault, while tracked operational configs contain credentials (see `docs/audits/CREDENTIAL_PROTECTION.md`): rule and practice conflict until remediation is authorized.
4. Who counts as an "independent reviewer" when the only humans are the operator and the agents are automated: the register records reviewer != author, but this is self-declared. Define the reviewer roster.
5. Renumbering: the duplicated "5." became "5A" to avoid breaking references to sections 6-14; a full renumbering is possible if the operator prefers it.
6. `CLAUDE.md` is referenced by section 6 but does not exist in this repository.
7. Installing the local hooks in shared repositories/worktrees (`core.hooksPath`, relative vs absolute path, `.gitattributes` with `eol=lf` for `.githooks/*`) needs specific authorization.
8. The next official version number after the reused 1.12.58 (release gates block reuse).
9. Rules 3, 5 and 7 (architecture, observability, rollback/feature flags) are not automatable; confirm they remain review-only.
