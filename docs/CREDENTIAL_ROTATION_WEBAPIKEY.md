# Rotação da WebApiKey do CustomShop (procedimento preparado, NÃO executado)

Documento operacional. **A rotação não foi executada**: a chave de produção não foi alterada e o histórico Git não foi reescrito
(proibido sem autorização separada). Valores de credencial nunca devem constar neste documento, em logs, tickets ou commits.
Contexto: `docs/audits/ARKLAND_SECRETS_AUDIT.md` (a chave esteve em arquivos rastreados e permanece no histórico local).

## 0. Estado da preparação (fase 2c)
- `docs/config.json` e `plugin/CustomShop/catalog.json` passaram a ter `Settings.WebApiKey` **vazio** (antes: a chave real). O runtime
  não depende desse valor: o Server Manager injeta a chave em cada mapa a partir da config local protegida (`shop.api_key`, em
  `%APPDATA%\ARKLAND-ServerManager`), e `WebApiKey` é "chave gerida pelo TEK" (`TEK_MANAGED_SETTINGS_KEYS`), nunca copiada do catálogo.
- Novo fallback local: `shop_integration.resolve_shop_api_key()` = config local do Server Manager > variável `ARKSHOP_API_KEY` > `.env`
  local da raiz do projeto (ignorado pelo Git). Usado na sincronização dos mapas, no registro de servidores, na subida da loja e no
  painel CustomShop (antes o painel recuperava a chave do próprio catálogo). Testes: `tests/test_webapikey_local_fallback.py`.
- A loja web (`arkshop_web`) sempre leu só `ARKSHOP_API_KEY` (ambiente); nenhuma mudança.
- Binários e C++ **não** foram alterados. Dependência remanescente do C++: o CustomShop faz merge catálogo compartilhado -> `config.json`
  local do mapa, com o local vencendo; se algum mapa tiver a chave **apenas** no catálogo compartilhado implantado (cópia antiga do
  catálogo versionado), ele perde a autenticação ao receber o catálogo vazio. Verificar com a lista do passo 1 antes de sincronizar.
- O histórico Git continua contendo a chave antiga: a rotação (e não a limpeza) é a mitigação real.

## 0.1 Procedimento simples (somente com autorização expressa do operador para cada ação de produção)
Ordem (a loja e os plugins compartilham UM segredo; **não existe** janela de aceitação dupla antiga/nova):
1. **Backup** datado dos `config.json` de CustomShop, CustomDinoDeliver e ArkEventHunt de todos os mapas e do `.env`/config da loja,
   fora do repositório, registrando tamanho + SHA-256 e ACL restrita. Inventário: quais mapas têm a chave só no catálogo implantado.
2. **Gerar** a nova chave fora de logs (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) e guardá-la na config local
   protegida do Server Manager (campo "API Key" da aba Loja) — nunca em chat/commit.
3. **Preparar** sem reiniciar: o Server Manager já propaga `WebApiKey` aos `config.json` dos mapas na sincronização.
4. **Cortar**: atualizar `ARKSHOP_API_KEY` da loja (o Server Manager a exporta ao subir a loja) e reiniciá-la. A partir daqui plugins
   com a chave antiga recebem 401 (compras/entregas ficam enfileiradas, não se perdem).
5. **Reiniciar/recarregar um mapa por vez** (reinício desconecta jogadores; hot reload dos plugins de timer permanece bloqueado).
6. **Verificar** em cada mapa, sem expor o valor: `/shop`, `/eve`, entrega de dino e `/api/diagnostics` = 200; sumiço dos 401 no log da loja.
7. **Revogar** a chave antiga só depois da verificação (remover de `.env`, painel e variáveis) e confirmar que ela retorna 401.

**Indisponibilidade:** do passo 4 até o reinício de cada mapa (5): `/shop`, `/eve`/`/eveadm`, kills e entrega de dino respondem 401;
reiniciar a loja derruba a vitrine por segundos. Mitigação: janela combinada, loja reiniciada imediatamente antes do 1.º mapa.

**Rollback:** enquanto a antiga NÃO foi revogada (passo 7): restaurar o `ARKSHOP_API_KEY` anterior, reiniciar a loja e devolver aos mapas
já atualizados o `config.json` do backup (passo 1). Gatilho: 401 persistente após o reinício de qualquer mapa ou `/api/diagnostics` falhando.
Depois da revogação só há avanço (por isso a verificação do passo 6 precede o 7). Para voltar aos arquivos versionados com chave
vazia nada precisa ser revertido: eles nunca devem voltar a conter a chave.

## 1. Quando rotacionar
Imediatamente se algum commit com a chave (ver §3, itens "rastreado") já saiu da máquina local (push, fork, backup em nuvem,
cópia de pasta). Sem verificação possível, trate a chave como exposta.

## 2. Componentes que usam a WebApiKey (descobertos por nome de campo/arquivo; sem valores)
A mesma chave é o segredo compartilhado entre a loja web (header `X-API-Key`, `ARKSHOP_API_KEY`) e os plugins.

| Componente | Onde fica | Observação |
|---|---|---|
| Loja web (arkshop_web) | variável de ambiente `ARKSHOP_API_KEY` no processo da loja; arquivo `.env` local (ignorado pelo Git); campo "Chave API Web" do painel (`Settings.WebApiKey`) | validação em `plugin/arkshop_web/app.py` (`X-API-Key`); rotas internas de mercado, vitrine, diagnóstico e moderação usam a mesma chave |
| Plugin CustomShop | `plugin/CustomShop/bin/config.json` e `configs/config.json` (`Settings.WebApiKey`), em cada servidor/mapa instalado | `Settings.UiKey` e `CloudShareKey` são outros segredos; não confundir |
| Plugin CustomDinoDeliver | `config.json` (`WebApiKey`) em cada servidor/mapa | sincronizado por `src/shop_integration.py` |
| Plugin ArkEventHunt | `config.json` (`ArkEventHunt.WebApiKey`) em cada servidor/mapa | com chave vazia a loja responde 401 (/eve, /eveadm, kills) |
| ARKLAND Server Manager (app desktop) | `%APPDATA%\ARKLAND-ServerManager\*` (configuração da loja, `shop_cfg.api_key`) e as rotinas de sincronização `src/shop_integration.py` / `src/pages/customshop_panel.py` | é quem propaga a chave aos plugins dos servidores |
| Catálogo / templates versionados | `docs/config.json` (`Settings.WebApiKey`) e `plugin/CustomShop/catalog.json`: **rastreados com a chave** | ver §5; consumidos por `arkshop_web` e `tools/*.py` |
| Instaladores / pacotes | `setup.iss`/PyInstaller empacotam `plugin/*/bin` e `docs/`: um release gerado antes da limpeza leva a chave | regenerar pacotes após limpar os templates |
| Servidores e mapas (todas as instâncias) | cópias de `config.json` dos três plugins acima em cada mapa | após rotacionar, reiniciar o servidor para recarregar (ação de produção) |
| Backups sensíveis | backups de configuração (`*.bak.config.json`, `config.json.bak`, pastas de backup de servidores, backup B5 da Fase 1, bundles `BK-*`) | contêm a chave antiga; apagar/rotacionar conforme §6 |
| Histórico Git local | commits em `docs/config.json` e `plugin/CustomShop/catalog.json` | só some com reescrita de histórico (decisão do operador); por isso a rotação é a mitigação real |

## 3. Pré-requisitos
1. Janela de manutenção: durante a troca, plugins com chave antiga recebem 401 da loja.
2. Gerar a nova chave com gerador criptográfico (>= 32 bytes aleatórios, p.ex. `python -c "import secrets; print(secrets.token_urlsafe(48))"` executado **fora** de qualquer log/terminal compartilhado).
3. Guardar a nova chave somente em cofre/arquivo fora do repositório (ex.: `%APPDATA%\ARKLAND-ServerManager`, `.env` local), com ACL restrita ao usuário.

## 4. Passo a passo (somente com autorização expressa do operador para cada ação de produção)
1. Backup: copiar (novo destino datado, fora do repositório) os `config.json` dos plugins e o `.env`; registrar tamanho + SHA-256; restringir a ACL da pasta (`icacls <pasta> /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F"`).
2. Loja web: definir a nova `ARKSHOP_API_KEY` e reiniciar o processo da loja. Opcional para transição: aceitar temporariamente chave antiga **e** nova (mudança de código; não existe hoje).
3. Aplicar a nova chave em cada servidor/mapa: via painel do Server Manager (sincronização `shop_integration`) ou editando `config.json` de CustomShop, CustomDinoDeliver e ArkEventHunt; **não** colar a chave em chat/commit.
4. Reiniciar/recarregar cada servidor em horário combinado.
5. Verificar sem expor o valor: `/eve`, `/shop`, entrega de dino e `/api/diagnostics` respondem 200 (não 401) em cada mapa; logs de 401 cessam.
6. Revogar a chave antiga (remover do `.env`, do painel e de qualquer variável de ambiente); confirmar que a chave antiga retorna 401.
7. Atualizar o painel/catálogo: manter `Settings.WebApiKey` **vazio** em `docs/config.json` e `plugin/CustomShop/catalog.json` e em todos os templates (ver §5).
8. Rotacionar também, na mesma janela, credenciais fracas citadas na auditoria (RCON/admin com menos de 8 caracteres, senha MySQL).

## 5. Limpeza do que está versionado
- `Settings.WebApiKey` já está vazio em `docs/config.json` e `plugin/CustomShop/catalog.json` (fase 2c, não publicado); `UiKey` não foi tocada (outro segredo, fora do escopo). Esvaziar não protege sem rotação (o valor continua no histórico).
- `plugin/*/bin/config.json` e `plugin/*/configs/config.json` operacionais ficam fora do Git (ver `.gitignore`); o que é versionado são os `*.example`/templates sem segredo.
- Reescrita de histórico (ex.: `git filter-repo`) é opcional, destrutiva e exige autorização separada; **depois** de rotacionar a chave deixa de ser necessária para a segurança.
- O hook/`scripts/check_secrets.py --staged` bloqueia novos commits com credenciais e arquivos de backup de configuração.

## 6. Backups sensíveis
- Mantê-los fora do repositório e fora de pastas sincronizadas; ACL só para o operador; nunca anexar a tickets.
- Nomes `*.bak.config.json`, `*config*.bak`, `cloud_credentials*.json`, `.env*` e a pasta `ARKLAND-recovery-backups` estão no `.gitignore` e bloqueados pelo `check_secrets`.
- Backups anteriores à rotação contêm a chave antiga: após a rotação ela é inútil; mantenha-os apenas pelo valor de restauração e apague quando o operador decidir.
- Para novos bundles Git use `scripts/git_bundle_backup.ps1` (SHA-256 + `git bundle verify`); bundles contêm o histórico (inclusive a chave antiga) e portanto são sensíveis.

## 7. Reversão
Se a loja ficar inacessível: restaurar o backup do passo 4.1 e a variável anterior, reiniciar, investigar. A chave antiga continua válida até ser revogada (passo 6), por isso só revogue após a verificação.
