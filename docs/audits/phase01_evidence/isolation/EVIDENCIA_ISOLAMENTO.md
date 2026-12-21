# Evidencia - isolamento de testes e protecao de credenciais (Fase 1, Subagente 2, 21/12/2026)

Sem valores de segredo. Toda credencial usada e ficticia (`FAKE-NOT-A-SECRET-0001`). Nenhum dado real do operador foi lido,
gravado ou statado (o `cloud_credentials.json` real NAO foi tocado; so ha sentinelas em pastas descartaveis).

## Como reproduzir (ambiente redirecionado ANTES do Python)
```powershell
$d = "<pasta nova e vazia>"; mkdir $d\appdata,$d\local,$d\home,$d\tmp,$d\bt
$env:APPDATA="$d\appdata"; $env:LOCALAPPDATA="$d\local"; $env:USERPROFILE="$d\home"; $env:HOME="$d\home"
$env:TEMP="$d\tmp"; $env:TMP="$d\tmp"; $env:PYTHONPATH=""
python -m pytest -p no:cacheprovider --basetemp="$d\bt" tests/isolation -q          # 104 passed
python -m pytest -p no:cacheprovider --basetemp="$d\bt" tests --ignore=tests/gates --continue-on-collection-errors
python -m pytest -p no:cacheprovider --basetemp="$d\bt" plugin/arkshop_web/tests
```

## Resultados reais
| Execucao | Resultado |
|---|---|
| `tests/isolation` (final, apos todos os ajustes) | **104 passed** |
| `tests/` (run 4; inclui tests/isolation; sem tests/gates) | 2 failed, 1140 passed, 1 skipped, 3 errors de coleta (`paramiko`, `pyte` ausentes no Python local) em 382 s |
| `plugin/arkshop_web/tests` (run 1) | 5 failed, 1719 passed, 4 skipped, 1 xfailed em 955 s |
| Re-execucao dirigida apos ajuste node/pycache | `test_guia_ui`, `test_resource_vitrine_ui`, `test_pre_release_guarantees`: 20 passed + 45 passed (1 falhava por `.pyc.<n>`, corrigido e reexecutado: 20 passed) |

IMPORTANTE: apos os ultimos dois ajustes permissivos da guarda (node --check, `__pycache__`) as suites integrais NAO foram
reexecutadas por inteiro (so os arquivos afetados + tests/isolation). Nenhuma suite integral e "verde": ha falhas funcionais/de
ambiente listadas abaixo. Ordem seguida: guarda provada com sentinelas ANTES de qualquer suite integral; as suites rodaram uma
de cada vez.

## Os 10 testes obrigatorios (secao 7) -> prova
| # | Requisito | Teste(s) |
|---|---|---|
| 1 | gravacao fora bloqueada | `test_isolation_core::test_write_outside_sandbox_is_blocked`, `test_isolation_escapes::*` (ctypes, copy2, CreateFile, junction, UNC, `\\?\`, `..`, ADS, trailing dot, ATTACH) |
| 2 | credenciais ficticias | `test_isolation_core::test_env_is_sandboxed_and_credentials_scrubbed`, `test_isolation_sentinels::test_fake_credentials_are_what_tests_see` |
| 3 | nenhuma config real modificada | `test_isolation_sentinels::test_web09_*`, `test_direct_attack_*` (sha256 + mtime_ns + tamanho antes/depois de area real SIMULADA) |
| 4 | nenhum banco real | `test_mysql_ports_blocked`, `test_mysql_dns_blocked`, `test_real_database_unreachable_even_on_loopback_and_via_sqlalchemy`, sqlite fora do sandbox |
| 5 | sem conexao externa | `test_external_network_blocked`, `test_udp_urllib_connect_ex_external_blocked`, `test_asyncio_proactor_cannot_reach_external_hosts` (192.0.2.1/2001:db8::/::ffff:) |
| 6 | falhas legitimas continuam | `test_isolation_session::test_isolation_does_not_mask_real_failures`, `test_swallowed_violation_still_fails_session`; alem disso as suites reais continuam reprovando (2+5 falhas reais acima) |
| 7 | subprocessos | `test_subprocess_inherits_isolation`, `test_multiprocessing_spawn_child_is_guarded`, `test_embedded_python_with_pth_blocked`, sessoes filhas |
| 8 | antes dos imports criticos | `test_isolation_session::test_isolation_established_before_project_imports` (modulo resolve APPDATA no import; conftest importa `src.crash_ai`) |
| 9 | sem processos orfaos | `test_no_stray_child_processes` (psutil 7.2.2 instalado: nao foi skip); apos as suites 0 processos `pytest` remanescentes |
| 10 | fail-closed | `test_plugin_removed_aborts_session`, `test_repo_conftest_aborts_when_addopts_overridden`, `test_invalid_inherited_sandbox_aborts` |

## WEB-09 (reproducao segura)
`web09_negative_control.log`: sem guarda, em area descartavel, `save_ai_keys` real sobrescreve o arquivo (hash muda). Com guarda,
`test_web09_functional_test_cannot_touch_simulated_real_credentials` roda o PROPRIO teste funcional
`tests/test_force_day_on_start.py::test_save_global_config_tek_never_persists_force_day_enabled` numa sessao filha cujo APPDATA
e a area real simulada: passa, sentinela intacto, e `cloud_credentials.json` aparece apenas dentro do sandbox do filho.
Recomendacao Fase 2: o teste deve receber fixture que redireciona `APPDATA` (ou mockar `crash_ai.save_ai_keys`) em vez de
depender so da guarda; nao foi editado aqui.

## Revisao adversarial (vias encontradas abertas e fechadas)
Ver `docs/audits/CREDENTIAL_PROTECTION.md` secao 1. Probe original (32 vias): 8 passavam (ctypes CreateFileW/CopyFileW/msvcrt,
`shutil.copy2`, sqlite ATTACH, `sort /O`, `git diff --output`, `git config --file`) + asyncio Proactor + kill; todas bloqueadas
apos a correcao. Restante: ver limitacoes.

## Achados da guarda nas suites reais (violacoes - tarefas de Fase 2; testes NAO editados)
Ver `suite_tests_violations.log` e `suite_arkshop_web_violations.log` (cada linha traz o nodeid):
* tests que tentam rede externa/DNS: `test_catalog_paths`, `test_desktop_catalog_keeps_configured`, `test_diag_collector` (varios),
  `test_register_arkshop_servers`, `test_remote_agent_asm::..._ase_server_even_when_stopped` (gethostbyaddr),
  `test_shop_connectivity` (varios; um chama `cmd`), arkshop_web `test_app::TestCatalogPathAlignment::test_build_catalog_payload_uses_resolved_path`.
  Os testes passaram por tratarem a falha de rede, mas a sessao reprova por violacao registrada (comportamento desejado).
* tests que gravam DENTRO do repo (`plugin/arkshop_web/**`: `mkdir arkshop_web`, `admin_steamids.json`): `test_catalog_paths::
  test_load_settings_migrates_ephemeral_config_path` (FALHA), `test_diag_collector`, `test_diag_ui_page`, `test_shop_sync_permissions`.
* `tests/test_arkplayer_damage_format.py::test_cpp_format_matches_header` (FALHA): chama `vswhere` (toolchain C++); bloqueado de
  proposito. Deve ser marcado como requer-toolchain/mockado.
* Falhas funcionais NAO ligadas ao isolamento: `plugin/arkshop_web/tests/test_map_members.py::test_merged_sources_paginate_...`
  (esperava "Atualizado", obteve outro nome do proprio seed; nao verificado se ja falhava antes da guarda).
* Coleta: `tests/test_ssh_access.py`, `test_ssh_panel_ui.py`, `test_ssh_terminal_view.py` precisam de `paramiko`/`pyte` (nao instalados).
* Testes de continuidade (`tests/continuity`) usavam `git config` mutante em repo descartavel: agora permitido dentro do sandbox.

## Secao 10 / cenario 9
`scenario9_hook.log` (repo descartavel, hook real): placeholder passa; valor nao-placeholder em config protegido e `nvapi-` sao
BLOQUEADOS. `check_secrets --all` na arvore: 82 achados (fixtures de teste + `docs/config.json:969`), 12 alertas tracked-but-ignored.

## Reverter
Remover `-p ark_test_isolation.plugin` de `pytest.ini` e as chamadas `require_active()` dos dois conftest; os novos testes
(`tests/isolation/test_isolation_escapes.py`, `test_isolation_sentinels.py`) sao aditivos.
