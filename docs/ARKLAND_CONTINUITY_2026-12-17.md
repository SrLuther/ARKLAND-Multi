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

## Em andamento
Resolução dividida em 5 áreas disjuntas, uma por agente, sem build C++ e sem escrita no git por parte deles:
- A: release/manager
- B: ChatArkland
- C: Lumo/WebStore core
- D: Moderation
- E: StructureLimits

## Pendências (gates)
1. Integrar os relatórios dos agentes, revisar decisões e conflitos remanescentes, e fazer o commit do merge.
2. Reaplicar `wip/2026-12-17` sobre o merge e resolver as colisões. Decidir as versões dos plugins.
3. Rodar a suíte completa de Python.
4. Builds C++ seriais via `scripts/run_plugin_build.ps1` de cada plugin com código alterado.
5. Fazer o relatório final, que precisa da aprovação do operador antes de ir para o `main` e virar release.

## Ações proibidas sem autorização explícita
Instalar em servidores, reiniciar serviços/WebStore, migrar o banco, alterar config ao vivo e fazer push.
