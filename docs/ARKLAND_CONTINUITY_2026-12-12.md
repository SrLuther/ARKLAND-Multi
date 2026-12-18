# ARKLAND continuity — 2026-12-12

This is an in-progress record, not a release report. Existing checkout changes predate this continuation in many areas; do not reset or attribute them without evidence.

## Scope and safety state

- Work is limited to local diagnosis/build/test and the explicitly authorized read-only remote audit/backups.
- Database, live plugin installs, server restarts/starts, rebuilds, destructive cleanup, registry cleanup, and active server configuration changes remain untouched and unauthorized.
- Server 05 was not used as an experiment. Servers 01–04 were not started or modified.
- No commit, tag, push, release, or manager update publication has been performed in this continuation.

## Remote audit and backups

- Server 04 is Valguero with a confirmed executable/appmanifest/configuration and 22 declared mods; only one mod's content was confirmed locally. Do not start it until the missing mod set is resolved. Server 02 had more mod content observed but lacked the executable/appmanifest evidence found on 04.
- No ARK server process or expected 04 game/query/RCON listener was observed during the audit; this is not proof about external firewall/routing state.
- Two verified copies of 04's `GameUserSettings.ini` and `Game.ini` were made, originals untouched, on independent volumes:
  - `D:\Backups\ARKLAND-map04-20261212-201422-000`
  - `C:\Backups\ARKLAND-map04-20261212-204529-549`
- Both copies match the confirmed source sizes and hashes:
  - `GameUserSettings.ini` — 42,577 bytes — SHA-256 `9E5C88452D1FDD750CF723486B49847E61279D453045D850F2BC2D860D810B5B`
  - `Game.ini` — 23,963 bytes — SHA-256 `4AD9BD60124AC934D3602F7369F3A33ED5C4DB0FACF411C5258F17D4C9D005FA`

## CustomShop compiler diagnosis

- The slow compile was not a deadlock: `cl.exe` CPU time increased and the persistent log advanced through translation units and code generation.
- CustomShop completed successfully as v1.10.59. Log: `.local/build-logs/customshop-2026-12-12.log`. DLL SHA-256: `CA288F4A0207719297A43133B1A3BBFFFFB646C9387E6511705A16356424A3C9`.
- The new `scripts/run_plugin_build.ps1` records persistent per-plugin logs/result JSON, captures `cmd.exe` exit status, and prevents duplicate builds with an exclusive lock.
- The first direct ChatArkland smoke invocation correctly failed because `CHAT_PYTHON` was not set. Retrying with `.python-full\python.exe` passed and produced exit code 0; this was an invocation-environment omission, not a compiler failure.

## Plugin build progress

| Plugin | Local build state | Evidence |
| --- | --- | --- |
| CustomShop | Passed | v1.10.59; direct build log `.local/build-logs/customshop-2026-12-12.log`; no runner result JSON for this original invocation; DLL 1,828,864 bytes; SHA-256 `CA288F4A0207719297A43133B1A3BBFFFFB646C9387E6511705A16356424A3C9` |
| ChatArkland | Passed | v0.1.4; exit 0 in `.local/build-logs/ChatArkland-20261212-201738-597.result.json`; DLL 855,552 bytes; SHA-256 `E959373E9ECA156D522A144E7D33AE0E20CC80AF73B43423996442BC892FCDE9`; native core tests ran in build script |
| CustomDinoDeliver | Passed | v1.10.17; exit 0; DLL 851,968 bytes; SHA-256 `52E4D97688CDDB7B7B03A53E34CE4CF2097B5D2E72F6BE837A51A5E30349796A`; log/result `.local/build-logs/CustomDinoDeliver-20261212-201945-325.*` |
| ArkPlayer | Passed | v1.0.3; exit 0; DLL 740,352 bytes; SHA-256 `0CB92918DD653303E0946AA51F43C9CA1F8AF1688F5E9FA4BF0D060F0085050E`; log/result `.local/build-logs/ArkPlayer-20261212-202504-485.*` |
| FazendaRecursos | Passed | Exit 0; DLL 971,264 bytes; SHA-256 `D4F9D07490C636863BE39A3C45D494D9CA24D916804F992DF13C3F09D9CDE9EA`; log/result `.local/build-logs/FazendaRecursos-20261212-202916-579.*` |
| Moderation | Passed | v0.1.0; exit 0; DLL 700,416 bytes; SHA-256 `AEF6F3EC00F0EC90D74B4AECBED684824BEBD07B84496EB1DD5D96F3064FBE90`; log/result `.local/build-logs/Moderation-20261212-203409-259.*` |
| ArkEventHunt | Passed | v0.5.6; exit 0; DLL 879,104 bytes; SHA-256 `22CA1F54AF3F0FE0BAEF401CC892D69EE27E05DE4272CD0D73EAF5B072D0BA19`; log/result `.local/build-logs/ArkEventHunt-20261212-203828-595.*` |
| EngramLevel | Passed | v0.1.4; exit 0; DLL 670,720 bytes; SHA-256 `4B0951C0A13B4F02153AF9834BCDF188D044248FEF1884D5549A51BED0718D2F`; log/result `.local/build-logs/EngramLevel-20261212-204444-990.*` |
| StructureLimits | Core tests and observational probe build passed; not an official installable plugin | Core tests: `.local/build-logs/StructureLimitsCoreTests-20261212-205057-366.log` and result JSON (exit 0, “StructureLimits core tests passed”). Probe: `.local/build-logs/StructureLimitsProbe-20261212-205213-806.log` and result JSON (exit 0); DLL was emitted only under the script's `%TEMP%` build directory. Its README explicitly says current probe is not a functional structure limiter. |

These local compilation results do not yet prove manager packaging, installed-version consistency, or live game compatibility. Complete those checks before release.

### Distribution gap fixed during this audit

- The CustomDinoDeliver default `config.json` existed in the source tree but was absent from `ARKLAND-Multi.spec`, and the frozen installer did not resolve its `_MEIPASS/plugins/customdino/config.json` location. Added the safe default config to the bundle, taught the installer to resolve it, and listed the tracked file in the release stage inputs. The default has an empty API key and localhost URL; an existing server config is preserved.
- Isolated regressions: `tests/test_customdino_deploy.py` plus `tests/test_windows_startup_preference.py` — 9 passed. The complete suite was already running concurrently, so it must be rerun after it finishes to include this change.

## Tests and static checks

- `.python-full` contains pytest and python-dotenv; the editor integration tool `configurePythonEnvironment` returned “No client available”, so the already isolated project interpreter was used directly for validation.
- `python -m compileall -q src plugin tests` passed.
- `node --check plugin/arkshop_web/static/chat-arkland.js` passed; the QA agent also checked the second chat JS file.
- Focused tests before startup-preference fixes: 45 passed, 0 failed.
- Full suite against isolated `.local\pytest-agent-qa` exposed three startup-preference failures. Root causes were fixed: `messagebox` is now imported at module scope, and the startup migration fixture marks the unrelated backup migration complete so it tests only startup preference migration.
- `tests/test_windows_startup_preference.py` then passed: 5 passed.
- A new complete run is active with verbose log `.local/pytest-full-2026-12-12.log` and temporary root `.local\pytest-final`. At approximately 40%, six partial failures were observed in cluster path creation, Discord status-board rendering/payload, and Steam status poller retention. These are awaiting final tracebacks and classification; no full-suite pass is claimed.
- PowerShell parser checks passed for `_release.ps1`, `scripts/run_plugin_build.ps1`, and several root tools. The broad scan also found pre-existing parse errors in `tools/fix_production_catalog.ps1` and `tools/strip_catalog_vip_permissions.ps1`; those production-mutating utilities were not executed or changed. The first scan also included historical release snapshots, which were excluded from the narrowed current-script check.
- VS Code Problems API was unavailable; syntax/build/test checks are being used as alternatives. Ruff, Mypy, and Pyright executables were not present in `.python-full\Scripts` at inspection.

## Pending gates

1. Finish StructureLimits probe build; verify all eight official plugins' source/version/config/dependencies/catalog/package/install/update behavior and compare the captured DLL hashes with distributed artifacts.
2. Resolve all full-suite test failures and obtain a final exit code/summary.
3. Complete JS/Python/PowerShell/batch/C++ checks for current release sources; classify remaining parser errors and unavailable linters.
4. Validate package/install/update behavior in isolated fake server trees, without touching real servers or databases.
5. Review release version/changelog/manifests and run the official release pipeline only after all critical gates pass.
6. Publish only after passing gates; then independently verify tag, release, artifact upload, official update metadata, and manager visibility.
7. After release, present the preliminary 01–04 cleanup/reconstruction plan. No cleanup is authorized until the user approves that report.
