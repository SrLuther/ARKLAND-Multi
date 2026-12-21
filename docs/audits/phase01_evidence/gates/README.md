# Evidencias dos gates (Fase 1, subagente 3) - 21/12/2026

Tudo foi executado na worktree de recuperacao, com APPDATA/LOCALAPPDATA/USERPROFILE/HOME/TEMP/TMP redirecionados para
pasta vazia, ferramentas de analise estatica em venv descartavel (ruff 0.17.8, mypy 2.5.0, pyright 1.1.414) fora do
Python do projeto, sem SSH, sem servidores, sem compilar plugins e sem alterar a versao oficial 1.12.58.
Nenhum commit/merge/push/tag foi feito. Caminhos do host foram removidos das saidas.

| Arquivo | O que prova |
|---------|-------------|
| `pytest_tests_gates.txt` | `pytest tests/gates` = **72 passed, 0 skipped** (com `STATICBL_TOOLS_DIR` definido, incluindo mypy real). Sem a variavel: 71 passed + 1 skipped (teste com ferramenta real). |
| `run_scenarios.py` | Reproduz os cenarios 5, 6, 7, 10, 11, 12, 13 e 15 com os scripts REAIS em repositorios descartaveis. Comando: `python docs/audits/phase01_evidence/gates/run_scenarios.py --out <pasta> --tools-dir <Scripts da venv>` |
| `scenarios_transcript.txt`, `scenarios_result.json` | Saida da execucao acima: 8 cenarios, 0 falhas (condicao, esperado, obtido, comandos e exit codes). |
| `real_gates_prepare_worktree.txt`, `real_gates_release_worktree.txt` | Orquestrador REAL na worktree: prepare = BLOQUEADO (continuity, changelog, static_baseline, full_suite); release = BLOQUEADO (8 gates). Prova que nada e liberado por omissao. |
| `static_measure_c084be42.json` | Medicao real da arvore PRE-FASE (commit `c084be42`): ruff 166, mypy 492, pyright 3508 (ambiente registrado). Base da nova baseline. |
| `static_measure_worktree.json`, `static_baseline_check_worktree.txt` | Medicao real da worktree atual: ruff 168, mypy 492, pyright 3520. |
| `static_baseline_check_c084be42_before_rebaseline.txt`, `static_baseline_update_c084be42.txt` | Antes/depois do re-baseline (aumento de pyright 3504->3508 atribuido ao ambiente, com justificativa registrada em `baseline.json` > `history`). |

## Diferenca worktree x pre-fase (diagnosticos introduzidos pela Fase 1, NAO por este subagente)

Por arquivo/regra (`static_measure_*.json` resumem; a lista completa foi diffada na sessao):

- ruff: `tests/continuity/test_continuity_hardening.py` F401 x2 (imports `os`, `shutil` nao usados).
- pyright `reportMissingImports` x12 por imports de modulos irmaos (`_iso_helpers`, helpers de continuidade) em
  `tests/continuity/{conftest,test_bundle_recovery,test_check_release_continuity,test_continuity_hardening}.py` (8) e
  `tests/isolation/{conftest,test_check_secrets,test_isolation_core,test_isolation_session}.py` (4).
- Scripts novos deste subagente: 0 diagnosticos (os 6 `reportAttributeAccessIssue` iniciais em `reconfigure` foram corrigidos).

Estes arquivos pertencem a outros subagentes; o gate `static_baseline` os bloqueia corretamente.

Os numeros da auditoria (Pyright 2.007, Mypy 373, Ruff 113) NAO foram reproduzidos: a baseline mede outro escopo/config
(src, plugin/**, scripts, tests; ruff E4/E7/E9/F; pyright basic). Nao sao comparaveis entre si.
