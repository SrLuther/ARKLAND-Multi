# ARKLAND multi-agent workflow

This file records repository-level role boundaries for long-running audits and releases. The coordinator remains responsible for reviewing all evidence and deciding whether a release gate is satisfied.

## Roles

| Role | Scope | Must not |
| --- | --- | --- |
| Coordinator | Maintain task state, resolve cross-cutting issues, review reports, own release gates and final publication | Treat a worker report as a substitute for final verification |
| Infrastructure auditor | Read SSH instructions, inspect hosts/maps/services/logs, preserve evidence, perform only explicitly authorized bounded backups | Delete, rebuild, restart, install, change live configuration, touch databases, or experiment on protected hosts |
| Plugin build auditor | Inventory first-party plugins; build one plugin at a time; capture exit status, persistent logs, DLL hashes, versions, dependencies, and manager/release integration | Overlap builds, change unrelated sources/releases, or accept an old binary after a failed build |
| Integration QA auditor | Run isolated test suites, syntax/type/import checks, inspect chat/site/Discord/gateway flows, and report simulated versus live coverage | Use operational AppData, modify live databases, or claim online/game validation from simulation |

Use at most three workers plus the coordinator for this workflow. Give each worker one bounded scope. If a worker's finding crosses scopes, report it to the coordinator rather than making an overlapping edit.

## Build and test evidence

1. Build each plugin serially through `scripts/run_plugin_build.ps1`.
2. Preserve the generated log and `.result.json`; the recorded process exit code is authoritative for that invocation.
3. Record the output DLL's exact version label, size, modification time, and SHA-256. Compare it with source version metadata and the manager's bundled version.
4. Keep generated build outputs distinct from deployment. A local DLL build does not install or validate a plugin on a server.
5. Run tests with an isolated pytest temporary root, for example `--basetemp .local\pytest-validation`. Tests must mock or redirect operational paths rather than access the real manager state.
6. Report full-suite counts only after pytest exits and prints its summary. For long runs, preserve verbose output and identify the last test reached; progress percentages alone do not identify a hang.
7. Distinguish static/syntax checks, unit tests, simulated integration, online Discord/site checks, and in-game validation.

## Infrastructure safeguards

- Do not access or mutate databases unless the task expressly authorizes a specific non-destructive operation. Never run schema changes or destructive queries as part of plugin initialization or validation.
- Treat each server as production unless explicitly designated otherwise. A server being temporarily offline is not permission to rebuild it.
- Protect server 05 and any user-designated critical paths. Preserve mod order, third-party plugin backups, and reconstruction configuration.
- An authorized configuration backup is a copy, not a move: use two newly created, timestamped destinations on independent storage roots when available; compare source/copy size and SHA-256; never overwrite an existing backup directory.
- Release publication does not authorize installation or restart on active servers.

## Status report template

For each workstream report:

- **State:** not started / in progress / passed / failed / blocked.
- **Evidence:** paths, commands, process IDs where relevant, exit codes, versions, hashes, and timestamps.
- **Coverage type:** directly validated / simulated / requires online service / requires live game server / not verified.
- **Risks and next action:** exact failure or missing proof, owner, and the gate that must pass next.

Never report a release as published until the repository release, uploaded artifacts, official distribution metadata, and update visibility have each been checked after publication.
