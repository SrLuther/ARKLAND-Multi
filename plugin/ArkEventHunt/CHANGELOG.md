# Changelog — ArkEventHunt

Versões sincronizadas via `plugin_version.txt` +
`python scripts/sync_plugin_versions.py --plugin ArkEventHunt`.

## [0.5.7] - 2026-12-21

- Build serial da fase 2b (`build_cl.bat` via `scripts/run_plugin_build.ps1`, exit 0, log/resultado `.local/build-logs/ArkEventHunt-20261221-181252-955`): `ArkEventHunt.dll` 880.128 bytes, SHA-256 `4f1418df2c6c6fc2df186d7fe3379d4eff0a71e58de868f1ef74d22af4825c76`. Código sem mudança desde 5ef4b735; a DLL não é reproduzível bit a bit (timestamp do PE). Teste em jogo pendente.

- PLG-03: leitura de exports de módulos (`ScanExports`) protegida por SEH (access violation) e com validação de `e_lfanew`/limites da tabela de nomes; `Plugin_Init` não varre mais todos os módulos do processo (só nomes conhecidos; a varredura completa fica para a resolução tardia). A causa do `c0000005 @ 0x59CB9` é hipótese forte (RVA dentro de `ScanExports`), não confirmada sem dump/PDB.

## [0.5.6] - 2026-11-10

- Adds complete ArkApi logger capture for event commands, validation, spawn/kill lifecycle, API calls, and failures; uploads asynchronously with local spool retry.

## [0.5.5] - 2026-11-02

- Fix Mode B startup reconciliation: add the API-key-authenticated
  `/api/event-hunt/b/instances` endpoint expected by the plugin. It returns
  only ALIVE instances scoped to the requesting server and map, in the JSON
  shape consumed by ArkEventHunt.

## [0.5.4] - 2026-10-02

- **Fix aviso falso "Permissions.dll não encontrado":** a Permissions era
  procurada só em `Plugin_Init`, quando ainda não estava carregada (ArkApi
  carrega por ordem de directório: `ArkEventHunt` < `Permissions`). Agora a
  ligação é **lazy** (1.º uso de `/eveadm` com re-tentativa a cada 5 s) e
  reavaliada 30 s após o arranque; o Init deixou de emitir warning.
- **Fix grupos nunca resolvidos:** a Permissions oficial exporta
  `?IsPlayerInGroup@Permissions@@YA_N_KAEBVFString@@@Z` (C++ mangled), e
  `GetProcAddress("IsPlayerInGroup")` nunca o achava. Resolve-se agora pela
  tabela de exports do PE (mangled `FString const&` ou plain) e chama-se com a
  assinatura correcta.
- Logs precisos: caminho esperado
  (`ArkApi/Plugins/Permissions/Permissions.dll`), se o ficheiro existe,
  módulo/export ligado, exports relacionados se a DLL estiver carregada sem
  `IsPlayerInGroup`. `AdminGroups` vazio → só `bIsAdmin()`.
- Aviso no arranque se `WebApiKey` vazia (401 em `/eve`, `/eveadm` e kills) ou
  `WebApiUrl` aponta para `127.0.0.1`/`localhost`.

## [0.5.3] - 2026-08-05

- **Fix SPAWNED eterno após kill:** Die Mode A já não faz `return` silencioso
  quando membership API falha — dono do claim → `complete` com `team_id` do
  claim; não-dono → `fail api_membership` (desbloqueia o claim).
- Outcome Mode A: idempotência por `claim_id` (sobrevive a `Unbind`); POST
  reliable com 8 retries + log ERROR se falhar.
- Chat feedback no kill (ok / weapon / stolen / API / dino sem registry).
- `tag:melee` reconhece sword/pike/club/…; OfficialPath inclui `weapsword`.
- Mode A spawn TTL (`dino_ttl_sec`) + expire → `POST .../fail` `expired`.
- UTF-8 chat: `SendMsg` via `ClientChatMessage` wide (corrige `já não` → `j?`).

## [0.5.2] - 2026-08-05

- HTTP 4xx: log inclui `body=` (preview) além de `body_len` — diagnóstico de
  `dino_disabled` / sessão / instância viva sem adivinhar pelo tamanho.
- `/eveadm` reject log também imprime o body da API.

## [0.5.1] - 2026-08-05

- `/eve` e `/eveadm`: rejeições HTTP ≥400 mostram `Motivo:` com o `error` da API
  (ex.: sessão não ACTIVE, dino já vivo, catálogo off) em vez de mensagem opaca.
- `/eveadm` 404: hint de que códigos Mode A usam `/eve`, não `/eveadm`.

## [0.5.0] - 2026-08-05

- Loot on COMPLETED: `loot_on_complete` `[{blueprint, qty}]` no desafio A / dino B.
- Die válido → `GiveItem` ao inventário do killer (idempotente via `MarkOutcomeSent`).
- Inventário cheio → chat `LootInventoryFull` + log; FAIL nunca entrega loot.
- by-code / Mode B claim-summon incluem a lista; UI Catálogo A edita linhas (sem alfa nos exemplos).

## [0.4.2] - 2026-08-05

- Chat UTF-8: `SendMsg` / `BroadcastChat` convertem UTF-8→ACP/wide
  (corrige `inacess??vel` e acentos nas Messages).
- README + `config.json.example`: como apontar `WebApiUrl`/`WebApiKey` à
  mesma loja LAN do admin web; nota explícita de que ranking_blocked ≠ ACTIVE.
- TEK sync Loja: escreve `WebApiUrl`/`WebApiKey` no config ArkEventHunt.

## [0.4.1] - 2026-08-05

- `/eve`: distingue falha de membership API (`EveMembershipApiDown`) vs
  membro não ACTIVE (`EveNotActiveMember`) — HTTP 4xx/`ok:false` já não
  mostram a mensagem de “não és membro”.
- Logs mais claros no check de Equipe; Die também rejeita `ok:false`/HTTP≥400
  como falha de API (não como resposta válida).
- Nota: `ranking_blocked` (“fora do ranking”) **não** afecta membership ACTIVE.

## [0.4.0] - 2026-08-04

- **Mode B:** `/eveadm <código>` (admin `bIsAdmin` ou `ModeB.AdminGroups` via Permissions).
- HTTP §9.3: `GET /b/codes/<code>` → spawn wild → `POST /b/instances/spawned` (tag `mode=PUBLIC`).
- Die/TakeDamage Mode B: mesmas regras % arma / oficial / torpor; `allow_personal_tames`;
  kill → `POST .../kill` (Team+MVP só se inscrita — API); tame proibido → `valid=false` `tame`.
- TTL por instância: aviso chat T−60s + expire (despawn + `POST .../expire`); sem TTL → fica até morte.
- A+B coexistentes (registry por `mode`); `/eveadm status`.
- Polish: `PostJsonRetry` / `PostJsonDetached`, despawn helpers, reconcile orphan binds no load.

## [0.3.0] - 2026-08-04

- Motor de arma: rastreio HP em `TakeDamage` + golpe fatal em `Die`;
  `MinAllowedWeaponDamageRatio` (default 0.80), `ForbidTorpor`, `OfficialWeaponsOnly`.
- Arma desconhecida / mods / tames → dano **other** (anti-cheese).
- `/eve`: lê knobs do by-code; opcional `GrantWeaponOnStart` (GiveItem oficial).
- Config: catálogo oficial embutido + overrides JSON.

## [0.2.0] - 2026-08-04

- Mode A in-game: `/eve <código>` (só owner) → HTTP by-code → SpawnDino wild → bind → Die.
- Regras locked no Die: arma errada → `POST .../fail` (`weapon`); outra Equipe / sem Equipe → `fail` (`stolen`); kill válido → `.../complete`.
- Config: `Enabled`, `WebApiUrl`, `WebApiKey`, `WeaponWhitelist`, `ServerId`, `ModeA.Enabled`.
- `HuntHttpClient` (WinHTTP + `X-API-Key`); paths alinhados à spec §9.2.
- Mantém `/evespike`; `/eveadm` continua stub Mode B.

## [0.1.0] - 2026-08-03

- Scaffold spike ASE: `/evespike`, stubs `/eve` e `/eveadm`, Die hook + registry in-memory.
- Config `ArkEventHunt` + `EventHunt.Reload`.
- Instalação via TEK/Manager (aba Plugins + botão Loja), padrão ArkPlayer.
