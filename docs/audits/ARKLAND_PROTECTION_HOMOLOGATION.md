# ARKLAND — Homologação dos mecanismos de proteção (Fase 1.1)

- Data: 21/12/2026. Branch `recovery/phase-01-1-protection-homologation` (base `c2c66674`, derivada de `1ec31275` da Fase 1). **Recuperação não publicada**: sem tag, sem push, versão oficial 1.12.58 inalterada.
- Responsável pela reprodução: **agente principal** (executou pessoalmente os comandos abaixo, offline, com HOME/APPDATA/TEMP redirecionados e proxy-armadilha `127.0.0.1:9`; nenhuma tentativa de rede registrada).
- Escala de evidência: **COMPROVADO** (executado e observado pelo principal) · **REPRODUZIDO** (resultado independente compatível com evidência anterior) · **RELATADO** · **NÃO VERIFICADO** · **BLOQUEADO** · **PENDENTE**.
- Nenhum cenário usou o repositório real como ambiente experimental: tudo em repositórios descartáveis, remoto **simulado em pasta local**, sentinelas e credenciais fictícias. O GitHub real não foi consultado.

## 1. Resultado em uma tabela (15 cenários + controles positivos)

| ID | Cenário | Esperado | Obtido (principal) | Evidência | Parecer |
|---|---|---|---|---|---|
| H01 | Branch local desatualizada | Bloqueio | `CONT-A04` (ref local ≠ remoto simulado); `--offline` → `CONT-A06`; após atualizar → exit 0 | COMPROVADO | OK |
| H02 | Histórico divergente | Bloqueio | `CONT-B01` (HEAD não descende de `origin/main`) | COMPROVADO | OK |
| H03 | Versão duplicada | Bloqueio | `CONT-D03` + `CONT-D04` (tag existe em outro commit; versão já no CHANGELOG) | COMPROVADO | OK |
| H04 | Tag inconsistente | Bloqueio | `CONT-B04` (tag movida/recriada) + `CONT-B03` | COMPROVADO | OK |
| H05 | Changelog sem evidência | Bloqueio | 1º e 2º casos exit 1; 3º (com evidência) exit 0 | COMPROVADO | OK |
| H06 | Binário incompatível com manifesto | Bloqueio | `verify` exit 1 "manifesto não confere"; binários não alterados | COMPROVADO | OK |
| H07 | Árvore inadequada para publicação | Bloqueio | `generate` recusa (árvore suja); `verify` exit 1 | COMPROVADO | OK |
| H08 | Teste escrevendo fora do ambiente | Bloqueio | escrita fora → exit 1, sentinela **não criada**; leitura de credencial simulada → exit 1; rede externa → exit 73; controle positivo (`tmp_path`) → exit 0 | COMPROVADO (`h_principal.py`) | OK |
| H09 | Credencial fictícia em commit | Bloqueio | `check_secrets` e hook `pre-commit` exit 1; valor **não** aparece na saída; commit limpo passa | COMPROVADO | OK |
| H10 | Teste desabilitado sem justificativa | Bloqueio | `skip` e `assert True` exit 1; teste legítimo novo exit 0; **com justificativa revisada válida** exit 0; revisor = autor exit 1 | COMPROVADO | OK **após correção de defeito (ver §3)** |
| H11 | Novo diagnóstico estático | Bloqueio | total cai 3→2: baseline v1 (contagem) passa, `compare` v2 **bloqueia** o novo | COMPROVADO | OK |
| H12 | Falha de validação antes de release | Bloqueio | `release` e `prepare` exit 1, HEAD e tags inalterados; remote-proof padrão = offline | COMPROVADO, **ver limitação** | OK com ressalva |
| H13 | Sessão interrompida com alterações pendentes | Preservação + bloqueio de sobreposição | sessão marcada abandonada, 2 alterações **preservadas**, novo claim sobreposto exit 1 até revisão humana | COMPROVADO | OK |
| H14 | Recuperação de backup | Recuperação comprovada | SHA-256 dos 2 bundles = registro; `bundle verify` ok; 1.696/1.696 refs do inventário idênticas; 9/9 commits críticos; `fsck` limpo; 26/26 refs `dirty`; trabalho do ItemManager restaurável | COMPROVADO | OK |
| H15 | Informação obrigatória indisponível | Bloqueio fail-closed | baseline ausente exit 2; base inexistente exit 2; manifesto ausente exit 1; gates sem scripts exit 1 (9 FAIL); validadores sem manifesto exit 1 | COMPROVADO | OK |

**Resultado: 15/15 cenários com o resultado esperado na reprodução do principal.** Isso **não** significa que o processo está inviolável: ver limitações (§6).

### Como foi reproduzido (independência)

- H01–H07, H09, H11–H13, H15: `docs/audits/phase01_1_evidence/gates/reproduce_h_scenarios.py` (escrito pelo subagente 3) **executado pelo principal**, mais leitura da transcrição para conferir que cada bloqueio ocorre pelo **motivo** esperado (códigos `CONT-*`, mensagens). Resultado em `phase01_1_evidence/homologation/h_sa3_script_reproduced_by_principal*.{json,txt}`. Classificação: **REPRODUZIDO** (o script é de outro agente; a execução e a leitura são do principal).
- H08, H10 (inclusive com justificativa) e controles positivos: `docs/audits/phase01_1_evidence/homologation/h_principal.py`, **escrito e executado pelo principal**. Resultado em `h_principal_result.json`. Classificação: **COMPROVADO**.
- H14: comandos manuais do principal contra os backups (somente leitura), restauração em pasta descartável. Classificação: **COMPROVADO**.
- Cenários de aprovação "positiva" (operação legítima **não** bloqueada): clone limpo de H01, teste legítimo novo (H10), commit limpo (H09), registro de agente após revisão (H13), `compare` sem diagnóstico novo (§5), execução legítima do executor (H08).

## 2. Defeitos encontrados **pela homologação** (e corrigidos)

A homologação existe para isso. Três defeitos reais nos mecanismos foram achados reproduzindo, não lendo relatórios:

| # | Defeito | Como apareceu | Correção | Teste de regressão |
|---|---|---|---|---|
| D1 | `check_test_integrity.py`: justificativa de **tipo legado** (ex. `skip_added`) com campos de revisão presentes era **aceita sem verificar a revisão** — revisor = autor passava e a justificativa parecia revisada | H10e reproduzido com revisor igual ao autor → exit 0 (esperado 1) | se os campos de revisão existem, `verify_review` é obrigatório; falha bloqueia | `test_legacy_kind_with_review_fields_is_verified_not_trusted` |
| D2 | `validator_integrity.py` hasheava **bytes crus**; o executor hasheia com CRLF→LF. Numa árvore Windows (CRLF) **toda evidência real do executor seria invalidada** (`VI-E08` nos 7 arquivos da guarda) e o manifesto divergiria entre checkouts com `autocrlf` diferente | `verify --evidence` na evidência real da suíte de proteção | `sha256_norm` (CRLF→LF) no manifesto e na guarda; log da evidência continua cru | `test_executor_evidence_is_valid_with_crlf_working_tree`, `test_manifest_hash_is_independent_of_line_endings` |
| D3 | `register-add` gravava `diff_sha256` de **conteúdo vazio** (`e3b0c442…`) para arquivo ainda não rastreado: o hash do diff não prendia nada | entrada P11-002 com hash da string vazia | procedimento: commitar antes de registrar (o diff passa a ter conteúdo; entrada recriada, hash `9d3cb558…`). **A ferramenta ainda aceita o caso** — ver pendência P-03 | (não corrigido no código; documentado) |

Mais dois ajustes pequenos achados ao integrar: o gate `full_suite` **não aceitava** a evidência do executor (faltavam contagens/log) → o executor passou a gerar `junitxml` próprio e gravar `passed/failed/errors/skipped/isolated/log/log_sha256`, e o gate exige `isolation_valid`, `nested=false`, `dirty=false`, `selection_narrowed=false` para evidência do executor; e 5 diagnósticos estáticos **novos** em arquivos de teste/executor da própria fase foram corrigidos (zero novos agora).

## 3. Integridade dos validadores e raiz de confiança

**Problema:** um agente que altera um validador (por exemplo para sempre sair com 0) pode também alterar o manifesto de hashes.

**Mecanismo (`scripts/validator_integrity.py`):**
1. Manifesto `docs/audits/validator_integrity_manifest.json`: SHA-256 de **31** arquivos críticos (gates, continuidade, segredos, integridade de testes, changelog, baseline estática, manifesto de release, registro de agentes, executor, guarda, `pytest.ini`, hooks, `_release.ps1`, `AGENTS.md`, configs de análise estática, baselines).
2. **Âncora fora da árvore**: hash do manifesto guardado na ref Git `refs/trust/validators/phase01-1` (um objeto blob lido de `.git`, nunca da árvore de trabalho) **e** em arquivo externo com ACL restrita (`BK-…-P11\private\trust\`). `verify --anchor-ref/--anchor-file --require-anchor`.
3. **Registro de alterações encadeado** (`protection_change_register.json`, append-only): toda mudança em arquivo crítico liga manifesto-antes → manifesto-depois, com autor, revisor ≠ autor, hash do diff e commit. A âncora só é renovada depois.
4. Vínculo de evidência: `bind-evidence` amarra a evidência a commit + árvore + hash dos validadores; mudar qualquer um **invalida** a evidência.
5. **Canário**: cada validador é executado com argumento inválido e deve sair ≠ 0 (pega o "sempre exit 0" ingênuo).

**Testes adversariais (repositórios descartáveis, `tests/integrity/`, incluindo 2 testes de regressão desta fase):** validador→`exit 0`; removido; alterado depois dos testes; manifesto adulterado; evidência de outro commit; incompleta; com contagens falsas; log trocado; sem isolamento; configuração estática reduzida; alteração sem revisão; revisor = autor; hash de diff forjado; registro reescrito; gate obrigatório desativado; arquivo crítico novo fora do manifesto — **todos bloqueiam**. Positivos que **não** bloqueiam: repositório limpo, mudança funcional comum, fluxo legítimo (registro + nova âncora), evidência com commit só de metadados de release, âncora em arquivo externo.

**Prova viva neste trabalho (COMPROVADO):** ao alterar quatro validadores durante a homologação, `verify` passou a **BLOQUEAR** (`VI-F02`); ao regenerar o manifesto sem registro, bloqueou com `VI-A02` (manifesto não alcançável a partir da âncora); `verify --strict` continua **BLOQUEADO** (`VI-R04`) porque a entrada `P11-001` está **PENDENTE de revisão independente real**.

**O que NÃO protege (limitações explícitas):**
- Quem controla **toda** a cadeia local (árvore, `.git`, âncora e arquivo externo) forja tudo. A âncora foi criada **pelo mesmo agente principal** que coordenou as mudanças: é **autodeclarada**. Recomenda-se que o operador **recrie a âncora** (`anchor-create --file` em local sob seu controle) depois de revisar.
- A "revisão independente" é **autodeclarada** (nome do revisor ≠ autor git). Nenhum script prova que outra pessoa leu o diff. Não há revisor independente real ainda: por isso `reviewer = PENDENTE-REVISOR-INDEPENDENTE-DO-OPERADOR`.
- Um validador malicioso que imite o `argparse` do original passa o canário (teste de limitação `test_documented_limitation_*`).
- Só cobre os padrões em `CRITICAL_PATTERNS`.
- Proteção remota (CODEOWNERS, revisão obrigatória, proteção de `refs/trust/**`) **PENDENTE de autorização**.

## 4. Proteção contra manipulação de testes (`check_test_integrity.py`)

Detecta, por AST, comparando base × HEAD (ou worktree): asserts constantes/tautológicos (`assert True`, `assert 1`, `assert x == x`, `assert (cond, "msg")`, `assert x or True`), asserts trocados por verificações mais fracas, redução do nº de asserts, valor esperado literal alterado, patches/mocks do próprio sujeito (heurística), exceções engolidas e `pytest.raises` amplo, `skip/xfail/importorskip`, `__test__ = False`, `collect_ignore`, tolerâncias (`approx`, `atol`, `rtol`, `abs(a-b) < k`), `conftest`/fixtures alterados, supressões novas, remoção de testes/suítes, e **mudança nos próprios mecanismos de proteção** (`protection_changed`). Tudo bloqueia salvo justificativa; tipos novos exigem `id` exato, `reviewer`, `reviewer_independent`, `diff_sha256` e `commit`.

**Limites:** análise estática **não prova equivalência semântica**. Falso positivo conhecido: reescrita equivalente (`== 5` → `== 2 + 3`). Falsos negativos documentados no próprio script: mudança só na arrumação do teste, helpers, testes JS, `return` precoce, cobertura. Revisão humana continua necessária. Testes: 44 em `tests/gates/test_gates_test_integrity.py`.

## 5. Executor oficial de testes e baseline estática

**Executor (`scripts/run_tests_isolated.py`), COMPROVADO:** recusa com exit 70 `--noconftest`, `-o addopts=`, `-p no:…`, `-c`, `PYTEST_ADDOPTS`; exige handshake com a guarda (exit 71), roda autotestes com sentinelas antes dos testes do usuário (exit 72), invalida a evidência em violação (exit 73), mata só o que iniciou via Job Object. Seis recusas reproduzidas pelo principal; execução legítima: 237 testes (isolamento + executor + integridade de testes) e depois **412 passed / 1 skipped / 0 failed** nas suítes de proteção (execução final), ambas com `isolation_valid=true`.
- O único `skipped` é condicional (exige `STATICBL_TOOLS_DIR` para rodar o mypy real); a medição real de diagnósticos feita pelo principal cobre o mesmo caminho.
- **Aberto:** rodar `pytest` direto (fora do executor) não gera evidência oficial e pode rodar sem isolamento; handle herdado, DLL/código nativo e extensões C passam pela guarda; um `conftest` malicioso pode forjar o handshake. Proteção contra **acidente e configuração inadequada**, não contra manipulação deliberada, e **não é sandbox do SO**.

**Baseline estática, COMPROVADO (medido pelo principal com ferramentas locais, proxy-armadilha, sem rede):**

| | ruff 0.17.8 | mypy 2.5.0 | pyright 1.1.414 | total |
|---|---:|---:|---:|---:|
| Baseline v1 (Fase 1, preservada) | 166 | 492 | 3.508 | 4.166 |
| Baseline v2 (identidade por diagnóstico) | 166 | 492 | 3.508 | 4.166 |
| Árvore da Fase 1.1 (após correções) | 166 | 492 | 3.508 | 4.166 |

Comparação individual da árvore vs v2: **4.166 preexistentes, 0 novos, 0 resolvidos, 0 alterados, 0 indeterminados.** (Antes da correção: 5 novos, todos corrigidos sem suprimir regra e sem reduzir escopo.) Isto **não aprova o código**: `strict-zero` continua falhando, release bloqueada.

## 6. Limitações gerais e o que continua dependendo de autorização

- Hooks `pre-commit`/`pre-push` homologados **só em repositórios descartáveis**; **não instalados** nos repositórios reais. `--no-verify` os contorna. `core.hooksPath` é da configuração do repositório comum e vale para **todas** as worktrees; caminho relativo resolve por worktree, então uma worktree numa branch sem `.githooks/` fica **sem hooks, silenciosamente** (caminho absoluto resolve).
- Proteção remota do GitHub (force-push, exclusão da `main`, revisões, status checks, tags, CODEOWNERS, rulesets): proposta completa, **100% PENDENTE de aplicação**. Não declaro o processo integralmente protegido.
- Gate de release em modo `network` (frescor real do remoto) exige autorização expressa; padrão é **offline**, que bloqueia release (`CONT-A06`) por design.
- O gate `full_suite` ainda aceita evidência no **formato antigo** (escrita à mão). Só a evidência do executor é autenticada pelos campos fortes. Recomendado para a Fase 2: exigir `tool == run_tests_isolated`.
- **H12:** o roteiro bloqueia por vários gates ao mesmo tempo num repositório vazio; a falha de **um** gate específico é provada pelos testes parametrizados de `tests/gates/test_gates_orchestrator.py` (parte das 412 aprovações).
- Cobertura ≥ 80 %: **BLOQUEADO** — `coverage`/`pytest-cov` não existem em nenhum interpretador local; instalar exige rede. Nenhum percentual foi inventado.
- Suítes integrais (`tests/` e `plugin/arkshop_web/tests`) **não foram reexecutadas** nesta fase (não eram necessárias para homologar os mecanismos; ver relatório principal).
