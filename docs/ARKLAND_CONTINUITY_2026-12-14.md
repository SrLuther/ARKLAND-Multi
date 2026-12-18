# ARKLAND continuity — 2026-12-14

## Release solicitado em 2026-12-14

**Escopo confirmado pelo usuário:** incluir as alterações de código existentes no checkout, além da simplificação do botão de suporte. Artefatos locais de compilação e evidência operacional com detalhes de infraestrutura permanecem fora da publicação.

**Estado:** gate de versões dos oito plugins oficiais aprovado após incrementar Moderation de 0.1.0 para 0.1.1 e registrar as mudanças no changelog. A suíte de testes completa foi iniciada com AppData e diretório temporário isolados em `.local/release-qa-20261214`; ainda não há resultado final. Nenhum pacote, commit, push, release público ou instalação em servidor foi concluído nesta rodada até este registro.

**Base:** o checkout ativo está em `efbc090c` (v1.12.53); `main` remoto e o release publicado mais recente estão em `75036a28` (v1.12.55). Há 28 arquivos alterados tanto localmente quanto na base remota, exigindo integração antes de publicar a próxima versão. O script `_release.ps1` contém uma lista restrita de arquivos staged que ainda precisa ser reconciliada com o escopo confirmado.

**Próximos gates:** resultado da suíte completa, análise estática e de conteúdo publicável, integração com `main`, builds seriais dos plugins alterados com logs/resultados, build do instalador, conferência de hashes/tamanho e publicação verificada. Instalação, reinício de servidores, migrações e alterações de configuração operacional não fazem parte desta autorização.

## Focused local advancement: StructureLimits and Moderation

**State:** source improvements and the hardening pass are implemented; targeted C++/Python suites and isolated x64 builds passed. No game server, live configuration, database, or deployed DLL was touched. Existing unrelated working-tree changes were preserved.

### Changes

- **StructureLimits:** `/limites` now reports licensed global LPE and per-blueprint LEE as current usage / total capacity, including the primary + extra breakdown. When the license is inactive it explicitly says that extras are unavailable. Quota/veto behavior and activation gates were not changed.
- **Moderation:** `/tribo` now reads the root component's world transform for map coordinates. This avoids reporting parent-relative coordinates for structures attached to platforms, rafts, or other parents.
- **StructureLimits hardening:** `DurableOutbox` now bounds event size (4 MiB), returned batch size (32 MiB), and event enumeration (100,000); validates event IDs read from disk and performs bounded incremental reads to prevent corrupt/hostile files from causing unbounded allocations.
- **Moderation hardening:** cleartext HTTP is limited to explicit loopback testing; API keys reject control characters and oversized values; `/tribo` validates native tribe-array shape and pointer before reflected-stride traversal; failed delivery acknowledgements are restored and deduplicated.
- Updated each plugin changelog and README to describe the behavior and local validation boundary.

### Validation and build evidence
- `& .venv-1\Scripts\python.exe -m pytest plugin\StructureLimits\tests -q --basetemp .local\pytest-run-structurelimits-20261214` — 45 passed, 3 subtests passed. Initial default-temp invocation had 11 setup errors because the default temp root was not accessible; rerun isolated state inside the workspace.

- `cmd /c plugin\StructureLimits\build_core_tests.bat` — final exit code 0; core suite passed, including the oversized outbox event regression; test binary/output stayed in `%TEMP%`.
- `cmd /c plugin\Moderation\build_tests.bat` — final exit code 0; world-transform and transport-policy checks passed. The initial policy run exposed an IPv4 loopback length collision; the helper was corrected and checks now return nonzero explicitly on failure.
- Configuration/manifest state: StructureLimits example remains disabled (`Enabled=false`, enforcement flags false); Moderation test config has empty API key and server identity. Source manifests were not changed by the builds. Local `plugin/*/bin` configuration and DLLs were not overwritten.
- `git diff --check` passed for the edited files. VS Code Problems was unavailable (`No client available to run problems`).

### Hardening pass — build evidence

- StructureLimits final serial build: runner exit code 0; log `.local/build-logs/StructureLimits-20261214-054730-573.log`, result `.local/build-logs/StructureLimits-20261214-054730-573.result.json`. Isolated DLL: 1,311,744 bytes, SHA-256 `23B8464240D9E7E605EB9C3F1C8C26AD8000BAFD3E0B2D5EDFF5DBB0B58B0D93`.
- Moderation final serial build: runner exit code 0; log `.local/build-logs/Moderation-20261214-055105-149.log`, result `.local/build-logs/Moderation-20261214-055105-149.result.json`. Isolated DLL: 701,952 bytes, SHA-256 `9B73D562C0873292EEBC4FECFC35E65E91A1EF2963157079D59218A4AF1F1F4A`.
- Both final builds were serialized and wrote DLL/config outputs only under `%TEMP%`; source manifests and local plugin `bin/` files were not overwritten.

### Remaining boundary

- StructureLimits LPE/LEE output has core-level coverage, but chat rendering and actual licensed/unlicensed game state were not exercised on a server.
- Moderation world-coordinate conversion has unit coverage and compiles successfully, but was not exercised with a real attached structure in game.
- These artifacts are local validation builds only. Do not treat them as installed or deployed versions; game validation and any server rollout remain separate operations requiring their own scope/authorization.
- No fixes, cleanup, staging, or attribution were applied to the pre-existing unrelated modified/untracked files in the checkout.
