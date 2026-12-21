# Rotação da WebApiKey do CustomShop (procedimento, não executado)

Documento operacional. **Nada aqui foi executado**: nenhuma chave foi rotacionada, nenhum arquivo foi alterado e o histórico Git
não foi reescrito. Valores de credencial nunca devem constar neste documento, em logs, tickets ou mensagens de commit.
Contexto: `docs/audits/ARKLAND_SECRETS_AUDIT.md` (SEC-001/SEC-083: a chave aparece em arquivos rastreados e no histórico local).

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

## 5. Limpeza do que está versionado (após a rotação; precisa de autorização)
- Esvaziar `Settings.WebApiKey` (e `UiKey` se aplicável) em `docs/config.json` e `plugin/CustomShop/catalog.json` e commitar. Esses arquivos alimentam a loja e `tools/*.py`; o runtime deve ler o segredo de `ARKSHOP_API_KEY`/config operacional fora do repositório. Sem rotação prévia, esvaziar não protege (o valor continua no histórico).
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
