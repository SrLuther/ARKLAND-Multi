# ARKLAND — Relatório da Fase 1.1: consolidação, homologação e fortalecimento das proteções

- Data: 21/12/2026. Branch `recovery/phase-01-1-protection-homologation` · worktree `D:\DOC\arkland-recovery-phase01-1` · base `1ec31275` (fim da Fase 1) · **Recuperação não publicada**.
- Escala de evidência: **COMPROVADO** (executado e observado pelo agente principal) · **REPRODUZIDO** · **RELATADO** (informado por subagente, sem reprodução do principal) · **NÃO VERIFICADO** · **BLOQUEADO** · **PENDENTE**.
- **Nenhum valor de credencial consta neste relatório.** Nada foi mesclado, enviado, publicado, instalado ou implantado. Versão oficial **1.12.58** inalterada.

## 1. Novo status do caso e andamento geral

| Frente | Status |
|---|---|
| Preservação do trabalho | **Reforçada.** Worktree 02 preservada integralmente (cópia verificada); ItemManager de 21/12 recopiado e conferido; nenhuma branch, stash, tag ou worktree removida. |
| Backups | **Íntegros e recuperáveis (H14 reproduzido).** B5 com acesso restrito (verificado). |
| Segredos | **Auditoria concluída e sanitizada.** 1 chave possivelmente real **versionada em `main`** (WebApiKey do CustomShop, em 2 arquivos); rotação **recomendada, não executada**. Chaves de IA do operador seguem **vazias**. |
| Proteções | **Homologadas em ambiente descartável: 15/15 cenários com o resultado esperado.** 3 defeitos reais dos próprios mecanismos achados e corrigidos. |
| Qualidade estática | **0 diagnósticos novos** (166/492/3.508 = 4.166, iguais à Fase 1). O código continua **longe do zero** exigido para release. |
| Release | **Segue BLOQUEADO**, como deve: versão 1.12.58 já usada, 4.166 diagnósticos, revisão independente pendente, evidência integral inexistente. |
| Código funcional | **Intocado nesta fase** (por mandato). O trabalho do ItemManager continua só na pasta principal, sem commit. |

**Rumo ao "estável":** a Fase 1.1 fecha a *camada de proteção* (nada vai para produção sem prova) mas **não torna o código mais estável por si**: isso começa na Fase 2 (§34). Resultado final: **Recomendado para aprovação com ressalvas** (§36).

## 2. Resumo executivo

1. **Preservação:** a única lacuna da Fase 1 (conteúdo dos não rastreados da worktree 02) foi fechada: 38.390 arquivos copiados, 38.367 em zip comum + 23 em pasta protegida; amostra de 300 arquivos do zip comparada ao original pelo principal: 300/300 idênticos.
2. **B5:** ACL reduzida a **SYSTEM + operador**, herança desativada; 9 arquivos com SHA-256 idêntico antes/depois; operador mantém leitura. COMPROVADO (principal reverificou ACL e hashes).
3. **Segredos:** 83 achados + 12 alertas classificados individualmente (RELATADO pela classificação; **contagem reproduzida pelo principal**); histórico local varrido (2.829 commits).
4. **15 cenários** reproduzidos pelo principal (H01–H15). Três defeitos achados **pela reprodução** e corrigidos com teste de regressão (§26).
5. **Executor oficial** `scripts/run_tests_isolated.py` com allowlist de argumentos, handshake com a guarda, Job Object e evidência com contagens: as 6 formas de desligar a guarda são recusadas.
6. **Integridade dos validadores:** manifesto de 31 arquivos + âncora fora da árvore + registro encadeado; o próprio verificador **bloqueou** as alterações feitas durante a fase até serem registradas.
7. **Riscos que merecem sua atenção imediata** (§32): chave real no histórico de `main`; `plugin/CustomShop/bin/config.json` na pasta principal tem a chave preenchida e é arquivo **rastreado** (um `git add -A` descuidado a commita); a "revisão independente" é, por ora, só do agente.

## 3. Estado inicial (COMPROVADO)

| Elemento | Esperado (prompt) | Observado |
|---|---|---|
| HEAD da branch da Fase 1 | `1ec31275` | `1ec31275`, limpa exceto o prompt da 1.1 (não rastreado) |
| `main` / `origin/main` (ref local) | `28c0db95` | `28c0db95` |
| `reconcile/v1.12.52-into-main` | `c084be42` | `c084be42` |
| Worktrees | 38 | 38 → **39** com a desta fase |
| Stashes / tags | 10 / 545 | 10 / 545 (inalterados ao fim) |
| Branches | 48 | 43 locais + 6 remotas = **49** (as 48 + a desta fase) — sem divergência |
| Refs de preservação | "129" (resumo da Fase 1) | **129 em `refs/preserve/`** = **69** em `phase01/` (26 dirty + 9 named + 24 reflog-only + 10 stash) + **60** em `phase01-20261218/` (criadas pela **sessão de 18/12**) |
| Sessões concorrentes | — | nenhuma sessão de agente; só processos de extensões do VS Code |

Correção a mim mesmo: em mensagem anterior apontei "69 em vez de 129" como erro do relatório da Fase 1. **Não era erro**: 129 é o total de `refs/preserve/`; 69 é o subconjunto da Fase 1.

## 4. Escopo autorizado
Os 12 itens do §3 do prompt (preservação complementar, permissões dos backups sensíveis, auditoria local de segredos, homologação independente, integridade dos validadores, executor isolado, baseline estática, `AGENTS.md`, inventário de worktrees, correções restritas aos mecanismos de proteção, testes dos mecanismos, documentação/commits locais). **Não** abrange correções funcionais. Todas as proibições (§4 do prompt) e a restrição **offline** foram respeitadas (§27).

## 5. Branch e worktree utilizadas

| Item | Valor |
|---|---|
| Branch de origem / commit de origem | `recovery/phase-01-development-integrity` · `1ec31275` (permanece **intacta**) |
| Branch de destino | `recovery/phase-01-1-protection-homologation` |
| Worktree | `D:\DOC\arkland-recovery-phase01-1` |
| Sessão | agente principal + 3 subagentes simultâneos (§22) |
| Pasta principal / `main` / `reconcile` / worktree original da Fase 1 | **não usadas** para trabalho |

## 6. Trabalhos preexistentes identificados
- 60 refs `refs/preserve/phase01-20261218/*` (sessão de 18/12): preservadas, não alteradas.
- 26 snapshots `dirty/*` e 10 stashes: preservados. Inventário mostra 28 de 39 worktrees com alterações pendentes.
- ItemManager (21/12) na pasta principal: não commitado; ref `dirty/01-arkland-multi` confere por hash (após normalizar CRLF/LF); cópia extra verificada fora do repositório.
- O prompt da 1.1, não rastreado na worktree da Fase 1, foi **copiado** para a worktree nova e commitado (`c2c66674`); a cópia na worktree da Fase 1 permanece como estava.

## 7. Preservação complementar da worktree 02 (COMPROVADO parcialmente)
- A worktree existe; os 38.390 arquivos não rastreados continuam lá (1,255 GB), 0 ausentes. São o **Python 3.12 portátil** (`.python-full`: stdlib e ~35,6 mil arquivos de site-packages). **Nenhum código do ARKLAND.** Impacto de uma perda futura: baixo.
- Cópia verificada em `BK-20261221-0840-P11\worktree02\` (zip + manifesto com caminho, tamanho e SHA-256); 23 arquivos marcados como possivelmente sensíveis ficaram em `private\` (provável falso positivo de código de biblioteca).
- **Reproduzido pelo principal:** zip com 38.367 entradas; 300 sorteados == originais (300/300). O restante e a restauração completa: **RELATADO** (subagente restaurou em pasta temporária e comparou 38.390/38.390).
- **NÃO VERIFICADO:** os 2.899 arquivos **rastreados** modificados continuam só no patch do backup B3 (606 MB); o patch não foi restaurado. Não executei `git add`/`git status` na worktree 02 (evita o travamento da Fase 1).

## 8. Situação das permissões do B5 (COMPROVADO)
- Localização: `C:\Users\Ciano\ARKLAND-recovery-backups\BK-20261221-0130\sensitive-local-only`.
- Antes: tudo herdado (SYSTEM, Administrators, operador). Agora: **SYSTEM e o operador**, herança desativada, exatamente 2 entradas por item (principal reverificou 9 arquivos). Hashes: os nomes das subpastas são prefixos dos SHA-256 e **conferem** com os arquivos atuais; operador lê a lista e copia com hash igual.
- Rollback: ACL original salva em `BK-…-P11\private\acl_rollback\`; `icacls /restore` exige elevação, então o rollback testado é `icacls <B5> /reset /t /q` (volta a herdar). Não alterei a pasta do usuário, o volume, o repositório nem outros backups. Mesma ACL aplicada ao `private\` do backup novo.
- **Pendente (fora do escopo autorizado):** B1–B4 e B6 continuam com ACL herdada; B1 contém bundles do repositório inteiro, que incluem histórico com a WebApiKey (ver §9).

## 9. Resultado da auditoria dos segredos
Documento sanitizado: `docs/audits/ARKLAND_SECRETS_AUDIT.md` (nenhum valor; identificadores opacos `SEC-nnn`).

| Item | Resultado |
|---|---|
| Scanner `check_secrets.py --all` | **83 achados + 12 alertas "rastreado mas ignorado"** — COMPROVADO (principal); saída sem valores (confirmado). Eram 82 + 12: o subagente 1 corrigiu uma lacuna (chave só-letras) e o achado novo é `plugin/CustomShop/catalog.json`. |
| Possível segredo real | **2 achados (SEC-001, SEC-083), a mesma WebApiKey do CustomShop** em `docs/config.json` e `plugin/CustomShop/catalog.json`. Valor com 31 caracteres, **versionado em `main`, `reconcile` e nesta branch** (COMPROVADO pelo principal). Está em ~18–19 commits do histórico local (RELATADO). |
| Credencial fictícia de teste | 81 achados (RELATADO; classificação individual no documento) |
| Segredo real **confirmado** | 0 — confirmar exigiria testar em serviço real (proibido). **Não é falso positivo** por não ter sido confirmado. |
| Alertas "rastreado mas ignorado" (12) | **6 configurações sem credencial + 6 falsos positivos** (binários, scripts, README) — RELATADO. *Erratum (fase 2, R-09): a versão original desta linha dizia "5 + 7", o que está errado; a classificação correta é 6+6, como no relatório detalhado §6.* |
| Histórico local | 2.829 commits varridos (`git log --all`, inclui `refs/preserve/**` e stashes): acertos = falsos positivos (strings PEM em DLLs), fixtures fictícios (41 webhooks idênticos aos de teste) e artefatos de pytest em stashes (classificados **Indeterminado**). Nenhum arquivo SSH real no histórico. **Não coberto:** reflog expirado, blobs em binários compactados, remoto. |

**Correção a uma afirmação da Fase 1:** a Fase 1 disse que `plugin/CustomShop/bin/config.json` versionado "contém uma WebApiKey". **Não contém**: no commit está **vazio** (em `HEAD`, `main` e `reconcile`). A chave preenchida está (a) nos dois arquivos acima, versionados, e (b) na **cópia de trabalho** de `bin/config.json` na pasta principal, que é arquivo **rastreado e modificado** (risco de commit acidental).

Distinções exigidas: **armazenamento indevido: sim** (SEC-001/083). **Exposição: sem evidência neste ambiente offline; remoto não consultado → NÃO VERIFICADO.** **Utilização indevida: impossível verificar** (sem logs de acesso). Ausência de evidência **não** prova ausência de vazamento.

## 10. Situação das credenciais (COMPROVADO, valores nunca lidos para relatório)
- `cloud_credentials.json` (AppData): JSON válido, **chaves NVIDIA e OpenAI vazias**, igual à Fase 1. Não toquei, não reinseri, não rotacionei.
- AppData `config.json`: 3 segredos preenchidos (armazenamento apropriado, fora do repositório). `servers.json`: senhas RCON/admin **com menos de 8 caracteres** (fracas; só o comprimento foi registrado). `.env` da pasta principal: ignorado e não rastreado, 2 chaves de API preenchidas.
- **Rotação recomendada ao operador:** WebApiKey do CustomShop (SEC-001/083) e avaliação das senhas fracas. **Não executada.** Qualquer remoção do arquivo do índice, substituição por placeholder ou reescrita de histórico exige autorização expressa.

## 11. Resultado dos 15 cenários obrigatórios
**15/15 com o resultado esperado** na reprodução do principal (detalhe por cenário, comando, código de saída e limites em `docs/audits/ARKLAND_PROTECTION_HOMOLOGATION.md` §1). Commit avaliado: `d82cdf88` (scripts de proteção idênticos aos do HEAD final). H08 e H10 (com e sem justificativa) foram **escritos e executados pelo principal**; H01–H07, H09, H11–H13 e H15 pelo roteiro do subagente 3, **executado e lido** pelo principal (REPRODUZIDO); H14 por comandos manuais do principal. Evidências: `phase01_1_evidence/homologation/`.

## 12. Validações adversariais adicionais
`tests/integrity/` (repositórios descartáveis): validador→`exit 0`, removido, alterado após os testes, manifesto adulterado, evidência de outro commit/incompleta/com contagens falsas/log trocado/sem isolamento, configuração estática reduzida, alteração não revisada, revisor = autor, hash de diff forjado, registro reescrito, gate obrigatório desativado — **todos bloqueiam**; positivos legítimos não bloqueiam. `tests/isolation/test_isolation_adversarial.py`: tentativas de burlar a guarda (sitecustomize falso, PYTHONPATH/PYTHONHOME, env adulterado) — **1 bug real da guarda corrigido**; limites não corrigíveis registrados (§28).

## 13. Integridade dos validadores
Ver `ARKLAND_PROTECTION_HOMOLOGATION.md` §3. Raiz de confiança adotada: **ref Git `refs/trust/validators/phase01-1` + arquivo externo com ACL restrita**, mais registro encadeado. COMPROVADO: `verify` com as âncoras = ÍNTEGRO; `verify --strict` = **BLOQUEADO** (entrada `P11-001` pendente de revisão independente). **A âncora foi criada pelo agente principal: é autodeclarada.** Recomendo que o operador recrie a âncora após revisar.

## 14. Proteção contra manipulação de testes
`check_test_integrity.py` detecta tautologias, enfraquecimento, valor esperado trocado, mocks do sujeito, exceções engolidas, skip/xfail, tolerâncias, fixtures/conftest, supressões, remoção de testes e mudança nos próprios mecanismos (`protection_changed`). Homologação achou o defeito D1 (justificativa legada com campos de revisão não verificada). Análise estática **não prova equivalência semântica**.

## 15. Executor oficial de testes
`scripts/run_tests_isolated.py` — implementado, testado e reproduzido (recusas exit 70; handshake 71; autotestes 72; violação 73; timeout 75). Gera evidência com commit, árvore, `dirty`, hashes da guarda e, **após a homologação**, contagens e log (`junitxml` próprio). Limites e classes de proteção em `ARKLAND_PROTECTION_HOMOLOGATION.md` §5. **Rodar `pytest` direto continua possível** (sem evidência oficial).

## 16. Baseline de análise estática (COMPROVADO)
Ferramentas locais, sem rede: ruff 0.17.8, mypy 2.5.0, pyright 1.1.414, Python 3.12.9. v1 preservada (166/492/3.508); `baseline_v2.json` com identidade por diagnóstico, configs com hash, ambiente, comandos, commit/árvore (medida em clone descartável raso do commit limpo da Fase 1).

## 17. Comparação individual dos diagnósticos (COMPROVADO)
Árvore da Fase 1.1 vs v2: **4.166 preexistentes · 0 novos · 0 resolvidos · 0 alterados · 0 indeterminados.** Passo intermediário: 5 novos (mypy `ctypes.Structure`, `Path(str | None)`, import de helper no pyright) em arquivos desta fase, **corrigidos sem suprimir regra e sem reduzir escopo**. Demonstração de que o total sozinho engana: H11 (total cai 3→2 e o `compare` bloqueia o novo). **Não aprova o código.**

## 18. Alterações no `AGENTS.md`
Segundo "5." → **5A** (sem quebrar referências 6–14); seções **15–20**: política temporária de commits de recuperação, política definitiva de release, cobertura, execução oficial pelo executor, coordenação de agentes, matriz de aplicação por regra. Commit `ed94e16a`.

## 19. Resolução dos conflitos de governança
Resolvidos conforme as decisões do operador (14.1–14.7). **Ficam para o operador (9 itens, em `AGENTS.md`):** fim da exceção temporária; autorizar `coverage`/`pytest-cov` e definir medição; regra do cofre de credenciais × configs rastreadas; quem é "revisor independente"; renumeração completa (opcional); `CLAUDE.md` inexistente; instalar hooks nos repositórios compartilhados / `.gitattributes eol=lf`; próxima versão oficial; regras 3, 5 e 7 permanecem só por revisão.

## 20. Inventário das worktrees (RELATADO pelo subagente; contagens-chave conferidas)
`docs/audits/ARKLAND_WORKTREE_INVENTORY.md`: **39** worktrees (**COMPROVADO** pelo principal), **28** com alterações pendentes, 11 limpas, nenhuma removida, nenhuma ausente; escrita nas últimas 2 h só nas de recuperação; única sessão ativa é a pasta principal. Cada worktree com os campos do §15 do prompt, classificação, risco e recomendação. Classificar como "duplicada/abandonada/temporária" **não autoriza exclusão**.

## 21. Trabalhos exclusivos identificados (RELATADO)
- **Commits exclusivos vs `reconcile`: 0 em todas as worktrees da linha de produto**: todo HEAD é ancestral. O único trabalho possivelmente exclusivo está em **alterações não commitadas**.
- Estimativa do subagente: **1.372 arquivos de código "exclusivo provável"** (o `reconcile` não alterou o arquivo), dos quais **1.314 na worktree 03** (`feature/ascension-alpha-catalog`, em `%TEMP%`); pode haver alteração em massa de fim de linha: **NÃO VERIFICADO**. Nome parecido ≠ equivalência. Nada foi integrado.
- **ItemManager de 21/12** (remoção de regras, correção do cooldown em branco→"não alterado", testes): preservado, **não portado**, `moderation.js?v=7→8` **não** alterado. Reservado para autorização posterior.

## 22. Coordenação dos subagentes
| Subagente | Escopo | Resultado | Revisão do principal |
|---|---|---|---|
| 1 Preservação/segurança | worktree 02, B5, segredos, inventário | entregue | ACL e hashes do B5, amostra do zip, ausência do valor nos docs, contagem do scanner **reproduzidos**; classificação individual e inventário **RELATADOS** |
| 2 Isolamento/integridade de testes | executor, guarda, manipulação de testes | entregue | 6 recusas, execução legítima e suítes **reproduzidas**; achei D1 e 5 diagnósticos novos |
| 3 Gates/continuidade/governança | integridade de validadores, baseline v2, hooks, `AGENTS.md` | entregue | roteiro H **reproduzido** (13/13) e lido; achei D2 e D3; gate `full_suite` incompatível com o executor (corrigido) |

- Os três **caíram por erro de conexão da API** (não por restrição de rede da fase) logo no início; retomei os três pelos transcritos e **mandei reverificar o disco** antes de continuar. Nenhum trabalho foi perdido.
- O subagente 3 matou **só o próprio** processo `pytest` travado (PID dele). Escopos de arquivo disjuntos; **sem conflitos de edição**. Nenhum subagente ampliou autorização.

## 23. Arquivos modificados (por tema)
Executor/guarda: `scripts/run_tests_isolated.py`, `ark_test_isolation/*`, `tests/executor/`, `tests/isolation/*`, `.gitignore`. Integridade de testes: `scripts/check_test_integrity.py`. Segredos: `scripts/check_secrets.py`. Gates: `scripts/check_release_gates.py`, `check_release_continuity.py`, `validator_integrity.py` (novo), `static_analysis_baseline.py`. Testes: `tests/gates/*`, `tests/integrity/`. Dados: `docs/audits/static_baseline/baseline_v2.json`, `validator_integrity_manifest.json`, `protection_change_register.json`. Documentos: `AGENTS.md`, `RELEASE_GATES.md`, `GITHUB_MAIN_PROTECTION_PROPOSAL.md`, `AGENT_COORDINATION.md`, `ARKLAND_SECRETS_AUDIT.md`, `ARKLAND_WORKTREE_INVENTORY.md`, `ARKLAND_PROTECTION_HOMOLOGATION.md`, este relatório, `RECOVERY_CHANGELOG.md`, `docs/PROMPTS/FASE_01_1_…md`. **Nenhum arquivo funcional de plugin, produto, servidor ou configuração operacional foi alterado.**

## 24. Commits locais criados
Todos "(phase 1.1, unpublished)", com trailer de coautoria; scanner de segredos limpo em cada um (executado manualmente: o hook **não** está instalado). Lista em `git log c2c66674..HEAD` (ver `RECOVERY_CHANGELOG.md` P11-01…P11-08). Um commit foi **bloqueado pelo próprio scanner** (fixture com formato de segredo escrita como literal) e refeito com o valor montado em runtime.

## 25. Resultados das validações
Todas as execuções abaixo foram feitas **pelo principal**, offline, com HOME/APPDATA/TEMP redirecionados e proxy-armadilha; classificação **COMPROVADO** salvo indicação.

| Validação | Resultado | Evidência |
|---|---|---|
| Suítes de proteção pelo executor oficial (`tests/isolation tests/executor tests/integrity tests/gates tests/continuity`) | **412 passed, 1 skipped, 0 failed, 0 errors** em 15 min 26 s; `isolation_valid=true`, `nested=false`, `exit_code=0`. **Seleção parcial e árvore suja → evidência de homologação, não de release.** | `homologation/ev_protection_final.json` (XML em backup externo; hash confere) |
| Cenários H01–H15 | **15/15** com o esperado (13 do roteiro do subagente 3 reexecutados + 10 do roteiro do principal, contra o HEAD `d82cdf88`) | `homologation/h_principal_result.json`, `h_sa3_script_reproduced_by_principal*` |
| Recusas do executor (`--noconftest`, `-o addopts=`, `-p no:…`, `PYTEST_ADDOPTS`, `-c`) | 5/5 exit 70 (+ autoteste exit 0) | console do principal; testes em `tests/executor/` |
| Baseline estática (`compare` vs v2) | **0 novos**; 4.166 preexistentes; 166/492/3.508 | `homologation/static_compare_after_fix.json` |
| Scanner de segredos (`--all`) | 83 achados, 12 alertas; saída sem valores | reproduzido pelo principal |
| Validadores (`validator_integrity.py verify`) com âncora ref + arquivo | **ÍNTEGRO** (31 arquivos, cadeia do registro, canário) | console do principal |
| Idem com `--strict` | **BLOQUEADO** (`VI-R04`: entrada `P11-001` pendente de revisão independente) — **esperado** | console do principal |
| Recuperação de backup (H14) | SHA-256 dos 2 bundles == registro; 1.696/1.696 refs do inventário idênticas (as 38 refs a mais do bundle são os HEADs das worktrees); 9/9 commits críticos; `fsck` limpo; 26/26 `dirty`; ItemManager restaurável | comandos manuais do principal |
| Integridade de encerramento | `main` `28c0db95`, `reconcile` `c084be42` (0 alterações rastreadas), branch da Fase 1 `1ec31275`: **inalterados**. 39 worktrees (38 + a desta fase), 10 stashes, 545 tags, 43 branches locais + 6 remotas, 129 refs em `refs/preserve/` (inalteradas) + 1 ref nova `refs/trust/validators/phase01-1`. `cloud_credentials.json`: **idêntico** (55 bytes, mesma data de 18/12, mesmo prefixo de hash, chaves de IA vazias). B5 com 2 entradas de ACL. Configuração de remotos do Git não modificada. | console do principal, 21/12/2026 |
| Versão oficial | **1.12.58** (inalterada; nenhuma tag, nenhum push) | `git tag` = 545 |

**Não executado nesta fase (por escolha, registrado):** suítes integrais `tests/` e `plugin/arkshop_web/tests` (a Fase 1 mediu 1.212 passed / 2 failed / 3 errors e 1.723 passed / 1 failed; **não reexecutadas**, portanto nada novo a afirmar sobre elas); cobertura (**BLOQUEADO**); `test_end_to_end_with_real_mypy` (`skipped` sem `STATICBL_TOOLS_DIR`).
**Falhas "preexistentes" aqui são as da Fase 1 (RELATADO nesta fase):** não as reproduzi na árvore de referência; **não** as declaro comprovadas por constarem em relatório anterior.

## 26. Falhas encontradas
**Nos mecanismos (corrigidas, com teste de regressão):** D1 justificativa legada com revisão não verificada; D2 CRLF×LF no hash invalidava toda evidência real do executor; D3 hash de diff vazio para arquivo não rastreado (procedimento corrigido; **ferramenta ainda aceita o caso** — P-03). Mais: gate `full_suite` incompatível com o executor; 5 diagnósticos estáticos novos; fixture com literal de segredo.
**Preexistentes não corrigidos (por mandato):** falhas funcionais da suíte integral da Fase 1 (2 + 1), 3 erros de coleta (`paramiko`/`pyte` ausentes), 4.166 diagnósticos estáticos, testes antigos que violam o isolamento (rede/DNS e escrita dentro do repositório).
**Pendência minha da Fase 1:** `RECOVERY_CHANGELOG.md` tinha 2 marcadores "(a preencher)" deixados pelo coordenador; preenchidos agora.

## 27. Desvios de autorização
- **Rede:** nenhum acesso externo, nem leitura, nesta fase. `git fetch`/`ls-remote` apareceram **somente** contra remotos bare em pasta local descartável (testes H01/H12). Ferramentas estáticas rodaram com proxy-armadilha `127.0.0.1:9` sem registrar tentativa. Não repeti os desvios da Fase 1.
- **Leitura de dados sensíveis do operador, em memória, sem gravar nem imprimir:** o subagente 1 leu `config.json`, `servers.json` e `.env` (presente/vazio/comprimento) e comparou o valor da WebApiKey; **eu** li o valor da WebApiKey em memória para provar que **não** aparece nos documentos novos. Também passou valores por argumento a `git log -S` (somente local). Nenhum valor foi escrito em arquivo, log, commit ou prompt.
- **Escritas fora do repositório:** ACL do B5 (autorizado, item 2) e do `private\` novo; backup novo `BK-20261221-0840-P11`; ref de âncora `refs/trust/validators/phase01-1` (somente adição) e arquivo de âncora externo.
- **Escrita no meu `%TEMP%`:** restos descartáveis (`h11_env`, clone restaurado de ~1,6 GB, repositórios de teste). Não apagados ainda: removo ao final, **só o que eu criei**.
- Interrupção da API (não é desvio de autorização) descrita em §22.

## 28. Limitações técnicas
- Proteção do executor: acidente e configuração inadequada; **não** manipulação deliberada; **não** sandbox do SO (handle herdado, DLL/código nativo, `conftest` malicioso).
- Raiz de confiança 100 % local: quem controla árvore + `.git` + âncora + arquivo externo forja tudo; revisão independente **autodeclarada**.
- Análise estática de testes não prova equivalência semântica.
- Cobertura ≥ 80 %: **BLOQUEADO** (sem `coverage` offline). Nenhum percentual inventado.
- Hooks homologados só em repositórios descartáveis; `--no-verify` contorna; `core.hooksPath` vale para todas as worktrees.
- Gate `full_suite` ainda aceita evidência no formato antigo (à mão).
- Suítes integrais (`tests/`, `plugin/arkshop_web/tests`) **não reexecutadas** nesta fase.
- O teste `test_end_to_end_with_real_mypy` fica `skipped` sem `STATICBL_TOOLS_DIR`.

## 29. Proteções efetivamente ativas
Efetivamente ativas **somente quando invocadas** (nada as dispara sozinho nos repositórios reais): executor isolado (se usado), gates e validadores (se executados), `refs/trust/validators/phase01-1`, ACL do B5, backups. **Nenhuma** é obrigatória por infraestrutura hoje.

## 30. Proteções ainda não ativadas
Hooks `pre-commit`/`pre-push` nos repositórios reais; verificação automática do manifesto em cada commit; ACL nos demais backups; remoção da chave do índice/histórico; trava obrigatória para usar o executor (em vez de `pytest` direto).

## 31. Proteções dependentes de autorização remota (GitHub) — todas **PENDENTES**
Bloqueio de force-push e exclusão de `main`, revisões obrigatórias, status checks, proteção de tags e de `refs/trust/**`, CODEOWNERS para validadores, controle de bypass, controle de workflows, rastreabilidade das publicações. Proposta completa em `GITHUB_MAIN_PROTECTION_PROPOSAL.md`. **Não declaro o processo integralmente protegido.**

## 32. Riscos remanescentes
1. **Chave real no histórico de `main`** (WebApiKey CustomShop) e nos bundles de backup B1. Rotação recomendada.
2. **Commit acidental da chave:** `plugin/CustomShop/bin/config.json` na pasta principal é rastreado + modificado + preenchido.
3. Revisão independente inexistente: toda a camada de proteção foi escrita e aprovada pelo mesmo agente.
4. Trabalho exclusivo em alterações não commitadas de 28 worktrees (várias em `%TEMP%`, sujeitas a limpeza por terceiros: 02 e 03).
5. Testes antigos violam o isolamento; suítes funcionais com falhas preexistentes.
6. Credenciais fracas locais (RCON/admin < 8 caracteres).
7. ItemManager (cooldown/remoção de regras) ainda **não** está na linha reconciliada nem em produção.
8. `pytest` direto sem executor ainda é possível.

## 33. Plano de rollback
Nada foi mesclado nem publicado: **descartar a Fase 1.1 = abandonar a branch** (`recovery/phase-01-1-protection-homologation`) e a worktree; a Fase 1, `main` e `reconcile` seguem intactas. Itens isolados: `git revert <commit>` (ver `RECOVERY_CHANGELOG.md`). Âncora: `git update-ref -d refs/trust/validators/phase01-1` e apagar o arquivo externo. ACL do B5: `icacls <B5> /reset /t /q`. Backups novos: apenas adicionados. **Nenhuma destas ações foi nem será executada sem autorização.**

## 34. Proposta atualizada para a Fase 2 (não executada)
Ordem recomendada e dependências:
- **2A — Segurança e ambiente de testes** *(primeiro)*: rotacionar a WebApiKey do CustomShop (operador); decidir como remover as chaves do índice/histórico; separar template × configuração operacional; corrigir os testes que violam o isolamento; instalar `paramiko`/`pyte`/`coverage` (offline ou autorizado); exigir `tool == run_tests_isolated` no gate `full_suite`; corrigir `register-add` para arquivo não rastreado (P-03).
- **2B — Recuperação e integração funcional:** avaliar trabalhos exclusivos das worktrees; **portar o ItemManager** (remoção de regras, cooldown em branco) e `moderation.js?v=8`; Lumo (captura de chat independente, regra de 6 h e atividade humana em canais compartilhados, `lumo_gateway`); bloquear a recarga a quente insegura do CustomShop; homologar a inicialização dos servidores (save-format, world-loaded, monitoramento); StructureLimits; ArkEventHunt; investigação do Ancient Essence (exige leitura da produção).
- **2C — Qualidade estrutural:** reduzir os 4.166 diagnósticos por componente (usando o `compare` individual), compilação, tipagem, lint, cobertura, regressões.
- **3 — Homologação integral:** linha única de desenvolvimento, builds reproduzíveis, suítes completas pelo executor, auditoria independente, proteções remotas.
- **4 — Release e deploy controlados:** próxima versão (≥ 1.12.59), manifesto, changelog, publicação, deploy autorizado, rollback.

## 35. Autorizações adicionais necessárias
Para a Fase 2A: rotação da chave (operador), remoção da chave do índice e eventual reescrita de histórico (decisão expressa), instalar dependências (rede) ou fornecer wheels, aplicar ACL aos backups B1–B4/B6, **designar revisor(a) independente**, instalar hooks nos repositórios reais (`core.hooksPath` absoluto), **recriar a âncora** sob seu controle. Para 2B: ordem de integração do ItemManager, acesso de leitura à produção (Ancient Essence), decisões Lumo. Para 3/4: proteção remota do GitHub, `--remote-proof network`, definição da versão, deploy.

## 36. Parecer técnico final
**Recomendado para aprovação com ressalvas.** Critérios do §23 do prompt: 1 ✔ (worktree 02 recuperada; ressalva: patch rastreado não restaurado) · 2 ✔ (B5; outros backups fora de escopo) · 3 ✔ (83 + 12 classificados) · 4 ✔ (15/15 reproduzidos) · 5 ✔ · 6 ✔ (limites documentados) · 7 ✔ · 8 ✔ (recusa com o executor; `pytest` direto segue possível) · 9 ✔ · 10 ✔ (0 novos) · 11 ✔ (9 conflitos remanescentes listados) · 12 ✔ · 13 ✔ · 14–16 ✔ (intactas) · 17 ✔ · 18 ✔ (1.12.58) · 19 ✔ (release continua fail-closed) · 20–22 ✔.
**Ressalvas:** (a) revisão independente real inexistente; (b) âncora autodeclarada; (c) nenhuma proteção é obrigatória por infraestrutura; (d) chave real versionada em `main`; (e) classificação de segredos e inventário de worktrees em boa parte RELATADOS. A aprovação definitiva é **sua**.

**Parada obrigatória:** não iniciei correções funcionais, merge, push, release ou deploy. Aguardo sua autorização expressa.
