# ARKLAND — Regras de desenvolvimento

Fonte única das regras para humanos e agentes (Claude Code, Codex etc.). `CLAUDE.md` apenas importa este arquivo. Regras objetivas, proporcionais ao projeto; cada regra diz o que a faz valer. Prioridade: **corrigir problemas e recuperar funcionalidades sem provocar regressões**. Não crie mecanismos só para fiscalizar outros mecanismos.

## 1. Fluxo de trabalho (por problema)

1. Identifique a causa. 2. Escreva/ajuste o teste que a reproduz. 3. Corrija. 4. Rode os testes pertinentes e verifique regressões. 5. Registre no `CHANGELOG.md`. 6. Faça um commit local pequeno e identificável. 7. Siga para o próximo problema.

- Tarefa bloqueada: registre o motivo e avance nas demais. Não pare para pedir aprovações desnecessárias dentro de um escopo já autorizado.
- Trabalho de recuperação não publicado leva `(phase N, unpublished)` na mensagem do commit.
- Não crie novas fases investigativas sem necessidade comprovada; use os relatórios existentes (`docs/audits/`) como referência.

## 2. Qualidade

- Type hints em todas as funções (novas e alteradas); docstring em APIs públicas; sem `Any`/`type: ignore`/`noqa` sem justificativa real. Sem supressões artificiais.
- **Política de baseline:** a baseline (`docs/audits/static_baseline/baseline_v3.json`, 3.250 diagnósticos preexistentes (v1 e v2 preservadas)) não aprova erros existentes. Regras: não introduzir novos erros legítimos; corrigir os problemas dos componentes modificados; tratar erros críticos e de segurança primeiro; reduzir a dívida progressivamente; justificar diagnósticos preexistentes que permaneçam. Verificação: `python scripts/static_analysis_baseline.py compare` (use o mesmo Python/pacotes registrados na baseline).
- Meta definitiva: zero erros legítimos. Publicar com diagnósticos preexistentes remanescentes exige decisão expressa do operador; nunca altere critérios de release em silêncio.
- Testes: unitários para o código novo; regressão para cada bug corrigido; integração quando cruzar componentes; cobertura mínima de 80% do código novo (só reporte percentual vindo de medição reprodutível). Nunca altere resultados esperados só para passar, nem reduza o escopo das ferramentas de validação.
- Arquitetura: separar UI, regra de negócio e acesso a dados; injeção de dependência em vez de estado global; degradação graciosa. Observabilidade: logs estruturados, auditoria de operações destrutivas.

## 3. Testes oficiais e isolamento

- Execução oficial: `python scripts/run_tests_isolated.py [--suite tests|arkshop|all] [--evidence-out PATH] [-- <args pytest>]`. `python -m pytest` à mão serve ao desenvolvimento e **não conta como evidência**. Não remova o plugin `ark_test_isolation` (`--noconftest`, `-o addopts=`).
- Testes nunca tocam AppData, perfil, chaves SSH, credenciais, bancos, diretórios de servidor, Discord ou rede externa reais. Estado em `tmp_path`; use sentinelas (`FAKE-NOT-A-SECRET-0001`), nunca dados do operador. O guard previne acidentes; não é sandbox de SO. Falha causada pelo guard é defeito do teste, não motivo para desligá-lo.

## 4. Credenciais

- Nunca imprimir, logar, copiar para relatórios, commitar, enviar ou restaurar valores (API keys, tokens, RCON/MySQL, `WebApiKey`). Relate apenas: presente / ausente / vazio / estruturalmente inválido / não verificável.
- Configuração operacional ≠ template versionado: versione `*.example`/templates sem segredo; configs reais ficam fora do Git (`.gitignore`; `.gitignore` não protege arquivo já rastreado — ver `docs/audits/CREDENTIAL_PROTECTION.md`).
- `scripts/check_secrets.py` (hook de pré-commit e gate de release) bloqueia novos commits com credenciais. Rotação, reescrita de histórico e alteração de configuração operacional exigem autorização expressa; o procedimento da `WebApiKey` está em `docs/CREDENTIAL_ROTATION_WEBAPIKEY.md`.
- RCON nunca em log; tokens fora do código.

## 5. Git, versionamento e rastreabilidade

- Preserve antes de qualquer operação arriscada (`refs/preserve/**` + `git bundle` datado com SHA-256 e `git bundle verify`). Ref/stash sozinhos não são backup.
- Sem autorização expressa: `reset --hard`, `clean`, `gc`, `prune`, force-push, reescrita de histórico, apagar branches/stashes/worktrees, merge na `main`, push. Nunca descarte trabalho de outra sessão sem verificar sua finalidade.
- Nunca reutilize versão publicada nem recrie tags históricas. Toda mudança de usuário tem entrada no `CHANGELOG.md`; versão em `src/version.py`/`version.json` muda na integração, não por correção isolada. Lançamento só a partir de ancestralidade provada (`scripts/check_release_continuity.py`).
- Rastreabilidade do release: `scripts/release_manifest.py` (versão, commit/árvore, hashes dos artefatos). Gates: `scripts/check_release_gates.py` (bloqueiam; nunca publicam; falta de evidência = FAIL). Detalhes: `docs/audits/RELEASE_GATES.md`.
- Mudanças que enfraquecem testes exigem justificativa registrada (`docs/audits/test_change_justifications.json`, trailer `Test-Change:`); alterações nos validadores críticos (lista em `docs/audits/validator_integrity_manifest.json`) passam por `scripts/validator_integrity.py` e **não são autoaprovadas**: âncora de confiança e revisão independente pertencem ao operador. Revisão independente e proteção remota do GitHub seguem como pendências registradas e **não bloqueiam correções locais**.

## 6. Plugins C++

- Builds **seriais**, somente por `scripts/run_plugin_build.ps1` (lock exclusivo, log, JSON com exit code). DLL pré-existente nunca é evidência; falha de build bloqueia o empacotamento.
- Relatório de build: plugin/versão, comando, exit code, logs, tamanho/SHA-256 da DLL, estado de config/manifest e o que só se prova em runtime. Uma versão por binário.
- Hot reload ("Sem reiniciar"): o CustomShop permanece bloqueado até a segurança ser demonstrada em servidor de teste (nunca o mapa 05).

## 7. Subagentes

- No máximo **3 simultâneos**, com responsabilidades e arquivos disjuntos, cada um em worktree/branch próprios; commits pequenos e temáticos. Não use subagentes para duplicar tarefas nem produzir relatórios redundantes.
- O coordenador integra, resolve conflitos, revisa e reproduz as validações finais; é o dono da entrega. Trabalho interrompido é preservado, nunca descartado.
- Não aprovar o próprio trabalho como revisão independente.

## 8. Operações críticas (exigem autorização expressa, uma a uma)

Merge na `main`, push, release, deploy, instalação/atualização de plugins em produção, reinício de serviços/servidores, escrita em banco real, alteração de configuração operacional, rotação de credenciais, reescrita de histórico, proteção remota do GitHub, instalação de dependências pela internet, SSH/acesso remoto. Auditorias remotas são somente leitura. Backups autorizados: destino novo, datado, independente da origem, com tamanho e SHA-256 de cada cópia. Uma autorização não se estende ao passo seguinte; autorização de release não é autorização de instalar em servidores ativos.

## 9. Documentação e continuidade

- Atualize este arquivo quando um padrão novo for estabelecido; `CLAUDE.md` só importa este (sem duplicar regras).
- Relatório de continuidade datado para trabalho longo (feito, em andamento, falhas, bloqueios, ações proibidas); saída parcial nunca é rotulada como suíte completa ou publicação.
- Não publique detalhes de host, locais de backup ou impressões digitais de infraestrutura. Papéis e salvaguardas: `docs/ARKLAND_MULTI_AGENT_WORKFLOW.md`, `docs/AGENT_COORDINATION.md`. Regras 3/5/7 antigas (arquitetura, observabilidade, rollback com feature flags) permanecem como revisão humana, não automatizáveis.
- Linguagem: respostas e relatórios ao operador em português; sem nome/e-mail do operador em serviços externos.

## 10. Organização do disco (pasta única `D:\DOC\ARKLAND`)

- **Estrutura:** `Projeto\arkland-multi` (repositório principal e referência oficial de desenvolvimento; abra esta pasta no VS Code), `Worktrees\{recuperacao,releases,features,agentes}`, `Builds`, `Documentacao`, `Historico\{Evidencias,Scripts-e-logs,Releases-antigos}`, `Ferramentas` (ex.: `venv-tests`).
- **Tudo do ARKLAND fica dentro dela.** Nada de pastas, arquivos, logs, evidências ou worktrees do ARKLAND soltos em `D:\DOC`. Builds → `Builds`; documentos → `Documentacao` ou `docs/` versionado (o que for do produto); evidências e arquivos históricos → `Historico`; utilitários → `Ferramentas`.
- **Worktrees são temporárias:** criar só quando necessário (`git worktree add` em `Worktrees\<categoria>`), mover só com `git worktree move`/`repair`. Antes de remover uma, o conteúdo exclusivo (commits, alterações, não rastreados relevantes) precisa estar preservado; a remoção depende de autorização. Subagentes recebem worktree e pasta de evidência dentro da estrutura e não escrevem em `D:\DOC`.
- **Versões antigas** são preservadas pelo Git (branches/tags), não por cópias físicas do projeto.
- **Documentação enxuta:** um único relatório consolidado por tarefa (não um por etapa); validação direcionada em vez de repetir auditoria completa; suíte integral só quando o código da candidata mudar.
- **Publicação:** changelog e versão continuam obrigatórios; nenhuma publicação com regressão conhecida introduzida pela própria alteração. Problemas históricos preexistentes são tratados por prioridade (regressão > vulnerabilidade relevante > dívida histórica > melhoria), sem bloquear a publicação por si sós.
- **Fora da pasta:** backups independentes (`C:\Users\<usuario>\ARKLAND-recovery-backups`), arquivos sensíveis do operador e projetos independentes (MultScala, CyanCode, extensão Lumo, MultiMax etc.). Configurações reais nunca são versionadas.
