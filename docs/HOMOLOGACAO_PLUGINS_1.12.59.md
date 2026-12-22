# Homologação de plugins — candidata 1.12.59 (não publicada)

Escopo: preparação local. Nada aqui foi instalado em servidor; nenhum teste em jogo foi executado.
Regra geral de aplicação em jogo: somente em mapa/servidor previamente autorizado, com o mapa vazio
confirmado por RCON, backup da DLL anterior (tamanho + SHA-256) e unload/load do plugin pelo gerenciador.
Hot reload permanece BLOQUEADO para CustomShop, ArkPlayer e CustomDinoDeliver (nada foi alterado).

## 1. Tabela de binários (reutilizados da fase 2b; nenhuma fonte C++ mudou nesta fase, então nenhum rebuild)

Comando de todos os builds: `scripts\run_plugin_build.ps1` -> `plugin\<P>\build_cl.bat`. Logs/resultados em
`ARKLAND\Worktrees\recuperacao\recovery-phase02b-plg\.local\build-logs\` (local, não versionado). Exit code é o do `.result.json`.
As DLLs não são reproduzíveis bit a bit (timestamp do PE); o hash confirmado abaixo é o da árvore atual.

| Plugin | Versão | Commit de origem | Log / result | Exit | Tamanho (bytes) | SHA-256 | Testes | Config |
|---|---|---|---|---|---|---|---|---|
| StructureLimits | 0.9.21-dev | 32cfc26d | StructureLimits-20261221-180326-323 | 0 | 1.311.744 | e4d3839a789993179b16c02b805454f4c6f5d1472bc2568eeb3515910f957eda | `build_core_tests.bat` (fase 2b) | `configs/` do repo; sem alteração |
| OwnerIndexer (ARKLAND-OwnerIndexer.exe, junto da build acima) | 1.0.x | 32cfc26d | idem | 0 | 8.637.751 | e50e02aac98efec8253f1d74388157772d1a86c7ac49f1593d67227c4f9d29e4 | pytest `plugin/StructureLimits` (suíte integral) | idem |
| Moderation | 0.1.3 | e20a2b6c | Moderation-20261221-181035-778 | 0 | 702.464 | a452fc09cf849e498a1af21e502be3f4e56fb9dae25785328ee39b715873ea84 | `build_tests.bat` exit 0 (Moderation-tests-20261221-181013-812) + pytest web | `EnableItemAttributes` por mapa |
| ArkEventHunt | 0.5.7 | 5ef4b735 (+ SEH PLG-03) | ArkEventHunt-20261221-181252-955 | 0 | 880.128 | 4f1418df2c6c6fc2df186d7fe3379d4eff0a71e58de868f1ef74d22af4825c76 | pytest da suíte | `configs/` sem alteração |
| FazendaRecursos | 0.1.36 | 5ef4b735 (+ SEH) | FazendaRecursos-20261221-181552-697 | 0 | 971.264 | e92d56665acc9c1c9e7b2986e6a8aa4b2584ec24ae3a71308ea510af2a5da5c1 | pytest da suíte | `bin/config.json` e `configs/config.json` sem alteração |

Hashes recalculados nesta fase na worktree `recovery/phase-02c-plg`: coincidem com os da fase 2b. Árvore limpa.
Conferir antes de qualquer cópia: `Get-FileHash -Algorithm SHA256 <dll>` contra a coluna acima.

## 2. Decisões desta fase (itens de código)

- PLG-10 (peso por ciclo, Moderation `ItemAttributes.cpp`): `Tick()` percorre UM controlador por tick do timer
  (`RefreshPlayerInventory`). Custo por passagem: O(itens do inventário) lookups em `unordered_map` (barato) e,
  se algum item tem regra, `UpdateInventoryWeight` + `UpdateWeightStat(true)` (recalcula e replica o peso do
  jogador) mesmo sem mudança de valor. Com N jogadores, cada jogador é recalculado a cada N ticks. A correção
  candidata (só recalcular se `ApplyInstanceOverride` alterou algum valor) NÃO foi aplicada: não é validável sem
  servidor (o cálculo de peso/replicação é do jogo) e a DLL atual já é o binário compilado e conferido. Fica como
  melhoria pós-homologação; o hook `GetItemWeight` corrige a instância por chamada, de modo que o peso efetivo
  segue correto. Critério de medição em jogo: seção 4.2.
- Hash síncrono em `plan_world_launch`: a decisão (cabeçalho de 2 bytes) agora é separada da auditoria. O SHA-256
  integral do `.ark` passou a rodar na thread de trabalho antes de abrir o processo (`defer_audit=True`,
  `run_deferred_audit`), em `server_manager.py` e `asm_server_manager.py`. A verificação não foi enfraquecida nem
  adiada para depois do início (o hash continua sendo do mundo intocado). Falha de auditoria segue sendo aviso (PLG-07).
  Padrão `defer_audit=False` mantém o comportamento síncrono anterior.
- Ancient Essence / ItemManager: o casamento web foi provado por teste com o caminho real
  `/Game/Mods/ArkOmega/Items/Essence/PrimalItem_AncientEssence.PrimalItem_AncientEssence_C` (aceito, gravado
  literalmente, chave casefold sem duplicata; formas sem `_C`, sem `/Game/` ou com espaço são recusadas). Pelo
  código C++: a regra é aplicada por `UClass*` carregada via `BPLoadClass` (caminho completo, depois sem `_C`);
  a aplicação FALHA com log `ItemAttributes: <classe>: Effective stack differs from requested stack; check Game.ini
  and multipliers` se o stack efetivo (Game.ini/multiplicadores, ex.: `ConfigOverrideItemMaxQuantity`) diferir do
  pedido, e com `Blueprint class could not be loaded` se o mod não estiver carregado. Hipótese mais provável para
  "não está pegando": uma dessas duas mensagens no log, ou item do inventário que não é da classe exata
  (subclasse/variante). Só é provável em jogo: ver 4.2.

## 3. Pendências em jogo (nada abaixo foi executado)

Todos os roteiros usam RCON/console ou chat do administrador. "Reverter" = descarregar o plugin e restaurar a DLL/config do backup.

## 4. Roteiros

### 4.1 StructureLimits 0.9.21-dev + OwnerIndexer — recertificação no mapa 05
Pré: mapa 05 vazio (RCON `ListPlayers`), backup de `StructureLimits.dll`, `ARKLAND-OwnerIndexer.exe`, config e `Saved` do plugin (tamanho+SHA-256). Piloto/bloqueio desligados (modo observação).
1. Copiar DLL + indexador (hashes da tabela) e carregar. Passo de aceite: log do ArkApi mostra `StructureLimits 0.9.21-dev` e nenhum `c0000005`.
2. RCON `StructureLimits.Status`. Aceite: versão 0.9.21-dev, saúde OK, piloto/bloqueio inativos, índice de proprietários "verificado" (indexador acionado pelo worker, sem erro de hash/estabilidade).
3. Aguardar uma varredura completa. Aceite: contagem de estruturas e tribos coerente com a última certificação do 05 (259 estruturas observadas na referência de 29/11; divergência deve ser explicável) e as pendências de atribuição conhecidas (4 fundações) inalteradas ou menores.
4. Conectar um jogador de teste, construir/recolher uma estrutura. `StructureLimits.Status` mostra a contagem variando; `StructureLimits.Certify` conforme `IMPLANTACAO_0.9.md` quando autorizado.
5. Reiniciar o mapa uma vez (autorizado) e repetir 2. Aceite: estado persistido, sem recomputo inesperado.
Olhar: `ArkApi_*.log` (linhas StructureLimits/OwnerIndexer), `Saved/.../StructureLimits` (journal/runtime), processo do indexador encerrado.
Reverter: `StructureLimits.Enforcement off` se aplicável, unload, restaurar DLL/exe/config do backup, load.

### 4.2 Moderation 0.1.3 (ItemManager, Ancient Essence, PLG-10)
Pré: mapa de teste/05 autorizado, `EnableItemAttributes=true`, backup de `item_attributes.json`.
1. No painel web (ItemManager) criar regra para Ancient Essence (caminho acima) com stack/peso; ou `/item` em jogo com o item no inventário e salvar a regra. Aceite: `item_attributes.json` contém exatamente o `class_path` acima.
2. Recarregar o mapa pelo botão Recarregar (RCON `Moderation.Reload`/equivalente do `_reload`). Aceite no log: `ItemAttributes: class defaults updated for ...AncientEssence_C (effective stack N)`. Se aparecer `Effective stack differs...` ajustar Game.ini/multiplicadores (causa identificada) ou usar o stack efetivo; se `could not be loaded`, o mod/caminho não está carregado nesse mapa.
3. Jogador com Ancient Essence já no inventário (item pré-existente) e outro no baú/dino: conferir peso total e stack. Aceite: peso por unidade = `stack_weight/stack efetivo`; peso carregado do jogador atualiza em até N ticks (N = jogadores online).
4. PLG-10: com 1, 10 e 30 jogadores (ou simulado por contas de teste) registrar o tempo de tick do servidor (`stat unit`/log de frame) com e sem regras ativas. Aceite: sem aumento perceptível de frame time (<1 ms médio atribuível); se houver, aplicar a otimização "recalcular só se mudou".
Olhar: linhas `ItemAttributes:` no log. Reverter: restaurar `item_attributes.json`, recarregar; ou `EnableItemAttributes=false` e reiniciar.
Limite conhecido: a dica de item no cliente mostra o peso original do mod.

### 4.3 ArkEventHunt 0.5.7 (estabilidade)
Pré: mapa autorizado; backup da DLL e config; dump anterior `c0000005 @ 0x59CB9` como referência.
1. Carregar o plugin com o servidor ligando e com outros plugins (StructureLimits). Aceite: inicialização completa sem crash; log mostra versão 0.5.7 e `Plugin_Init` sem varredura completa de módulos.
2. RCON `EventHunt.Reload`. Aceite: sem erro; configuração relida.
3. `/eve`, `/eveadm`, `/evespike` com administrador/jogador de teste: um ciclo completo de evento. Aceite: início, progresso, fim, sem erro no log.
4. Soak: 24 h com o plugin carregado. Aceite: zero `c0000005`, zero reinício inesperado do processo.
Reverter: unload e restaurar a DLL anterior.

### 4.4 FazendaRecursos 0.1.36
Pré: mapa autorizado; backup da DLL e `config.json`.
1. Carregar. Aceite: log com 0.1.36 e sem falha em `FarmPerms::Scan`.
2. RCON `Fazenda.Reload`. Aceite: configuração relida sem erro.
3. Jogador de teste: `/fazenda`, `/fazstatus`, `/fazcoletar`, `/fazconfirmar`, `/fazresgatar`, `/fazrecuperar`. Aceite: coleta credita itens (incluindo Ancient Essence quando configurada) sem duplicar; recuperação restaura estado.
4. Soak: 24 h, sem crash e sem crescimento anômalo de memória.
Reverter: unload e restaurar DLL/config.

### 4.5 plan_world_launch (gerenciador, local)
Iniciar um servidor de teste pelo gerenciador com mundo grande. Aceite: a UI não congela ao clicar Iniciar; o JSON de auditoria em `Saved/Config/ARKLAND/world_save_guard/` existe antes do processo abrir e contém `world_sha256` igual ao `Get-FileHash` do `.ark`.
