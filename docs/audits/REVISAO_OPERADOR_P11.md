# Revisão do operador: registros de proteção pendentes (P11-001 e posteriores)

Objetivo: listar o que cada registro de `docs/audits/protection_change_register.json` mudou e o que o operador precisa conferir.
**Nada aqui está aprovado.** Todos os registros são `self-declared-local`, revisor `PENDENTE-*`; nenhuma revisão independente ocorreu
e a âncora de confiança não foi criada nem renovada. `validator_integrity.py verify` segue BLOQUEADO (sem âncora; P11-001 com commit `PENDING`).

| Registro | Arquivos | Commit (diff) | Mudança | O que conferir |
|---|---|---|---|---|
| P11-001-fase-1-1-mecanismos | 13: AGENTS.md, `ark_test_isolation/{__init__,guard,plugin,selftest}.py`, `scripts/{check_release_continuity,check_release_gates,check_secrets,check_test_integrity,run_tests_isolated,static_analysis_baseline,validator_integrity}.py`, baseline_v2.json | `PENDING` (base c2c66674); diff `9d3cb558e43c` | Mecanismos da fase 1.1: executor isolado, integridade de validadores, gates, baseline v2 | Revisar o diff c2c66674..HEAD desses arquivos; **o campo commit precisa de um commit real** (hoje `PENDING` bloqueia VI-R04) |
| P2-SEC-001 | guard.py, plugin.py, userdirs.py, check_release_gates.py, check_secrets.py, run_tests_isolated.py, static_analysis_baseline.py, validator_integrity.py | 9e0df972; `385a2d3ecff8` | H08 específico, Known Folders, userdirs (WEB-09), register-add | Guarda de isolamento não foi relaxada; sem novos caminhos permitidos |
| P2-GOV-001 | AGENTS.md | 0760fa81; `057e0b455e9d` | AGENTS.md simplificado + CLAUDE.md | Texto de política, sem efeito em validador |
| P2B-STATIC-001 | baseline_v3.json, static_analysis_baseline.py | 28724d58; `2d77b6c586bf` | `plugin/arkshop_web` em extraPaths do pyright; baseline v3 da árvore c2c66674 | Config/escopo idênticos à v2 (hashes); v3 só perde `reportMissingImports` resolvidos (testado) |
| P2B-BUILD-001 | scripts/run_plugin_build.ps1 | 74e8769f; `b394a5bbc613` | Lock global serial de build C++ (PLG-15) | Só serializa builds |
| P2C-GATE-001 | AGENTS.md, static_analysis_baseline.py, check_release_gates.py, release_manifest.py, test_change_justifications.json | ea026bf2 (base 820b8133); `875e539f20c9` | `compare` usa v3 por padrão; gate exige `tree` da evidência; manifesto bloqueia DLL sem entrada/sem versão do plugin, `version.json` divergente, seção duplicada no CHANGELOG | Todas as mudanças só ADICIONAM bloqueios; testes em `tests/gates/` |

Itens de teste (`scripts/check_test_integrity.py --base c2c66674 --worktree`): conftests/autouse novos, fixtures, mocks e testes de proteção
têm justificativa de **autor declarado** em `test_change_justifications.json` (`reviewer_independent: false`, `reviewer: PENDENTE-revisao-do-operador`,
`diff_sha256` esperado, `review_base: c2c66674`). O script continua reportando todos como pendentes (37 itens) até a revisão; o hash muda se o arquivo mudar.
Também ficam para o operador: `tests/isolation/test_isolation_sentinels.py` (BOM impede análise AST) e o `xfail` removido do teste do Lumo (WEB-06/07).

## Como aprovar (somente o operador, após revisar os diffs)
1. Para cada registro: `git diff <base>..<commit> -- <arquivos>` e comparar com `diff_sha256`.
2. Em cada entrada, trocar `reviewer` pelo seu nome (revisor ≠ autor) e, em P11-001, informar um `commit` real; nas justificativas de teste,
   `reviewer`, `reviewer_independent: true`, `commit` (commit da revisão, ancestral de HEAD).
3. `python scripts/validator_integrity.py generate --update` e commit.
4. Criar a âncora (ação do operador): `python scripts/validator_integrity.py anchor-create --id <id-da-âncora>` (ou `--file <arquivo externo>`).
5. Conferir: `python scripts/validator_integrity.py verify --strict --require-anchor` deve terminar sem BLOQ.
