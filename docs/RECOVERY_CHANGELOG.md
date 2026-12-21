# Registro de alterações da recuperação (não oficial)

Este arquivo registra as alterações do trabalho de recuperação e integridade do desenvolvimento. Ele **não** é o
changelog oficial (`CHANGELOG.md` é gerado a partir de `src/version.py`), **não** possui número de versão oficial e
**não** autoriza release. A versão oficial permanece 1.12.58 até decisão explícita do operador.

## Fase 1 — não publicada

Branch `recovery/phase-01-development-integrity` (base `c084be42`). Nada desta fase foi publicado, instalado ou
implantado. Itens abaixo descrevem mecanismos de proteção do processo de desenvolvimento (sem alteração funcional do
produto).

### Gates, versionamento e governança (subagente 3)

- Manifesto de release com verificação fail-closed: `scripts/release_manifest.py`.
- Verificação de evidência do changelog contra commits/arquivos/testes, com baseline congelada:
  `scripts/check_changelog_evidence.py`, `docs/audits/changelog_baseline.json`.
- Integridade de testes (base x HEAD) com justificativas versionadas: `scripts/check_test_integrity.py`,
  `docs/audits/test_change_justifications.json` (xfail do Lumo registrado como **risco aberto — substituir na Fase 2**).
- Baseline de análise estática de acompanhamento (ruff/mypy/pyright) e `strict-zero`:
  `scripts/static_analysis_baseline.py`, `docs/audits/static_baseline/`. A baseline **não aprova** código.
- Orquestrador fail-closed dos gates e integração em `_release.ps1`: `scripts/check_release_gates.py`.
- Registro local de coordenação entre agentes: `scripts/agent_task_registry.py`, `docs/AGENT_COORDINATION.md`.
- Documentação dos gates: `docs/audits/RELEASE_GATES.md`. Dependências de ferramentas: `requirements-dev.txt`.
- Testes: `tests/gates/` (72 passam no ambiente isolado de 21/12/2026) e cenarios §17 simulados com os scripts reais em
  repositorios descartaveis: `docs/audits/phase01_evidence/gates/` (`run_scenarios.py`, transcricao e resultado).
- Revisao de 21/12/2026 (subagente 3): gate de manifesto passa a bloquear **versao ja usada** (commit `release: vX` em
  qualquer ref, inclusive orfaos/stash, ou tag `vX` != HEAD); changelog aceita duplicatas historicas somente se
  documentadas e inalteradas (1.12.45) e, em `--release`, nao honra itens `Unreleased` legados; inconsistencias historicas
  (1.12.54 duplicado, 1.12.55 tag, 1.12.57/58 so metadados, 1.12.58 reutilizada) registradas na baseline do changelog sem
  reescrever historico; todos os gates avaliam `--root` (antes os scripts avaliavam o repositorio do proprio script);
  `test_integrity` usa `--worktree`; continuidade em `ci` no prepare; segredos `--all` em release; baseline estatica
  registra impressao do ambiente e foi re-medida na arvore pre-fase (`c084be42`); trava de claim no registro de agentes.

### Isolamento de testes (subagente 2) — a preencher pelo coordenador

- (a preencher)

### Continuidade e hooks (subagente 1) — a preencher pelo coordenador

- (a preencher)

### Pendências conhecidas

- Release oficial segue **bloqueada** enquanto `static_analysis_baseline.py strict-zero` falhar (baseline > 0).
- Evidência de suíte integral isolada, builds de plugin e manifesto ainda não existem para nenhuma versão.
