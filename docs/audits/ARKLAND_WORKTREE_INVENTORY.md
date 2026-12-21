# ARKLAND — Inventário e classificação das worktrees (Fase 1.1)

- Data: 21/12/2026 (observado entre 08:40 e ~11:30). Executor: Subagente 1. Fonte: `git worktree list --porcelain` + `git status` somente leitura (`--no-optional-locks`), sistema de arquivos, processos.
- Convenção: **COMPROVADO** = observado por este agente; **RELATADO** = vindo de documento anterior (relatório da Fase 1) sem reprodução; **NÃO VERIFICADO**; **BLOQUEADO**; **PENDENTE**. Nada foi integrado, removido ou alterado.
- Caminhos sob `%TEMP%` abreviados. IDs deste documento seguem a ordem atual de `git worktree list`; a coluna "Fase1" dá o número do inventário da Fase 1 (a ordem mudou).

## 1. Totais (COMPROVADO)
| Medida | Valor |
|---|---|
| Worktrees atuais | **39** (38 da Fase 1 + `arkland-recovery-phase01-1`, criada na Fase 1.1). Nenhuma removida; nenhuma ausente no disco. |
| Com alterações pendentes (rastreadas ou não) | **28** (inclui a 02, não consultada por `git status`; inclui 36 e 37 da recuperação) |
| Limpas | 11 |
| `git status` com timeout | 0 |
| Worktrees cujo estado diferiu da Fase 1 | 36 (commits da Fase 1 feitos depois do snapshot) e 37 (nova); as demais 36 (exceto a 02, não consultada) com contagens idênticas às da Fase 1 (COMPROVADO por comparação) |
| Worktrees com escrita nas últimas 2 h | 36 e 37 (coordenação e subagentes da Fase 1.1). Nenhuma outra. |
| Sessão ativa | Pasta principal (01): processos `ruff`, `mypy`, `flake8` do VS Code e a sessão Claude Code apontam para ela (COMPROVADO). Nenhum servidor ARK, `mysqld`/`mariadbd` local ou build em andamento observado. |
| Commits exclusivos vs `reconcile/v1.12.52-into-main` | **0 em todas as worktrees da linha de produto**: todo HEAD de worktree/branch é ancestral de `reconcile` (COMPROVADO). Exclusivos: 36 (10 commits da Fase 1) e 37 (11). |
| Commits exclusivos vs `recovery/phase-01-development-integrity` | 0, exceto 37 (1 commit: registro do prompt) |
| Refs de preservação | 26 refs `refs/preserve/phase01/dirty/*` existem (COMPROVADO); 02 não tem ref (patch+lista B3 + cópia verificada BK-P11) |

**Consequência:** o único trabalho potencialmente exclusivo está nas **alterações não commitadas**, não em commits.

## 2. Tabela A — identificação e estado
| ID | Fase1 | Caminho | Branch | HEAD | Data HEAD | Estado | Alt. | N/rastr. | Excl. vs reconcile / vs fase1 | Atividade (mtime) | Sessao ativa / <2h |
|--|--|--|--|--|--|--|--|--|--|--|--|
| 01 | 01 | `D:/DOC/arkland-multi` | `main` | `28c0db95` | 2026-12-15 | suja | 317 | 50 | 0 / 0 | 2026-12-21 01:10 | SIM (COMPROVADO: ruff/mypy/flake8 do VS Code e sessao Claude Code com este diretorio) |
| 02 | 02 | `%TEMP%/vscode-agent-codex-sandbox-LosFVB/arkland-release-1.12.7` | `release/1.12.7` | `8933716c` | 2026-11-13 | NAO EXECUTADO | n/d | n/d | 0 / 0 | 2026-11-13 00:08 | NAO observada |
| 03 | 03 | `%TEMP%/vscode-agent-codex-sandbox-tskMDT/arkland-ascension-feature` | `feature/ascension-alpha-catalog` | `16f6a55e` | 2026-10-30 | suja | 2803 | 0 | 0 / 0 | 2026-10-30 14:20 | NAO observada |
| 04 | 04 | `D:/DOC/arkland-multi/.local/chat-bridge-v1.12.55` | `(detached)` | `75036a28` | 2026-12-13 | suja | 11 | 3 | 0 / 0 | 2026-12-13 12:54 | NAO observada |
| 05 | 05 | `D:/DOC/arkland-multi/build/moderation-prod-src` | `(detached)` | `748909ed` | 2026-12-04 | suja | 3 | 5 | 0 / 0 | 2026-12-06 20:33 | NAO observada |
| 06 | (nova) | `D:/DOC/arkland-multi/dist/release-worktree-v1.11.12` | `release/v1.11.12` | `f6e14854` | 2026-11-01 | limpa | 0 | 0 | 0 / 0 | 2026-11-01 03:22 | NAO observada |
| 07 | (nova) | `D:/DOC/arkland-multi/dist/release-worktree-v1.11.13` | `release/v1.11.13` | `3c5fa52d` | 2026-11-01 | limpa | 0 | 0 | 0 / 0 | 2026-11-01 04:08 | NAO observada |
| 08 | (nova) | `D:/DOC/arkland-multi/dist/release-worktree-v1.11.14` | `release/v1.11.14` | `7b47ac18` | 2026-11-01 | limpa | 0 | 0 | 0 / 0 | 2026-11-01 04:38 | NAO observada |
| 09 | 06 | `D:/DOC/arkland-multi/dist/release-worktree-v1.11.15` | `release/v1.11.15` | `7b47ac18` | 2026-11-01 | suja | 7 | 0 | 0 / 0 | 2026-11-01 05:15 | NAO observada |
| 10 | (nova) | `D:/DOC/arkland-multi-chat-arkland` | `feature/chat-arkland` | `377376f0` | 2026-11-27 | limpa | 0 | 0 | 0 / 0 | 2026-11-27 16:15 | NAO observada |
| 11 | 07 | `D:/DOC/arkland-multi-rc` | `release/1.12.4` | `17cb4934` | 2026-11-11 | suja | 59 | 2 | 0 / 0 | 2026-11-12 10:41 | NAO observada |
| 12 | 08 | `D:/DOC/arkland-multi-rc-v1.12.5` | `release/1.12.5` | `2dc1ae6c` | 2026-11-12 | suja | 41 | 4 | 0 / 0 | 2026-11-12 14:28 | NAO observada |
| 13 | 09 | `D:/DOC/arkland-multi-reconcile` | `reconcile/v1.12.52-into-main` | `c084be42` | 2026-12-18 | suja | 0 | 6 | 0 / 0 | 2026-12-18 20:46 | NAO observada |
| 14 | 10 | `D:/DOC/arkland-multi-release-1.11.1` | `release/1.11.1` | `3e013fa0` | 2026-10-29 | suja | 0 | 4 | 0 / 0 | 2026-10-29 23:34 | NAO observada |
| 15 | (nova) | `D:/DOC/arkland-multi-release-1.11.25` | `release/webstore-farm-1.11.25` | `b49f4f2d` | 2026-11-02 | limpa | 0 | 0 | 0 / 0 | 2026-11-02 18:18 | NAO observada |
| 16 | 11 | `D:/DOC/arkland-multi-release-1.11.26` | `release/farm-sync-1.11.26` | `2d9ef838` | 2026-11-02 | suja | 15 | 9 | 0 / 0 | 2026-11-02 22:28 | NAO observada |
| 17 | 12 | `D:/DOC/arkland-multi-release-1.11.53` | `release/1.11.53` | `feffb0dd` | 2026-11-07 | suja | 42 | 3 | 0 / 0 | 2026-11-07 22:54 | NAO observada |
| 18 | 13 | `D:/DOC/arkland-multi-release-1.11.54` | `release/1.11.54-catalog-player-names` | `1fdb4665` | 2026-11-08 | suja | 38 | 3 | 0 / 0 | 2026-11-08 15:34 | NAO observada |
| 19 | 14 | `D:/DOC/arkland-multi-release-1.11.55` | `release/1.11.55-fazenda-omega` | `f8b5bc16` | 2026-11-08 | suja | 38 | 3 | 0 / 0 | 2026-11-08 22:50 | NAO observada |
| 20 | 15 | `D:/DOC/arkland-multi-release-1.11.56` | `release/1.11.56-auto-plugin-updates` | `8f6acce5` | 2026-11-09 | suja | 38 | 3 | 0 / 0 | 2026-11-09 01:47 | NAO observada |
| 21 | (nova) | `D:/DOC/arkland-multi-release-1.11.66` | `release/1.11.66` | `a1447dc3` | 2026-11-11 | limpa | 0 | 0 | 0 / 0 | 2026-11-11 00:19 | NAO observada |
| 22 | 16 | `D:/DOC/arkland-multi-release-1.12.13` | `release/1.12.13` | `a68022b0` | 2026-11-19 | suja | 7 | 0 | 0 / 0 | 2026-11-19 21:50 | NAO observada |
| 23 | 17 | `D:/DOC/arkland-multi-release-1.12.17` | `release/status-fix-1.12.17` | `1ab4a235` | 2026-11-23 | suja | 41 | 4 | 0 / 0 | 2026-11-23 01:16 | NAO observada |
| 24 | 18 | `D:/DOC/arkland-multi-release-1.12.24` | `release/v1.12.24-server-labels` | `45847f16` | 2026-11-25 | suja | 41 | 5 | 0 / 0 | 2026-11-25 00:25 | NAO observada |
| 25 | (nova) | `D:/DOC/arkland-multi-release-1.12.26` | `release/v1.12.27` | `62261435` | 2026-11-25 | limpa | 0 | 0 | 0 / 0 | 2026-11-25 11:00 | NAO observada |
| 26 | (nova) | `D:/DOC/arkland-multi-release-1.12.28` | `release/1.12.28` | `085ef6ca` | 2026-11-25 | limpa | 0 | 0 | 0 / 0 | 2026-11-25 18:44 | NAO observada |
| 27 | (nova) | `D:/DOC/arkland-multi-release-1.12.29` | `release/1.12.29` | `4a2e0459` | 2026-11-25 | limpa | 0 | 0 | 0 / 0 | 2026-11-25 20:40 | NAO observada |
| 28 | (nova) | `D:/DOC/arkland-multi-release-1.12.30` | `release/1.12.32` | `ac816875` | 2026-11-25 | limpa | 0 | 0 | 0 / 0 | 2026-11-25 22:53 | NAO observada |
| 29 | (nova) | `D:/DOC/arkland-multi-release-1.12.51` | `release/v1.12.51` | `88598b62` | 2026-12-08 | limpa | 0 | 0 | 0 / 0 | 2026-12-08 14:18 | NAO observada |
| 30 | 19 | `D:/DOC/arkland-multi-release-1.12.52` | `release/v1.12.52-urgent` | `c00e1092` | 2026-12-09 | suja | 3 | 1 | 0 / 0 | 2026-12-09 21:27 | NAO observada |
| 31 | 20 | `D:/DOC/arkland-multi-ssh` | `feature/ssh-codex-access` | `3fb9605f` | 2026-11-11 | suja | 0 | 1 | 0 / 0 | 2026-11-11 12:40 | NAO observada |
| 32 | 21 | `D:/DOC/arkland-multi-structure-limits` | `feature/structure-limits-progress` | `748909ed` | 2026-12-04 | suja | 6 | 43 | 0 / 0 | 2026-12-08 01:30 | NAO observada |
| 33 | 22 | `D:/DOC/arkland-multi.worktrees/pode-desligar-e-iniciar-os-servidores-caso-neces` | `agents/pode-desligar-e-iniciar-os-servidores-caso-neces` | `75036a28` | 2026-12-13 | suja | 25 | 7 | 0 / 0 | 2026-12-13 13:15 | NAO observada |
| 34 | 23 | `D:/DOC/arkland-multi.worktrees/porque-o-item-nao-esta-funcionando-isso-que` | `agents/porque-o-item-nao-esta-funcionando-isso-que` | `75036a28` | 2026-12-13 | suja | 13 | 6 | 0 / 0 | 2026-12-13 22:27 | NAO observada |
| 35 | 24 | `D:/DOC/arkland-multi.worktrees/release-v1.12.56-20261214` | `release/v1.12.56` | `75036a28` | 2026-12-13 | suja | 363 | 6 | 0 / 0 | 2026-12-14 13:52 | NAO observada |
| 36 | 25 | `D:/DOC/arkland-recovery-phase01` | `recovery/phase-01-development-integrity` | `1ec31275` | 2026-12-21 | suja | 0 | 1 | 10 / 0 | 2026-12-21 08:23 | NAO observada; escritas recentes (<2h) pelo coordenador |
| 37 | (nova) | `D:/DOC/arkland-recovery-phase01-1` | `recovery/phase-01-1-protection-homologation` | `c2c66674` | 2026-12-21 | suja | 5 | 4 | 11 / 1 | 2026-12-21 08:45 | SIM (subagentes/coordenador da Fase 1.1; escritas <2h) |
| 38 | 26 | `D:/DOC/arkland-release-1.12.54-20261213` | `(detached)` | `d58397e6` | 2026-12-13 | suja | 3 | 5 | 0 / 0 | 2026-12-13 09:24 | NAO observada |
| 39 | 27 | `D:/DOC/arkland-release-1.12.55-20261213` | `(detached)` | `75036a28` | 2026-12-13 | suja | 0 | 1 | 0 / 0 | 2026-12-13 10:03 | NAO observada |

## 3. Tabela B — preservação e trabalho exclusivo
Stash relacionado = stashes cujo rótulo cita o mesmo branch (os 10 stashes continuam em `refs/preserve/phase01/stash/*`; relação por rótulo, NÃO por conteúdo).

| ID | Stash relacionado | Ref de preservacao | Backup | Situacao da recuperacao | Trabalho exclusivo (fontes vs reconcile) |
|--|--|--|--|--|--|
| 01 | stash@{0}, stash@{1}, stash@{2}, stash@{3}, stash@{4}, stash@{5}, stash@{6}, stash@{8} | `preserve/phase01/dirty/01-arkland-multi` | B2 + copia verificada BK-P11\itemmanager_20261221 (7 arquivos) | Ref existe e CONFERIDA: os 7 arquivos do ItemManager == blobs da ref (apos normalizar CRLF/LF); sem alteracao posterior (mtime <= 01:10) | fontes=329: ja no reconcile 298; exclusivo provavel 1; divergente dos dois 30; build/artefatos 89 |
| 02 | nenhum identificado | `(nenhuma ref; sem snapshot — patch + lista em B3; nao rastreados copiados em BK-20261221-0840-P11\worktree02)` | B3 + BK-P11 | PRESERVADO nesta fase (zip verificado, 38.390/38.390 hashes); rastreados so por patch (B3), NAO restaurado por git apply | — |
| 03 | nenhum identificado | `preserve/phase01/dirty/03-arkland-ascension-feature` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=1704: ja no reconcile 0; exclusivo provavel 1314; divergente dos dois 390; build/artefatos 917 |
| 04 | nenhum identificado | `preserve/phase01/dirty/04-chat-bridge-v1.12.55` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=13: ja no reconcile 0; exclusivo provavel 3; divergente dos dois 10; build/artefatos 0 |
| 05 | nenhum identificado | `preserve/phase01/dirty/05-moderation-prod-src` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=8: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 8; build/artefatos 0 |
| 06 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 07 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 08 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 09 | nenhum identificado | `preserve/phase01/dirty/06-release-worktree-v1.11.15` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=7: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 7; build/artefatos 0 |
| 10 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 11 | nenhum identificado | `preserve/phase01/dirty/07-arkland-multi-rc` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=4: ja no reconcile 0; exclusivo provavel 2; divergente dos dois 2; build/artefatos 64 |
| 12 | nenhum identificado | `preserve/phase01/dirty/08-arkland-multi-rc-v1.12.5` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 50 |
| 13 | nenhum identificado | `preserve/phase01/dirty/09-arkland-multi-reconcile` | B3 (patch+lista) + ref dirty criada depois no B2 | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=2: ja no reconcile 0; exclusivo provavel 2; divergente dos dois 0; build/artefatos 7 |
| 14 | stash@{9} | `preserve/phase01/dirty/10-arkland-multi-release-1.11.1` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 4 |
| 15 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 16 | nenhum identificado | `preserve/phase01/dirty/11-arkland-multi-release-1.11.26` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=13: ja no reconcile 0; exclusivo provavel 2; divergente dos dois 11; build/artefatos 17 |
| 17 | nenhum identificado | `preserve/phase01/dirty/12-arkland-multi-release-1.11.53` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 49 |
| 18 | nenhum identificado | `preserve/phase01/dirty/13-arkland-multi-release-1.11.54` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 46 |
| 19 | nenhum identificado | `preserve/phase01/dirty/14-arkland-multi-release-1.11.55` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 46 |
| 20 | nenhum identificado | `preserve/phase01/dirty/15-arkland-multi-release-1.11.56` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 46 |
| 21 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 22 | nenhum identificado | `preserve/phase01/dirty/16-arkland-multi-release-1.12.13` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=5: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 5; build/artefatos 2 |
| 23 | nenhum identificado | `preserve/phase01/dirty/17-arkland-multi-release-1.12.17` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 50 |
| 24 | nenhum identificado | `preserve/phase01/dirty/18-arkland-multi-release-1.12.24` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 51 |
| 25 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 26 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 27 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 28 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 29 | nenhum identificado | `(nada a preservar)` | B1 (historico) | ver ref | — |
| 30 | nenhum identificado | `preserve/phase01/dirty/19-arkland-multi-release-1.12.52` | B3 (patch+lista) + ref dirty criada depois no B2 | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=1: ja no reconcile 0; exclusivo provavel 1; divergente dos dois 0; build/artefatos 0 |
| 31 | nenhum identificado | `preserve/phase01/dirty/20-arkland-multi-ssh` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 3 |
| 32 | nenhum identificado | `preserve/phase01/dirty/21-arkland-multi-structure-limits` | B3 (patch+lista) + ref dirty criada depois no B2 | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=6: ja no reconcile 0; exclusivo provavel 4; divergente dos dois 2; build/artefatos 45 |
| 33 | nenhum identificado | `preserve/phase01/dirty/22-pode-desligar-e-iniciar-os-servidores-caso-neces` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=21: ja no reconcile 0; exclusivo provavel 13; divergente dos dois 8; build/artefatos 9 |
| 34 | nenhum identificado | `preserve/phase01/dirty/23-porque-o-item-nao-esta-funcionando-isso-que` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=11: ja no reconcile 0; exclusivo provavel 2; divergente dos dois 9; build/artefatos 9 |
| 35 | nenhum identificado | `preserve/phase01/dirty/24-release-v1.12.56-20261214` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=367: ja no reconcile 329; exclusivo provavel 2; divergente dos dois 36; build/artefatos 1 |
| 36 | nenhum identificado | `preserve/phase01/dirty/25-arkland-recovery-phase01` | B3 (patch+lista) + ref dirty criada depois no B2 | Ref existe (COMPROVADO). Contagens MUDARAM (fase1: 1 rastreado/14 nao rastreados; agora 0/1) porque a Fase 1 commitou depois; ref dirty/25 guarda o estado do snapshot | fontes=26: ja no reconcile 0; exclusivo provavel 26; divergente dos dois 0; build/artefatos 0 |
| 37 | nenhum identificado | n/d | B1 (historico) | n/d | — |
| 38 | nenhum identificado | `preserve/phase01/dirty/26-arkland-release-1.12.54-20261213` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=3: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 3; build/artefatos 7 |
| 39 | nenhum identificado | `preserve/phase01/dirty/27-arkland-release-1.12.55-20261213` | B2 (bundle dirty) | Ref existe (COMPROVADO). Contagens iguais as da Fase 1 e nenhum arquivo alterado apos o snapshot (mtime); conteudo da ref NAO comparado byte a byte, exceto 01 | fontes=0: ja no reconcile 0; exclusivo provavel 0; divergente dos dois 0; build/artefatos 3 |

## 4. Tabela C — classificação, risco e recomendação
"duplicada/abandonada/temporária" **não autoriza exclusão**.

| ID | Classificacao | Finalidade provavel | Componentes (alterados) | Dependencia | Risco de perda | Recomendacao futura |
|--|--|--|--|--|--|--|
| 01 | Desenvolvimento ativo (pasta principal) + Trabalho funcional pendente | Pasta principal em main; contem o trabalho ItemManager de 21/12 (nao commitado) e artefatos de build de plugins | src/pages(97), plugin/arkshop_web(59), plugin/CustomShop(28), tools(28) | main 28c0db95; ancestral de reconcile | ALTO sem backup / MEDIO com backup (nao commitado; ref dirty/01 + copia BK-P11) | Preservar; so integrar por decisao da Fase 2B (ItemManager); nao limpar |
| 02 | Sandbox temporario + Possivel abandono | Sandbox de agente (release/1.12.7) em %TEMP%; 38.390 nao rastreados = Python portatil (.python-full) e 2.899 arquivos rastreados alterados | — | nenhuma (HEAD ancestral de reconcile) | MEDIO (em %TEMP%; nao rastreados copiados em BK-P11; patch rastreado em B3) | Nao excluir; conteudo agora copiado (BK-P11); decidir descarte so com o operador |
| 03 | Sandbox temporario + Trabalho funcional pendente | Sandbox de agente (feature/ascension-alpha-catalog) em %TEMP%; 2.803 alteracoes rastreadas (catalogo Ascension?) NAO VERIFICADO | plugin/arkshop_web(1128), node_modules(265), src/pages(235), refs(187) | feature/ascension-alpha-catalog (ancestral de reconcile) | ALTO (em %TEMP%; limpeza do sandbox pode apagar; copia parcial) | Prioridade de avaliacao na Fase 2B; risco por estar em %TEMP% |
| 04 | Trabalho funcional pendente (ChatArkland bridge) | HEAD destacado v1.12.56-base; 13 alteracoes | plugin/arkshop_web(11), CHANGELOG.md(1), src(1), .local(1) | 75036a28 (ancestral de reconcile) | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Avaliar na Fase 2B (captura de chat) |
| 05 | Build (fonte de Moderation para producao) | HEAD destacado 748909ed; 8 alteracoes | plugin/arkshop_web(7), ARKLAND-WebStore.spec(1) | 748909ed | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar; confirmar uso antes de qualquer descarte |
| 06 | Release historico | Worktree de release antigo (v1.11.x) em dist/ | — | branch de release respectiva | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 07 | Release historico | Worktree de release antigo (v1.11.x) em dist/ | — | branch de release respectiva | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 08 | Release historico | Worktree de release antigo (v1.11.x) em dist/ | — | branch de release respectiva | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 09 | Release historico + Trabalho interrompido | Worktree de release antigo (v1.11.x) em dist/; 7 alteracoes pendentes | plugin/arkshop_web(3), CHANGELOG.md(1), setup.iss(1), src(1) | branch de release respectiva | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 10 | Release historico (feature mesclada) | feature/chat-arkland, limpa | — | — | BAIXO (sem alteracoes; historico em B1) | Candidata a descarte futuro SOMENTE com autorizacao |
| 11 | Homologacao (release candidate) + Trabalho interrompido | Pasta de RC; alteracoes pendentes sao principalmente binarios de build (obj/bin) | plugin/CustomShop(27), plugin/ArkEventHunt(9), plugin/CustomDinoDeliver(8), plugin/ArkPlayer(7) | release/1.12.x | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Preservar; avaliar fontes divergentes na Fase 2B |
| 12 | Homologacao (release candidate) + Trabalho interrompido | Pasta de RC; alteracoes pendentes sao principalmente binarios de build (obj/bin) | plugin/CustomShop(27), plugin/CustomDinoDeliver(8), plugin/ArkPlayer(7), plugin/FazendaRecursos(3) | release/1.12.x | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar; avaliar fontes divergentes na Fase 2B |
| 13 | Recuperacao (linha reconciliada) | Branch reconcile/v1.12.52-into-main; nao aprovada para release | plugin/Moderation(4), docs(1), docs/audits(1) | main + release/v1.12.52-urgent | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Nao alterar; 6 nao rastreados (relatorios/rascunhos) |
| 14 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | _release_1.11.1.log(1), _release_1.11.3.log(1), _release_1.11.4.log(1), _release_1.11.5.log(1) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 15 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 16 | Trabalho interrompido (FazendaRecursos) | release/farm-sync-1.11.26 com fontes de FazendaRecursos nao commitadas | plugin/FazendaRecursos(18), artifacts(6) | release/farm-sync-1.11.26 | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Avaliar na Fase 2B |
| 17 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(27), plugin/CustomDinoDeliver(8), plugin/ArkPlayer(7), plugin/FazendaRecursos(3) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 18 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(25), plugin/CustomDinoDeliver(7), plugin/ArkPlayer(6), plugin/FazendaRecursos(3) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 19 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(25), plugin/CustomDinoDeliver(7), plugin/ArkPlayer(6), plugin/FazendaRecursos(3) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 20 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(25), plugin/CustomDinoDeliver(7), plugin/ArkPlayer(6), plugin/FazendaRecursos(3) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 21 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 22 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(2), CHANGELOG.md(1), setup.iss(1), src/asm_ui(1) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 23 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(27), plugin/CustomDinoDeliver(8), plugin/ArkPlayer(7), plugin/FazendaRecursos(3) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 24 | Release historico + Trabalho interrompido | Worktree de release; alteracoes pendentes principalmente artefatos de build | plugin/CustomShop(27), plugin/CustomDinoDeliver(8), plugin/ArkPlayer(7), plugin/FazendaRecursos(3) | branch de release | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 25 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 26 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 27 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 28 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 29 | Release historico | Worktree de release; limpa | — | branch de release | BAIXO (sem alteracoes; historico em B1) | Preservar |
| 30 | Release historico (linha urgente com correcao do Lumo) | release/v1.12.52-urgent; 3 alteracoes | tests(2), src(1), src/asm_engine(1) | c00e1092 (ancestral de reconcile) | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Preservar; base da correcao do Lumo |
| 31 | Trabalho funcional pendente (SSH) | feature/ssh-codex-access, 1 nao rastreado | .tmp-tests(1) | feature/ssh-codex-access | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Avaliar; contem material sensivel potencial: .tmp-tests |
| 32 | Trabalho funcional pendente (StructureLimits) | feature/structure-limits-progress; 43 nao rastreados (artifacts de teste, etc.) | artifacts(7), plugin/StructureLimits(4), plugin/arkshop_web(2), .local-core-tests.log(1) | feature/structure-limits-progress | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Avaliar na Fase 2B (StructureLimits) |
| 33 | Trabalho interrompido (sessao de agente) | Worktree de agente em .worktrees; ChatArkland/Moderation | plugin/ChatArkland(19), plugin/arkshop_web(5), docs/CHAT_ARKLAND(2), ARKLAND-WebStore.spec(1) | 75036a28 | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Avaliar na Fase 2B |
| 34 | Trabalho interrompido (sessao de agente - Item/Moderation) | Worktree de agente sobre o problema do /item; Moderation fontes | plugin/Moderation(17), .local(1), docs(1) | 75036a28 | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Candidato a relacionar ao ItemManager; avaliar na Fase 2B |
| 35 | Release historico + Trabalho interrompido | release/v1.12.56; 363 alteracoes (329 ja presentes no reconcile) | src/pages(97), plugin/arkshop_web(92), plugin/StructureLimits(48), tools(28) | 75036a28 | MEDIO (alteracoes de fonte provavelmente exclusivas; ref dirty + B2) | Preservar |
| 36 | Recuperacao (Fase 1) | Worktree da Fase 1 (commits locais da Fase 1) | docs/PROMPTS(1) | reconcile/v1.12.52-into-main | MEDIO (commits locais nao publicados e posteriores ao bundle B1; sem copia externa) | Nao alterar; base da Fase 1.1 |
| 37 | Recuperacao (Fase 1.1) | Worktree exclusiva desta fase | ark_test_isolation(4), scripts(4), tests/integrity(1) | recovery/phase-01-development-integrity | MEDIO (commits locais nao publicados e posteriores ao bundle B1; sem copia externa) | Manter ate decisao do operador |
| 38 | Release historico | HEAD destacado v1.12.54; 3 alteracoes, 5 nao rastreados | plugin/ChatArkland(4), CHANGELOG.md(1), src(1), version.json(1) | d58397e6 | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |
| 39 | Release historico | HEAD destacado v1.12.55; 1 nao rastreado | _pytest_tmp_chatarkland_20261213(1) | 75036a28 | BAIXO-MEDIO (principalmente artefatos/ja presentes; ref dirty + B2) | Preservar |


## 5. Trabalhos exclusivos (candidatos; sem integração)
Método (COMPROVADO): para cada snapshot `dirty/*` calculou-se o delta (snapshot vs HEAD da worktree); para cada arquivo de **código-fonte** (excluídos obj/bin/dist/artifacts/zip/dll etc.) comparou-se o blob do snapshot com o de `reconcile` (`c084be42`) e com o do HEAD da worktree:
- **já presente**: blob idêntico ao de reconcile;
- **exclusivo provável**: reconcile não alterou o arquivo desde o HEAD da worktree, mas o snapshot o alterou;
- **divergente dos dois**: reconcile também alterou o arquivo (ou arquivo novo) — requer comparação humana; **nome semelhante não prova equivalência**.

| Fase1 | Worktree | Fontes | Já no reconcile | Exclusivo provável | Divergente dos dois | Artefatos build | Componentes |
|--|--|--:|--:|--:|--:|--:|--|
| 01 | `d:/doc/arkland-multi` | 329 | 298 | 1 | 30 | 89 | plugin/arkshop_web/tests(6), src/pages(4), plugin/arkshop_web/static(3) |
| 03 | `%TEMP%/vscode-agent-codex-sandbox-tskmdt/arkland-ascension-feature` | 1704 | 0 | 1314 | 390 | 917 | plugin/arkshop_web/static(520), src/pages(235), plugin/arkshop_web/tests(123) |
| 04 | `d:/doc/arkland-multi/.local/chat-bridge-v1.12.55` | 13 | 0 | 3 | 10 | 0 | plugin/arkshop_web/tests(4), plugin/arkshop_web/static(2), CHANGELOG.md(1) |
| 05 | `d:/doc/arkland-multi/build/moderation-prod-src` | 8 | 0 | 0 | 8 | 0 | plugin/arkshop_web/static(3), ARKLAND-WebStore.spec(1), plugin/arkshop_web/app.py(1) |
| 06 | `d:/doc/arkland-multi/dist/release-worktree-v1.11.15` | 7 | 0 | 0 | 7 | 0 | CHANGELOG.md(1), plugin/arkshop_web/static(1), plugin/arkshop_web/ticket_routes.py(1) |
| 07 | `d:/doc/arkland-multi-rc` | 4 | 0 | 2 | 2 | 64 | plugin/arkshop_web/static(1), plugin/arkshop_web/tests(1), scratch_tmp/fix_rc_changelog.py(1) |
| 09 | `d:/doc/arkland-multi-reconcile` | 2 | 0 | 2 | 0 | 7 | docs/RELATORIO_RECONCILIACAO_2026-12-18.md(1), docs/audits(1) |
| 11 | `d:/doc/arkland-multi-release-1.11.26` | 13 | 0 | 2 | 11 | 17 | plugin/FazendaRecursos/src(6), artifacts/FazendaRecursos-v0.1.9-test(4), artifacts/FazendaRecursos-v0.1.8-test(3) |
| 16 | `d:/doc/arkland-multi-release-1.12.13` | 5 | 0 | 0 | 5 | 2 | CHANGELOG.md(1), setup.iss(1), src/asm_ui(1) |
| 19 | `d:/doc/arkland-multi-release-1.12.52` | 1 | 0 | 1 | 0 | 0 | tests/test_asm_start_preparation.py(1) |
| 21 | `d:/doc/arkland-multi-structure-limits` | 6 | 0 | 4 | 2 | 45 | artifacts/StructureLimits-0.9.12-dev-test(6), artifacts/StructureLimits-0.9.13-dev-test(6), artifacts/StructureLimits-0.9.11-dev-test(3) |
| 22 | `d:/doc/arkland-multi.worktrees/pode-desligar-e-iniciar-os-servidores-caso-neces` | 21 | 0 | 13 | 8 | 9 | docs/CHAT_ARKLAND(2), plugin/ChatArkland/src(2), ARKLAND-WebStore.spec(1) |
| 23 | `d:/doc/arkland-multi.worktrees/porque-o-item-nao-esta-funcionando-isso-que` | 11 | 0 | 2 | 9 | 9 | plugin/Moderation/src(5), docs/ARKLAND_CONTINUITY_2026-12-13.md(1), plugin/Moderation/CHANGELOG.md(1) |
| 24 | `d:/doc/arkland-multi.worktrees/release-v1.12.56-20261214` | 367 | 329 | 2 | 36 | 1 | plugin/arkshop_web/tests(5), src/pages(4), plugin/Moderation/src(3) |
| 25 | `d:/doc/arkland-recovery-phase01` | 26 | 0 | 26 | 0 | 0 | tests/gates(8), docs/audits(7), _release.ps1(1) |
| 26 | `d:/doc/arkland-release-1.12.54-20261213` | 3 | 0 | 0 | 3 | 7 | CHANGELOG.md(1), src/version.py(1), version.json(1) |

Total "exclusivo provável": **1372** arquivos de fonte (a maior parte em 03 — 1.314, `feature/ascension-alpha-catalog`, sandbox em %TEMP% — cuja natureza NÃO foi verificada: pode incluir alteração em massa de fim de linha) e 25 (26, arquivos da própria Fase 1 ainda não commitados no momento do snapshot, hoje já commitados).

## 6. Trabalho do ItemManager de 21/12 (pasta principal, 01)
- 7 arquivos (COMPROVADO): `plugin/arkshop_web/moderation_cooldown.py`, `moderation_routes.py`, `static/index.html`, `static/moderation.js`, `tests/test_moderation.py`, `tests/test_support_mascot.py` e `tests/test_lumo_game_chat_gateway.py` (novo, não rastreado).
- Comparação por conteúdo: os 7 arquivos do disco **são idênticos aos blobs de `refs/preserve/phase01/dirty/01-arkland-multi`** após normalizar CRLF/LF (a diferença bruta é só `autocrlf`). Última modificação dos 7: 21/12 00:30–01:10, **anterior ao snapshot**; nenhum arquivo alterado depois. Logo não havia alteração posterior a preservar.
- Mesmo assim foi feita **cópia verificada adicional** (bytes originais) em `BK-20261221-0840-P11\itemmanager_20261221\` com SHA-256 (copia == origem para os 7) e manifesto `itemmanager_manifest.tsv`.
- Segue **não commitado e não portado**; nada foi implementado (portabilidade, `moderation.js`, cooldown e Ancient Essence reservados).

## 7. Limitações
- Worktree 02: `git status` **não executado** (travou `git add` por >13 min na Fase 1); contagens da Fase 1 (RELATADO) = 2.899 rastreados/1 diretório não rastreado. 
- "Atividade" = maior mtime entre os arquivos alterados (até 600 por worktree) e do índice; não é histórico de edição.
- Finalidade e dependências foram inferidas de caminho, branch, componentes alterados e relatório da Fase 1 — são hipóteses, não confirmação de intenção.
- Equivalência funcional entre alterações de worktrees diferentes NÃO foi avaliada.
- Os 10 stashes não foram abertos; a relação com worktrees é por rótulo.
