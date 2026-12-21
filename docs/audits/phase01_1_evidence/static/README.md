# Baseline de analise estatica v2 (Fase 1.1) - identidade individual

- `docs/audits/static_baseline/baseline.json` (v1: 166/492/3508) PRESERVADA, nao sobrescrita. `baseline_v2.json` fica ao lado.
- Medicao OFFLINE (ruff 0.17.8, mypy 2.5.0, pyright 1.1.414 da venv local; proxy-armadilha 127.0.0.1:9 definido para detectar tentativa de rede; nada tentou rede),
  Python 3.12.9, em CLONE DESCARTAVEL RASO do HEAD c2c66674 (estado Fase 1 limpo): **ruff 166, mypy 492, pyright 3508 = 4166** (reproduz a baseline v1 exatamente).
  Comando: `python scripts/static_analysis_baseline.py --root <clone> measure --out docs/audits/static_baseline/baseline_v2.json` (STATICBL_TOOLS_DIR, STATICBL_PROJECT_PYTHON).
- Comparacao individual da arvore de trabalho da Fase 1.1 contra a v2: `compare_worktree_vs_v2*.txt` (`compare --json-out`).
  Primeira execucao (`..._run1_before_fixes.txt`): 4166 preexistentes, 21 NOVOS (4 ruff, 8 mypy, 9 pyright) em arquivos da Fase 1.1: parte em testes do Subagente 3 (corrigidos e
  remedidos) e parte em `scripts/run_tests_isolated.py`, `tests/executor`, `tests/isolation` (Subagente 2, nao alterados por mim).
- Demonstracao: `tests/gates/test_static_identity.py` e H11: total cai 3 -> 2 mas o diagnostico novo e bloqueado.
- Segunda execucao (`compare_worktree_vs_v2.txt`, apos corrigir os meus arquivos): 4166 preexistentes, 0 resolvidos, **5 novos, todos de arquivos do Subagente 2** (`scripts/run_tests_isolated.py:309` mypy name-defined `ctypes.Structure`; `tests/isolation/test_isolation_escapes.py:313` mypy+2 pyright; `tests/executor/test_run_tests_isolated.py:15` pyright reportMissingImports `_exec_helpers`). Zero novos nos arquivos do Subagente 3. Totais da arvore: ruff 166, mypy 494, pyright 3511. Gate de release segue BLOQUEADO ate o Subagente 2/principal tratar esses 5.
