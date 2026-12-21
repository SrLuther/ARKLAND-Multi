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

### Isolamento de testes (subagente 2)

- Guarda de isolamento carregada **antes** de qualquer `conftest` (`ark_test_isolation/guard.py`, `plugin.py`, via `pytest.ini`): AppData/perfil/SSH/bancos redirecionados, rede externa bloqueada, credenciais fictícias. Detalhes e limites: `docs/audits/CREDENTIAL_PROTECTION.md`, `docs/audits/phase01_evidence/isolation/`.
- Scanner de segredos: `scripts/check_secrets.py` (hook `pre-commit` e gate de release; nunca imprime o valor).
- Testes: `tests/isolation/` (104 passam no ambiente isolado de 21/12/2026). *(Entrada preenchida pelo coordenador na Fase 1.1; era um marcador pendente da Fase 1.)*

### Continuidade e hooks (subagente 1)

- Gate de continuidade Git, somente leitura e fail-closed: `scripts/check_release_continuity.py` (modos `release`, `ci`, `pre-push`, `audit`), exceções históricas documentadas em `docs/audits/continuity_known_exceptions.json`.
- Hooks locais `.githooks/pre-commit` e `.githooks/pre-push`, instalador `scripts/install_git_hooks.ps1` (não instalados nos repositórios reais). Proposta de proteção do GitHub: `docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md`.
- Testes: `tests/continuity/` e evidência em `docs/audits/phase01_evidence/continuity/`. *(Entrada preenchida pelo coordenador na Fase 1.1; era um marcador pendente da Fase 1.)*

### Pendências conhecidas

- Release oficial segue **bloqueada** enquanto `static_analysis_baseline.py strict-zero` falhar (baseline > 0).
- Evidência de suíte integral isolada, builds de plugin e manifesto ainda não existem para nenhuma versão.

## Fase 1.1 — Recuperação não publicada

Branch `recovery/phase-01-1-protection-homologation` (base `1ec31275`, da Fase 1). Nada foi publicado, instalado ou
implantado; sem tag, sem push; versão oficial **1.12.58** inalterada. Escopo: mecanismos de proteção do processo de
desenvolvimento (sem alteração funcional do produto). Relatório: `docs/audits/ARKLAND_RECOVERY_PHASE_01_1.md`;
homologação: `docs/audits/ARKLAND_PROTECTION_HOMOLOGATION.md`; evidências: `docs/audits/phase01_1_evidence/`.
Rollback geral de qualquer item abaixo: `git revert <commit>` na branch da Fase 1.1 (nada foi mesclado; apagar a branch e a
worktree é decisão do operador). Cada item lista seu commit.

### P11-01 Executor oficial isolado de testes — `7f16ac70`
- **Problema:** `pytest` direto ainda permitia desligar a guarda (`--noconftest`, `-o addopts=`, `-p no:…`, `PYTEST_ADDOPTS`); subprocesso podia ficar sem guarda via `sitecustomize`/`PYTHONPATH`.
- **Justificativa:** toda execução oficial precisa de isolamento **comprovado**, não presumido.
- **Arquivos:** `scripts/run_tests_isolated.py`, `ark_test_isolation/{guard,plugin,selftest,__init__}.py`, `tests/executor/`, `tests/isolation/test_isolation_{adversarial,escapes}.py`, `.gitignore` (`artifacts/isolated_runs/`).
- **Evidência / resultado:** 6 recusas (exit 70) reproduzidas pelo principal; execuções legítimas com `isolation_valid=true`; 412 passed / 1 skipped / 0 failed nas suítes de proteção (execução final).
- **Limitações:** protege contra acidente/configuração inadequada; **não é sandbox do SO**; handle herdado, DLL/código nativo e `conftest` malicioso passam; `pytest` direto continua possível (sem evidência oficial).

### P11-02 Detecção de manipulação de testes — `45016c21`
- **Problema:** trocar uma asserção por `assert True` não era detectado.
- **Arquivos:** `scripts/check_test_integrity.py`, `tests/gates/test_gates_test_integrity.py`.
- **Evidência / resultado:** 44 testes; defeito D1 achado na homologação (justificativa legada com revisão **não verificada**) corrigido com teste de regressão.
- **Limitações:** análise estática não prova equivalência semântica; revisor independente é autodeclarado.

### P11-03 Scanner de segredos + auditoria sanitizada — `db47e9c5`
- **Problema:** chave só-letras em arquivo não protegido escapava (`plugin/CustomShop/catalog.json`).
- **Arquivos:** `scripts/check_secrets.py`, `tests/isolation/test_check_secrets.py`, `docs/audits/ARKLAND_SECRETS_AUDIT.md`.
- **Resultado:** scanner reproduzido pelo principal: 83 achados, 12 alertas, saída sem valores. **Rotação RECOMENDADA, não executada.**
- **Limitações:** binários/grandes não escaneados; histórico remoto não consultado.

### P11-04 Inventário de worktrees e preservação da worktree 02 — `bc042ce5`
- **Arquivos:** `docs/audits/ARKLAND_WORKTREE_INVENTORY.md`, `phase01_1_evidence/preservation/`. Cópia integral dos não rastreados da worktree 02 fora do repositório (zip + hashes).

### P11-05 Baseline estática v2 por diagnóstico — `bdac8d68`
- **Problema:** comparar só o total deixa uma redução mascarar um erro novo.
- **Arquivos:** `scripts/static_analysis_baseline.py`, `docs/audits/static_baseline/baseline_v2.json` (v1 preservada), `tests/gates/test_static_identity.py`.
- **Resultado:** 166 / 492 / 3.508; `compare`: 0 novos. **Limitação:** não aprova o código; `strict-zero` ainda falha.

### P11-06 Documentação de gates, proposta do GitHub e hooks — `a65e127f`
- **Arquivos:** `docs/audits/{RELEASE_GATES,GITHUB_MAIN_PROTECTION_PROPOSAL}.md`, `docs/AGENT_COORDINATION.md`, `phase01_1_evidence/hooks/`. **Tudo da proposta do GitHub permanece PENDENTE de aplicação remota.**

### P11-07 Governança do `AGENTS.md` — `ed94e16a`
- **Problema:** numeração duplicada; regras conflitantes com a realidade de recuperação.
- **Resultado:** seção duplicada → `5A`; seções 15–20 (política temporária de commits, política definitiva de release, cobertura, executor, coordenação, matriz de aplicação). **Limitação:** cobertura BLOQUEADA (sem `coverage` offline).

### P11-08 Integridade dos validadores, âncora e gates offline — `d82cdf88` + registro/âncora (commit seguinte)
- **Problema:** um agente que altera o validador altera também o manifesto.
- **Arquivos:** `scripts/validator_integrity.py`, `scripts/check_release_gates.py`, `scripts/check_release_continuity.py`, `tests/integrity/`, `docs/audits/validator_integrity_manifest.json`, `docs/audits/protection_change_register.json`; âncora na ref `refs/trust/validators/phase01-1` e em arquivo externo.
- **Resultado:** adversariais bloqueiam; defeitos D2 (CRLF×LF) e D3 (diff vazio) achados e tratados. **Limitações:** âncora criada pelo mesmo agente (autodeclarada); revisão independente **PENDENTE** (`verify --strict` bloqueia); proteção remota pendente.

## Fase 2 — segurança, isolamento e credenciais (não publicada)

Branch `recovery/phase-02-sec` (base `361d6e87`). Sem alteração da versão oficial (1.12.58), sem push/release/deploy.

### SEC-01 H08, raízes proibidas reais e violações de filhos (R-01/R-04/R-08)
- **Causa:** H08a/b passavam por falha genérica (o executor remove variáveis de ambiente e o corpo do teste usava `os.environ[...]` → `KeyError`); as raízes proibidas vinham de `%APPDATA%` do ambiente de lançamento; violações em processos filhos não eram vistas.
- **Solução:** `h_principal.py` usa caminhos literais e exige exit 73 + `isolation_violated` + violação registrada; `_real_forbidden()` deriva do perfil real por Known Folders (`SHGetKnownFolderPath`), independente do ambiente; evidência registra `forbidden_read_roots` (contagem, SHA-256 e caminhos-padrão com o perfil mascarado, sem conteúdo); a guarda grava cada violação em `<sandbox>/_exec/violations.log` e o plugin promove as de processos filhos que atingem dados (escrita/leitura/rede externa/MySQL/registro) a violações da sessão; bloqueios de política de execução do filho (ex.: `git remote`) ficam em `handshake_end.child_policy_blocks` (informativo).
- **Limitação:** testes de `tests/isolation` e `tests/executor` provocam violações de propósito e não promovem as de filhos.

### SEC-02 `register-add` com diff vazio (R-05/P-03)
- **Causa:** arquivo não rastreado/sem alteração gerava o hash do diff vazio (`e3b0c442…`).
- **Solução:** `register-add` recusa arquivo não rastreado e diff vazio; `--commit HEAD`/SHA é resolvido para o SHA completo (caminho simples pós-commit); help esclarece que `--reviewer` é nome declarado, não prova de independência.

### SEC-03 `gate_full_suite` e baseline estática (R-02/R-15/R-09)
- **Causa:** evidência manuscrita/legada (sem `tool`) passava; `compare` ignorava Python/pacotes diferentes; erratum do relatório da Fase 1.1.
- **Solução:** o gate exige `tool == run_tests_isolated`, recalcula digest, contagens do junit, suíte `all`, violações == 0, autoteste e hashes dos arquivos da guarda; `static_analysis_baseline compare` bloqueia quando `python`/`packages_sha256` diferem (`--allow-env-drift` aceita com aviso); alertas "rastreado mas ignorado" corrigidos para 6+6 no relatório da Fase 1.1.

### SEC-04 WEB-09 testes e credenciais reais
- **Solução:** fixture autouse (`tests/conftest.py`, `plugin/arkshop_web/tests/conftest.py`, helper `ark_test_isolation/userdirs.py`) redireciona APPDATA/LOCALAPPDATA/USERPROFILE/HOME por teste para tmp; teste de regressão com sentinela confirma que `cloud_credentials.json` real permanece intocado.

### SEC-05 Credenciais, templates e backups sensíveis
- `.gitignore` (config operacional local, backups, bundles), `config.json.example` para ChatArkland/CustomDinoDeliver/FazendaRecursos/Moderation (campos sensíveis vazios), `check_secrets` bloqueia nomes de backup/credencial e `git add -f` de configuração protegida ignorada, e `docs/CREDENTIAL_ROTATION_WEBAPIKEY.md` (procedimento; nada executado, histórico não reescrito).

### SEC-06 Backups
- `scripts/git_bundle_backup.ps1`: bundle datado em pasta nova fora do repositório, SHA-256 e `git bundle verify`. `install_git_hooks.ps1` conferido em clone descartável (instala/desinstala só `core.hooksPath` local; nenhum repositório real alterado).

### SEC-07 Manifesto e registro de alterações
- Manifesto regenerado (32 arquivos críticos: `ark_test_isolation/userdirs.py` é novo) e entrada `P2-SEC-001` acrescentada via `register-add` (commit `HEAD` resolvido; revisor **declarado como pendente**). A âncora **não** foi recriada e `P11-001` **não** foi fechado: `validator_integrity.py verify` continua BLOQUEADO apenas por `VI-R04` (P11-001 em PENDING deixou de ser a última entrada). Cabe ao operador fechar P11-001, revisar e renovar a âncora.
- Sem simplificação de mecanismos nesta fase: nenhum redundante com justificativa técnica clara foi encontrado.
