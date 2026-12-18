# ARKLAND — Relatório de continuidade 2026-12-17

## Contexto
- `main` (28c0db95, v1.12.58) e `release/v1.12.52-urgent` (c00e1092, tag v1.12.52) divergiram desde 7f2ab271 (v1.12.25).
  - A linha v1.12.52 tem 60 commits que nunca entraram no `main`.
  - O `main` tem 9 commits próprios.
- Releases v1.12.53–v1.12.58 saíram do `main`, então correções da linha v1.12.52 regrediram em produção.
  - Exemplo confirmado: Lumo publicando o anúncio da BetLand a cada 3–4h no canal principal. A regra de 6h + "esperar conversa humana" (74a27a31) estava ausente.
- Nenhum outro branch local tem commits fora dessas duas linhas.

## Concluído
- Trabalho não commitado preservado em `wip/2026-12-17` (06110082).
  - Ficaram fora: artefatos de build, o worktree aninhado `.local/` e os arquivos `bin/config.json` com credenciais reais.
  - A pasta principal continua em `main` com as mesmas alterações locais.
- Worktree `reconcile/v1.12.52-into-main` criado a partir de `main`.
  - Merge `--no-commit` de `release/v1.12.52-urgent`: 66 arquivos em conflito e cerca de 180 automesclados.

## Concluído (atualização 2026-12-18)
- Merge `131f1018` registrado no branch `reconcile/v1.12.52-into-main`: 66 conflitos resolvidos em 5 áreas disjuntas; histórico de versões consolidado (619 entradas, versão atual 1.12.58).
- Trabalho de `wip/2026-12-17` reaplicado por cima em commit separado, para poder ser revertido em parte. Só 6 arquivos entraram em conflito (Lumo e gerenciadores de servidor).
- Agendador do Lumo: regra de 6 h entre anúncios automáticos e espera de conversa humana confirmadas no código mesclado e cobertas por testes.
- Testes Python: `tests/` com 1010 passando, 1 pulado e 1 falha preexistente de ambiente (`test_ssh_access`, alias OpenSSH). Suíte da loja: ver abaixo.
- Builds C++ seriais via `scripts/run_plugin_build.ps1`, todos com exit_code 0 e logs em `.local/build-logs`:
  - StructureLimits 0.9.20-dev: DLL de 1.311.744 bytes, SHA-256 `a9cf897e…7cc0`.
  - Moderation 0.1.2: DLL de 701.952 bytes, SHA-256 `f18662a6…4210`.
  - ChatArkland 0.1.4: DLL de 855.552 bytes, SHA-256 `611ab8dc…beac9db`.
  - Testes C++ nativos de StructureLimits (core) e Moderation (transformação de mundo) passaram. O `.bat` chama o executável sem caminho e o cmd não o resolve neste ambiente; os executáveis foram rodados diretamente.
  - `StructureLimits` e `ChatArkland` exigem `OWNER_INDEXER_PYTHON` e `CHAT_PYTHON` apontando para o Python do projeto.
- Versões: sem alteração para StructureLimits e ChatArkland, pois o C++ mesclado é idêntico ao do `main`. Moderation vai a 0.1.2 com o trabalho reaplicado.

## Pendências (gates)
1. Suíte completa da loja e conferência do resultado.
2. Decidir se as mudanças não commitadas de outra sessão (proteção do save do mundo, monitor unificado de saúde, Chat do Jogo no Lumo) entram neste release.
3. Decidir a regra do teste de captura do Chat do Jogo, hoje marcado como falha esperada: a captura deve parar com o chat do jogo do Lumo desligado?
4. Verificar, só leitura, que a loja em produção não depende da variável de ambiente do mapa piloto, removida do Moderation.
5. Aprovação do operador para levar o branch ao `main`, gerar o release e instalar. Nada disso foi feito.

## Ações proibidas sem autorização explícita
Instalar em servidores, reiniciar serviços/WebStore, migrar o banco, alterar config ao vivo e fazer push.
