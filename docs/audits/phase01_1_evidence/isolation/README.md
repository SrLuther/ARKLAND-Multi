# Executor isolado, adversarial e integridade de testes — evidência Fase 1.1 (Subagente 2)

Branch `recovery/phase-01-1-protection-homologation`, base `c2c66674` (árvore com alterações NÃO commitadas: o commit é do agente principal).
Tudo offline; ambiente descartável (HOME/APPDATA/TEMP redirecionados); credenciais só fictícias (`FAKE-NOT-A-SECRET-0001`).

## Executor oficial: `scripts/run_tests_isolated.py`
```
python scripts/run_tests_isolated.py [--suite tests|arkshop|all|project] [--evidence-out PATH] [--timeout SEG] [-- <args pytest>]
python scripts/run_tests_isolated.py --self-test [--evidence-out PATH]
```
Fluxo: recusa de args/env (allowlist) -> pré-condições (pytest.ini carrega o plugin) -> autotestes com sentinelas (+ controle) ->
sandbox exclusivo com `_site/sitecustomize` (guarda ativa desde o início do interpretador, antes de importar pytest) -> pytest
montado pelo executor (`-c`, `--rootdir`, `--basetemp` fixos) dentro de Job Object (KILL_ON_JOB_CLOSE) -> handshake do plugin
(nonce, pid, hashes de plugin/guarda, ini/rootdir, noconftest/override_ini, selftest bloqueado, `guard_from_startup`) -> registro final
(violações, guarda intacta, selftest ao final) -> JSON de evidência.

Códigos: 0-5 pytest (repassados só com isolamento comprovado); 70 recusa; 71 guarda não comprovada; 72 autoteste falhou;
73 violação (evidência invalidada); 74 pré-condição; 75 timeout; 76 interno. Campos estáveis da evidência: `schema_version, tool, tool_sha256,
commit, tree, dirty, dirty_digest, guard_files_sha256, args_effective, args_refused, env_refused, exit_code, pytest_exit_code,
isolation_valid, invalid_reasons, started, finished, selftest, handshake_start/end, nested, evidence_sha256`
(`evidence_sha256` = SHA-256 do JSON canônico sem esse campo; detecta edição posterior, NÃO é autenticidade). Hashes normalizam CRLF/LF.
`nested:true` marca execução dentro de sessão já guardada (só testes): gates devem exigir `nested:false`.

Recusados (exit 70): `--noconftest, -p/-pX, -o/--override-ini, -c/--config-file, --rootdir, --basetemp, --confcutdir, --import-mode,
--pyargs, --ignore*, --deselect, cache (--lf/--ff/--sw...), --junitxml, --pdb`, qualquer flag fora da allowlist, caminhos fora do projeto;
env `PYTEST_ADDOPTS, PYTEST_PLUGINS, PYTEST_DISABLE_PLUGIN_AUTOLOAD, PYTHONSTARTUP, PYTHONHOME, PYTHONINSPECT, PYTEST_DEBUG_TEMPROOT`.
Todo o resto do ambiente é descartado (allowlist mínima); `-k/-m`/caminhos => `selection_narrowed:true`.

## Correções na guarda (bugs de proteção encontrados na fase adversarial)
1. **PYTHONPATH com `sitecustomize` falso antes do `_site`** deixava o filho Python sem guarda (`_env_ok` só verificava presença da string). Agora o
   primeiro item deve ser o `_site` da guarda (ou `_site` de sandbox aninhado com `sitecustomize.py`/`_ark_guard.py` byte-idênticos), `PYTHONHOME` é recusado,
   e `env=None` usa o `os.environ` atual (antes passava sempre). Provado vermelho/verde (4 testes falhavam com a lógica antiga).
2. Adulteração em processo (`guard._State.installed=False`, `forbidden_read=[]`) agora é DETECTADA (digest selado antes dos conftest; verificado em
   setup/teardown/fim) e reprova a sessão. É detecção, não prevenção.
3. `require_active()` exige também o plugin ativo (com a guarda vinda do sitecustomize, a guarda sozinha já passaria).
4. Variáveis do executor são consumidas pelo plugin (não vazam para filhos).

## Resultados observados (executados por mim)
| Comando | Início/fim (UTC) | Saída |
|---|---|---|
| `run_tests_isolated.py -- tests/isolation tests/executor tests/gates/test_gates_test_integrity.py -q` | 14:28:00 / 14:31:22 | **237 passed**, exit 0, `isolation_valid:true` (`run_scope_evidence.json`, `suite_scope.out.txt`) |
| `python -m pytest tests/isolation` (modo direto, env redirecionado) | 14:31:35 | 117 passed, exit 0 |
| `--self-test` | 14:27:55 | exit 0 (`cli_selftest_and_refusals.out.txt`) |
| `-- --noconftest` / `PYTEST_ADDOPTS=...` | idem | exit 70 / 70 |
| Experimento de handle herdado | ver `handle_inheritance_experiment.out.txt` | escrita passou: limitação |
Antes (execuções intermediárias, mesma sessão): tests/gates integridade 43 passed após ajustes; ciclos com falhas corrigidas (proxy morto, `require_active`, suite `project`).
NÃO executadas: `tests/` inteira e `plugin/arkshop_web/tests` (fora do escopo; 10-17 min).

## Limitações (não resolvidas)
- Não é sandbox do SO. Código mal-intencionado no mesmo processo pode contornar a guarda (adulterar `_State`, remover o plugin antes do handshake é detectado, mas um conftest pode forjar o handshake; hook de auditoria não pode ser removido).
- Escrita por **handle herdado** de pai sem guarda (provado), DLL/código nativo (`ctypes.CDLL(caminho)`), extensões C, `os.listdir/stat` de áreas reais.
- Rede = hook Python, não firewall. `pytest` direto continua funcionando com o plugin do `pytest.ini`, mas sem evidência oficial; `--noconftest -o addopts=` direto roda SEM isolamento.
- `control` do autoteste fica `unavailable_nested_guard` quando aninhado.
