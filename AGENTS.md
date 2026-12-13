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
