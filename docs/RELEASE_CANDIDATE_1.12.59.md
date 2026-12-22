# Candidata 1.12.59 (NÃO publicada)

Estado: **candidata local, não publicada**. A versão oficial em produção continua **1.12.58**.
O identificador 1.12.59 estava livre (sem tag, sem ocorrência prévia). Neste ramo a candidata já está
carimbada: `APP_VERSION`/`BUILD_DATE` em `src/version.py`, `version.json`, `setup.iss` e a seção
`[1.12.59]` do `CHANGELOG.md`. O `download_url` do `version.json` aponta para um release que **ainda não existe**:
por isso o ramo NÃO deve ser mesclado em `main` nem enviado ao GitHub antes de o release ser publicado.
Não use `scripts/sync_changelog_md.py` nesta candidata: ele auto-incrementa a versão (1.12.60) e
regenera o CHANGELOG a partir de assuntos de commit, perdendo o texto curado.

Base: `1.12.58` (`28c0db95`) → ramo `recovery/phase-02-fixes` (commits locais, sem push).
O changelog consolidado está em `CHANGELOG.md`, seção `[Unreleased]`.

## 1. Correções funcionais
- Lumo: intervalo mínimo GLOBAL de 6 h entre anúncios automáticos (canais compartilhados ou separados), persistido no `settings.json`; sobrevive a reinício e a falha de gravação pós-envio; anúncios BetLand continuam desligados.
- ItemManager (Moderation web): remover regras por mapa/todos os mapas, campo vazio remove o valor, confirmação de reload confiável, JS v8. `/item` preservado, sem cooldown obrigatório.
- Servidores: guard de save-format (PLG-04..08) e status preso em INICIANDO.
- Plugins: ArkEventHunt 0.5.7, FazendaRecursos 0.1.36, Moderation 0.1.3, StructureLimits 0.9.21-dev (+ indexador).

## 2. Correções estruturais
- Hot reload bloqueado para CustomShop, ArkPlayer, CustomDinoDeliver (timers ArkApi sem cancelamento); teste cobre todo plugin que usa `API::Timer`.
- `settings.json` atômico (lock, `.bak`, transação); lock exclusivo de instância para o Gateway do Lumo.
- Remoção de 11 espelhos na raiz que sombreavam módulos de `plugin/arkshop_web`.
- Build C++ serial com lock global; artefatos intermediários (`obj/`, `.exp`) deixam de ser versionados (PLG-17).
- Migrações `down` do ChatArkland.
- Executor de testes isolado: evidência válida exigida pelo gate; guard de isolamento reforçado; testes corrigidos na origem (sem skip/xfail novos).
- Análise estática: `extraPaths` para `plugin/arkshop_web` (baseline v3, P2B-STATIC-001); baselines v1/v2 preservadas.
- Integridade de validadores: manifesto de 33 arquivos; entradas de registro com revisor PENDENTE.

## 3. Manifesto de artefatos (binários rastreados reconstruídos nesta fase)
Os binários não são reproduzíveis bit a bit (timestamp do PE). Hashes dos binários que estão na árvore:

| Componente | Versão | SHA-256 | Build |
|---|---|---|---|
| StructureLimits.dll | 0.9.21-dev | e4d3839a789993179b16c02b805454f4c6f5d1472bc2568eeb3515910f957eda | exit 0; testes C++ e 45 py |
| ARKLAND-OwnerIndexer.exe | (indexador) | e50e02aac98efec8253f1d74388157772d1a86c7ac49f1593d67227c4f9d29e4 | exit 0 (não rastreado; gerado por `build_cl.bat`) |
| Moderation.dll | 0.1.3 | a452fc09cf849e498a1af21e502be3f4e56fb9dae25785328ee39b715873ea84 | exit 0; `build_tests.bat` exit 0 |
| ArkEventHunt.dll | 0.5.7 | 4f1418df2c6c6fc26 (completo no log) → `4f1418df2c6c6fc2df186d7fe3379d4eff0a71e58de868f1ef74d22af4825c76` | exit 0 |
| FazendaRecursos.dll | 0.1.36 | e92d56665acc9c1c9e7b2986e6a8aa4b2584ec24ae3a71308ea510af2a5da5c1 | exit 0 |

Não reconstruídos (inalterados): CustomShop, ArkPlayer, CustomDinoDeliver, EngramLevel, ChatArkland.
Logs/resultados de build em `.local/build-logs/` (não versionado). O manifesto formal de release
(`scripts/release_manifest.py generate --out <Historico\Evidencias\...\release_manifest.json> --test-evidence <ev_all.json> --gates-state <gates.json>`)
é gerado no commit final, com árvore limpa, e gravado FORA do repositório (não suja a árvore).

## 4. Testes e análise estática
Ver o relatório consolidado da fase 2b. Resumo: suíte `--suite all` pelo executor oficial
com evidência válida; comparação estática contra baseline v3 sem diagnósticos novos.

## 5. Homologação em jogo pendente
- ArkEventHunt 0.5.7 e FazendaRecursos 0.1.36 (correção de crash por hipótese; sem dump).
- Moderation 0.1.3 (coleta de estrutura, `/item`).
- StructureLimits 0.9.21-dev (recertificação do mapa 05; fiscalização geral permanece desligada).
- Lumo em Discord real (limite de 6 h, canais separados/compartilhados, cooldown de 10 min de menções).
- ItemManager: remoção de regra e reload em servidor real.
- Hot reload: confirmar que o painel bloqueia CustomShop/ArkPlayer/CustomDinoDeliver.

## 6. Procedimento de atualização (só após autorização do operador)
1. Backup novo e com timestamp dos `config.json` e DLLs atuais de cada servidor (tamanho + SHA-256 por cópia).
2. Integrar o ramo (merge/PR) e rodar o gate de release; gerar manifesto com árvore limpa.
3. Versão já carimbada neste ramo (ver topo); resta a tag `v1.12.59` e o instalador, sob autorização. Antes de trocar o ramo no repositório principal, guarde fora do Git o `plugin/CustomShop/bin/config.json` local (ele tem a chave real e diverge do versionado, que agora é vazio); depois restaure-o. Inventário por mapa: `python scripts/inventariar_webapikey.py --root <pasta dos servidores>` (só estados, nunca valores).
4. WebStore/gerenciador: atualizar um servidor-piloto; plugins por servidor, com o servidor parado, um mapa por vez; preservar `config.json`.
5. Verificar log de carga do plugin e a versão exibida; só então o próximo mapa.
6. Rotação de WebApiKey (opcional, separada): `docs/CREDENTIAL_ROTATION_WEBAPIKEY.md`.

## 7. Procedimento de rollback
- Plugins: restaurar a DLL e o `config.json` do backup do passo 1 com o servidor parado; conferir o SHA-256.
- WebStore/gerenciador: reinstalar o instalador 1.12.58; `settings.json` tem `.bak` atômico.
- Migrações ChatArkland: scripts `*_down_*.sql` (002 é só comentário, de propósito).
- O ramo local pode ser descartado sem efeito: nada foi publicado.
