# Relatório consolidado da Fase 1 — ARKLAND

**Natureza do documento:** consolidação de evidências até 11/12/2026, incluindo o relatório preliminar, sua reavaliação e a Fase 1.3. É suficiente para deliberar sobre **correções específicas** identificadas, mas **não certifica auditoria integral do cluster**: módulos extensos não foram revistos semanticamente linha a linha e ambientes reais/ASE não estavam disponíveis. Nenhuma correção de Fase 2 foi iniciada.

**Data:** 11/12/2026. **Escopo:** checkout `D:\DOC\arkland-multi`, somente leitura do projeto até a criação deste relatório. **Estado:** diagnóstico preliminar, sem autorização para correções. Nenhum arquivo de código, configuração operacional, banco ou servidor foi alterado.

## 1. Resumo executivo e método

O inventário encontrou **10 diretórios sob `plugin/`**: sete plugins C++ com DLL local, um plugin C++ observacional sem DLL em `bin/`, a Web Store Python e um diretório `Permissions` que contém apenas configuração. Foram **10 componentes classificados por inventário**, mas **zero validados operacionalmente**. A auditoria expandiu buscas estáticas para todos os módulos C++ próprios e AST de 761 arquivos Python, mas isso **não equivale à inspeção semântica integral dos 3.067 arquivos visíveis por `rg --files`** (2.968 versionados em Git). O relatório consolidado registra **27 ocorrências**: **6 críticas, 13 altas, 6 médias, 1 baixa e 1 informativa**. Há erros confirmados no código, riscos potenciais e uma lacuna funcional documentada; as naturezas individuais constam em cada ocorrência. Não há prova de incidente em produção.

O estado geral **não é validável para estabilidade do cluster** neste checkout. A inicialização do Server Manager está quebrada no estado local não versionado do monitor; há operações jogo↔banco não atômicas e threads HTTP sem drenagem comprovada no descarregamento. `git status` mostrou **241 arquivos rastreados modificados** e outros itens não rastreados (269 entradas no total antes deste relatório). As mudanças de outros agentes não podem ser atribuídas com segurança apenas pelo diff. HEAD: `efbc090c` (release v1.12.53, 10/12/2026). O relatório preserva essas alterações.

**Limites importantes:** não houve acesso aos processos/arquivos efetivos de todos os mapas, logs completos do cluster, bancos reais, schemas aplicados, inventário de plugins de terceiros instalados, nem comparação hash-a-hash fonte↔DLL↔servidor. As DLLs locais provam só presença em `bin/`, não versão implantada. Não houve migração, reload de VS Code nem operação de produção. A seção complementar documenta build/testes isolados. O painel Problems foi consultado diretamente: retornou diagnósticos para `src/monitoring/unified_health_monitor.py`, incluindo whitespace, imports obsoletos e `except Exception: pass`; a consulta global retornou apenas esse arquivo, o que não equivale a varredura completa do workspace. `cl`, `cmake`, `ruff`, `pyright` e `mypy` não estavam no PATH inicial da sessão; foram localizados MSVC 18.6 e Ruff no venv. Pyright/Mypy seguem indisponíveis. SDK ArkServerAPI e `ArkApi.lib` existem localmente.

### Inventário, dependências e comunicação

Arquitetura observada: plugins C++/ArkServerAPI 3.56+ em ASE; Web Store Python e serviços MySQL, SQLite, RCON, Steam, Discord, HTTP com `X-API-Key`; desktop Python (CustomTkinter, psutil, Paramiko). Há também artefatos JavaScript/TypeScript em `artifacts/`, `lib/` e `scripts/`. A comunicação relevante passa por `CustomShop`↔Web Store↔MySQL↔servidores, `CustomDinoDeliver`↔fila HTTP da Web Store, `ArkEventHunt`↔endpoints de evento/equipe, `FazendaRecursos`↔tabelas `farm_*`, `Moderation`↔API do painel, `ArkPlayer`↔Permissions/Points, e desktop↔RCON/agente/serviços. Os contratos foram identificados por documentação e trechos de código; autenticação, transações e reconciliação **não** foram auditadas ponta a ponta.

| Diretório | Arquivos locais (inclusive gerados/terceiros) | Evidência de estado |
|---|---:|---|
| ArkEventHunt | 40 | DLL local; uso real por mapa desconhecido |
| ArkPlayer | 33 | DLL local; uso real por mapa desconhecido |
| arkshop_web | 1.774 | aplicação web; implantação desconhecida |
| CustomDinoDeliver | 33 | DLL local; uso real por mapa desconhecido |
| CustomShop | 498 | DLL local; inclui SDK/vendor; uso real desconhecido |
| EngramLevel | 27 | DLL local; uso real desconhecido |
| FazendaRecursos | 27 | DLL local; documentação de build de teste |
| Moderation | 15 | DLL local; README indica homologação parcial |
| Permissions | 1 | só configuração; binário/código não estão nesta árvore |
| StructureLimits | 21 | fonte observacional; sem DLL local em `bin/` |

**Cuidado com documentação:** o README da raiz descreve Next.js/Prisma, enquanto as dependências Python e a Web Store local apontam outra arquitetura. O README de StructureLimits também narra marcos históricos diversos, não prova estado operacional atual. Arquivos de `bin/` datam de 10/11 a 10/12/2026. Não foi comparado o hash dessas DLLs com os servidores.

## 2. Situação individual dos componentes

As avaliações abaixo são **limitadas às evidências citadas**; “sem achado” significa ausência de achado nesta amostra, nunca aprovação integral. `ND` = não demonstrado. Build/teste atuais não executados para todos.

### ArkEventHunt

- **Finalidade/estado:** eventos de caça modos A/B; DLL local, implantação ND.
- **Lógica/estrutura:** hooks, comandos, registro, ciclo de vida e HTTP identificados; revisão integral ND.
- **Segurança/estabilidade/desempenho:** alto risco em posts assíncronos destacáveis e resultado após falha HTTP (AUD-0006/0007); carga de threads e ciclo de unload não medidos.
- **Integrações:** Web Store, equipes, Permissions e HTTP; contratos de idempotência não validados.
- **Compilação/testes:** análise sintática e build completo com link em `%TEMP%` sem erros; runtime ND. **Problemas:** 2; **riscos potenciais:** 2. **Situação:** necessita de correções ou comprovação de segurança.

### ArkPlayer

- **Finalidade/estado:** comandos de jogador e dano visual; DLL local, implantação ND.
- **Lógica/estrutura:** `Plugin_Init`, registro de comandos e hook `BeginPlay` examinados; demais módulos não exauridos.
- **Segurança/estabilidade/desempenho:** README registra falhas em `/loot` e visualização de dano (AUD-0009); a revisão ampliada encontrou risco de autorização e perda de inventário (AUD-0013/0014).
- **Integrações:** Permissions e API de pontos CustomShop; funcionamento em todos os mapas ND.
- **Compilação/testes:** análise sintática e build completo com link em `%TEMP%` sem erros; runtime ND. **Problemas associados:** 3 (AUD-0009/0013/0014); **riscos potenciais:** 2. **Situação:** crítico até validação do `/loot`; não validado operacionalmente.

### arkshop_web

- **Finalidade/estado:** catálogo, administração, pagamentos e filas; implantação ND.
- **Lógica/estrutura:** README, `db_pool.py` e referências de integração inspecionados; 244 arquivos Python locais exigem revisão adicional.
- **Segurança/estabilidade/desempenho:** boot local falhou por import inexistente (AUD-0011); outro import do chat falha ao consultar catálogo (AUD-0020); fluxo de reclaim Dino Lab e contratos de claim/ack exigem revisão (AUD-0012/0015). Fluxos de pedidos, migrações, autenticação e concorrência não auditados integralmente.
- **Integrações:** MySQL/SQLite conforme subsistemas, RCON, Steam, Discord, MercadoPago, APIs dos plugins.
- **Compilação/testes:** sintaxe Python válida; três suites bloqueadas na coleta sem shim por AUD-0011, mas 107 testes de serviços web passaram com shims apenas em memória (chat não validado). **Problemas associados:** AUD-0011/0012/0015/0019/0020/0021/0022/0023/0027 e integração AUD-0017. **Situação:** crítico no checkout local; não validado operacionalmente.
- **Atualização Fase 1.3:** fluxo de compra, idempotência e recuperação de entregas acrescentaram AUD-0021/0022/0023/0027; cinco testes independentes do pool e 107 testes de serviços web com shims passaram, mas o boot web real ainda está bloqueado por AUD-0011.

### CustomDinoDeliver

- **Finalidade/estado:** entregar dinos customizados via fila HTTP; DLL local, implantação ND.
- **Lógica/estrutura:** inicialização, hooks, comandos e shutdown identificados; execução de claim/delivered/release ND.
- **Segurança/estabilidade/desempenho:** recuperação após falha externa, ponteiro em timer e HTTP síncrono têm riscos AUD-0015/0016/0018.
- **Integrações:** Web Store via `X-API-Key` e mundo ASE.
- **Compilação/testes:** análise sintática e build completo com link em `%TEMP%` sem erros; suite web de Dino Lab bloqueada na coleta. **Problemas associados:** 3 riscos (AUD-0015/0016/0018). **Situação:** necessita de validação/correções; não validado operacionalmente.

### CustomShop

- **Finalidade/estado:** economia, loja, kits, inventário nuvem e entregas; DLL local, implantação ND.
- **Lógica/estrutura:** `Plugin_Init/Unload` e upload da nuvem revisados; demais módulos extensos não exauridos.
- **Segurança/estabilidade/desempenho:** risco crítico entre remoção e persistência MySQL (AUD-0004); resgate do Comércio sem reserva confirmada (AUD-0012), upload sem journal (AUD-0017), timer/HTTP no tick (AUD-0016/0018).
- **Integrações:** Web Store, MySQL/SQLite, Permissions, RCON e jogadores.
- **Compilação/testes:** análise sintática MSVC sem erros; build completo com link em `%TEMP%` passou; `VitrineMatchSelfTest` passou em `%TEMP%`; testes web de claims bloqueados na coleta. **Problemas associados:** AUD-0004/0012/0016/0017/0018/0021/0027 (inclui web). **Situação:** crítico até validação dos fluxos de entrega e recuperação.

### EngramLevel

- **Finalidade/estado:** desbloqueio por nível e máscara de crash ASE; DLL local, implantação ND.
- **Lógica/estrutura:** hook `ServerApplyLevelUp` e rotina de restauração examinados, mas não SDK/runtime completos.
- **Segurança/estabilidade/desempenho:** em ausência de GameMode o hook retorna sem chamar original, comportamento intencional documentado porém com perda potencial do level-up (AUD-0010); carga ND.
- **Integrações:** API do jogo e configurações de engramas.
- **Compilação/testes:** análise sintática e build completo com link em `%TEMP%` sem erros; runtime ND. **Problemas:** 1 informativo; **riscos potenciais:** 1. **Situação:** funcional com ressalvas, não validado operacionalmente.

### FazendaRecursos

- **Finalidade/estado:** produção/estoque e resgate; DLL local de teste, implantação ND.
- **Lógica/estrutura:** claim transacional MySQL e comando `/fazresgatar` examinados.
- **Segurança/estabilidade/desempenho:** item concedido antes de confirmação SQL; risco de duplicação/inconsistência após falha (AUD-0005). Worker de sync existe; operação em carga ND.
- **Integrações:** Web Store, tabelas `farm_*`, jogo e MySQL.
- **Compilação/testes:** análise sintática e build completo com link em `%TEMP%` sem erros; runtime ND. **Problemas associados:** AUD-0005/0019; **riscos potenciais:** 2. **Situação:** necessita de correções/validação.

### Moderation

- **Finalidade/estado:** notificações de tribo e ItemManager; DLL de homologação local, implantação ND.
- **Lógica/estrutura:** comando, inicialização, fila HTTP com limite 32 e shutdown examinados.
- **Segurança/estabilidade/desempenho:** HTTPS exigido salvo opção explícita de teste, timeouts definidos; restante ND.
- **Integrações:** API de moderação da Web Store e jogo.
- **Compilação/testes:** análise sintática e build completo com link em `%TEMP%` sem erros; runtime ND. **Problemas:** 0 nesta amostra; **riscos potenciais adicionais:** ND. **Situação:** não validado por limites da auditoria; README declara implementação parcial.

### Permissions

- **Finalidade/estado:** permissões dependidas por outros plugins; só `configs/config.json` nesta árvore.
- **Lógica/estrutura/segurança/estabilidade/desempenho:** não auditáveis sem fonte/binário/versão instalada.
- **Integrações:** ArkPlayer e CustomShop declaram dependência; ArkEventHunt resolve API após boot.
- **Compilação/testes:** não aplicável localmente/ND. **Problemas:** 0 confirmados; **riscos potenciais adicionais:** ND. **Situação:** não validado por limitações técnicas.

### StructureLimits

- **Finalidade/estado:** núcleo/observador de limites de estruturas, sem DLL local de `bin/` e sem enforcement funcional documentado.
- **Lógica/estrutura:** `Main.cpp`, README, parser/persistência identificados; núcleo não revisado integralmente.
- **Segurança/estabilidade/desempenho:** observer fail-open e varredura de mundo opt-in; impacto em mapa cheio ND.
- **Integrações:** interface web de leitura e schema SQL proposto, sem sink ativo documentado.
- **Compilação/testes:** núcleo compilado e testes passaram; DLL observacional compilada em `%TEMP%`. **Problemas:** 0 defeitos confirmados nesta avaliação; **lacuna funcional:** AUD-0008. **Situação:** observador local compilável, não validado em ASE; não usar como limitador.

## 3. Ocorrências individuais

### AUD-0001 — Server Manager não inicializa com monitor ausente

- **Componente/gravidade/natureza:** desktop/monitoramento; **crítico; erro confirmado no código local**.
- **Local:** `src/server_manager.py:796-797`, `src/monitoring/unified_health_monitor.py:1-154`, `ServerManager.__init__`.
- **Problema/evidência/causa:** o construtor importa `UnifiedHealthMonitor`, mas o módulo termina após `RecoveryAuditLogger`; não define/importa essa classe. Import obrigatório, sem `try` em torno dele. O arquivo do monitor está não rastreado, logo não se deve inferir que HEAD publicado tem o mesmo defeito.
- **Consequência/condição/abrangência:** ao instanciar ServerManager com esta árvore local, `ImportError` interrompe a inicialização; os workers são iniciados antes do import. Desktop e controle de servidores potencialmente afetados. Não prova que uma versão implantada esteja quebrada.
- **Correção proposta/arquivos:** decidir o contrato real do monitor; implementar/integrar classe e ciclo de vida ou remover a integração inacabada de modo coordenado em `src/server_manager.py` e `src/monitoring/unified_health_monitor.py`, sem desabilitar silenciosamente proteção. Confirmar também AUD-0002/0003.
- **Risco/efeitos/testes/reversão/confiança/situação:** risco de alterar watchdog/restart; teste unitário de construção com e sem workers e teste de integração de shutdown; rollback via commit/revert antes de implantação. Confiança **alta**; **aguardando aprovação**.

### AUD-0002 — atributo `config_manager` inexistente na chamada nova

- **Componente/gravidade/natureza:** desktop; **alto; erro confirmado no código local**, hoje mascarado por AUD-0001.
- **Local:** `src/server_manager.py:749-797`, `ServerManager.__init__`.
- **Problema/evidência/causa:** o construtor não recebe nem atribui `self.config_manager`, mas o passa a `UnifiedHealthMonitor(self, self.config_manager)`. Busca de referências no arquivo encontrou só essa ocorrência.
- **Consequência/condição/abrangência:** ao corrigir apenas o import, a construção falhará com `AttributeError`; desktop e workers já iniciados afetados.
- **Correção proposta/arquivos:** definir fonte de configuração existente e interface injetada de fato; ajustar `src/server_manager.py` e contrato do monitor, sem inventar atributo global.
- **Risco/efeitos/testes/reversão/confiança/situação:** configuração incorreta pode reiniciar mapa errado; testar inicialização/injeção e degradação segura; revert da integração. Confiança **alta**; **aguardando aprovação**.

### AUD-0003 — proteção de restart e auditoria apenas instanciadas

- **Componente/gravidade/natureza:** desktop; **alto; erro confirmado de integração**.
- **Local:** `src/server_manager.py:38-116,779-782` (`RecoveryCircuitBreaker`, `RecoveryAuditLogger`, `ServerManager.__init__`).
- **Problema/evidência/causa:** busca no arquivo encontrou `can_restart` e `log_pre_action` somente nas definições, e os objetos somente no construtor. Não há chamada encontrada nos fluxos de restart. Os comentários “persistente” também divergem de lista em memória.
- **Consequência/condição/abrangência:** se o restart prosseguir por este gerente, ele não recebe a proteção/auditoria prometidas; ciclos de restart e falta de trilha em todos os mapas geridos. Não demonstra um ciclo ocorrido.
- **Correção proposta/arquivos:** integrar gate e auditoria pré/pós ação no ponto único de reinício em `src/server_manager.py`, persistir estado ou corrigir contrato/documentação, com falha segura quando a auditoria obrigatória não gravar.
- **Risco/efeitos/testes/reversão/confiança/situação:** bloqueio indevido de restart legítimo; testar concorrência, janelas e reboot do gerente; feature flag/revert da integração. Confiança **alta** quanto ao desuso, não à incidência em produção; **aguardando aprovação**.

### AUD-0004 — upload nuvem remove itens antes de commit MySQL

- **Componente/gravidade/natureza:** CustomShop; **crítico; risco potencial**.
- **Local:** `plugin/CustomShop/src/ShopCloudInventory.cpp:663-771`, rotina de upload.
- **Problema/evidência/causa:** o código remove todos os itens do inventário, depois inicia transação SQL, insere e confirma. Em erros tratados tenta `RestoreItemsFromHex`, mas desligamento/crash entre remoção e persistência, ou restauração parcial, não é transacionável com o banco.
- **Consequência/condição/abrangência:** perda temporária/permanente ou inconsistência do inventário sob crash, falha de banco ou restauração incompleta; jogador, servidor e cloud inventory afetados. Não há prova de perda real.
- **Correção proposta/arquivos:** desenhar protocolo durável com intenção/idempotência e reconciliação antes de alterar `ShopCloudInventory.cpp` e schema/serviço correspondente; nunca afirmar atomicidade entre jogo e MySQL sem protocolo de recuperação.
- **Risco/efeitos/testes/reversão/confiança/situação:** risco de duplicação ao trocar ordem; testes com crash injetado em cada fronteira, failover DB e item real em ASE isolado; rollout por flag e rollback de DLL/schema reversível. Confiança **alta** no risco, impacto real não medido; **aguardando aprovação**.

### AUD-0005 — resgate Fazenda concede item antes de confirmar SQL

- **Componente/gravidade/natureza:** FazendaRecursos; **alto; risco potencial**.
- **Local:** `plugin/FazendaRecursos/src/FarmCommands.cpp:527-547` (`CmdRedeem`), `plugin/FazendaRecursos/src/FarmSync.cpp:156-245` (`CompleteRedemptionStack`).
- **Problema/evidência/causa:** `GiveFarmStack` precede `CompleteRedemptionStack(..., true)`; falha da confirmação deixa item no jogo e linha pendente/retentável. O código registra esse estado e pede inspeção manual, mas não o resolve automaticamente.
- **Consequência/condição/abrangência:** repetição após falha pode duplicar entrega ou gerar saldo divergente; jogador/economia e mapas que compartilham estoque. Evidência é de sequência de código, não de incidente observado.
- **Correção proposta/arquivos:** introduzir protocolo de entrega idempotente e reconciliação com recibo durável em `FarmCommands.cpp`, `FarmSync.cpp` e banco/serviço web quando aprovado.
- **Risco/efeitos/testes/reversão/confiança/situação:** risco de bloqueio/perda se marcar antes da entrega; testar crash/retry entre cada etapa e transições multi-mapa em ASE isolado; reversão por versão anterior com reconciliação dos pedidos em aberto. Confiança **alta**; **aguardando aprovação**.

### AUD-0006 — posts destacados podem sobreviver ao descarregamento

- **Componente/gravidade/natureza:** ArkEventHunt; **alto; risco potencial**.
- **Local:** `plugin/ArkEventHunt/src/HuntHttpClient.cpp:250-266` (`PostJsonDetached`), `src/HuntHooks.cpp:274-300` (`ReliablePostJson`), `src/Main.cpp:46-53` (`Plugin_Unload`).
- **Problema/evidência/causa:** duas rotinas criam `std::thread(...).detach()`; o unload fecha cliente HTTP e logger sem esperar essas threads. Não há drenagem/cancelamento demonstrado.
- **Consequência/condição/abrangência:** hot-unload durante POST pode acessar estado/logging do módulo descarregado, com risco de crash ou envio incompleto no mapa. Não foi reproduzido.
- **Correção proposta/arquivos:** gerenciar workers joinable com parada e deadline; separar estado de transporte do ciclo de vida; revisar callbacks/timers em `HuntHttpClient.cpp`, `HuntHooks.cpp` e `Main.cpp`.
- **Risco/efeitos/testes/reversão/confiança/situação:** shutdown lento/entrega interrompida; teste de unload com HTTP lento e falhas, execução instrumentada em servidor isolado; revert coordenado. Confiança **média-alta**; **aguardando aprovação**.

### AUD-0007 — resultado de evento não possui persistência local após retries

- **Componente/gravidade/natureza:** ArkEventHunt; **alto; risco potencial**.
- **Local:** `plugin/ArkEventHunt/src/HuntHooks.cpp:274-300,404` (`ReliablePostJson`).
- **Problema/evidência/causa:** após oito tentativas HTTP, o worker só registra erro; a própria mensagem diz que claim pode ficar `SPAWNED` e exige void/reenvio manual. Nenhuma outbox durável foi identificada nesse fluxo.
- **Consequência/condição/abrangência:** resultado do evento pode não chegar ao site em pane prolongada; prêmio/estado de equipe inconsistentes. Condição: falha HTTP após retries.
- **Correção proposta/arquivos:** outbox durável idempotente com ack/reconciliação entre plugin e API Web Store; revisar `HuntHooks.cpp`, `HuntHttpClient.cpp` e endpoints correspondentes.
- **Risco/efeitos/testes/reversão/confiança/situação:** reenvio duplicado se API não for idempotente; testes de 5xx/timeout/reboot e deduplicação; rollback de protocolo compatível. Confiança **alta** no risco; **aguardando aprovação**.

### AUD-0008 — StructureLimits ainda não fiscaliza limites

- **Componente/gravidade/natureza:** StructureLimits; **informativo; lacuna funcional documentada**, não defeito oculto.
- **Local:** `plugin/StructureLimits/README.md:1-42`, `src/Main.cpp:398-419`.
- **Problema/evidência/causa:** README e log declaram “observer hooks only; enforcement suspended”; faltam inventário autoritativo e integração MySQL completa. A presença da aba web não prova contagens publicadas.
- **Consequência/condição/abrangência:** se divulgado/instalado como limitador, nenhum teto é imposto; todos os mapas que dependam disso. Estado real instalado ND.
- **Correção proposta/arquivos:** tratar como projeto separado: validar hooks/SDK, inventário completo e sink por mapa antes de habilitar enforcement; `plugin/StructureLimits/src/`, schema e Web Store.
- **Risco/efeitos/testes/reversão/confiança/situação:** bloquear construções legítimas; testes com snap, S+, transferência, reinício, consumo de materiais e rollback fail-open; confiança **alta** quanto ao código local; **aguardando aprovação**.

### AUD-0009 — falhas documentadas em comandos ArkPlayer

- **Componente/gravidade/natureza:** ArkPlayer; **médio; hipótese operacional apoiada por documentação histórica**, não reproduzida agora.
- **Local:** `plugin/ArkPlayer/README.md:5-16`; comandos em `src/PlayerCommands.cpp` e dano em `src/PlayerDamage.cpp` ainda requerem revisão.
- **Problema/evidência/causa:** README relata que `/loot` confirma no chat mas não transfere itens (teste de 04/10/2026), e número de dano não aparece. Causa atual ND; versão implantada ND.
- **Consequência/condição/abrangência:** cobrança sem recuperação de loot e feedback visual ausente nos mapas que usam plugin.
- **Correção proposta/arquivos:** primeiro reproduzir com DLL/SDK/config atuais e traçar cobrança↔entrega/rollback; só então corrigir `PlayerCommands.cpp`/`PlayerDamage.cpp` e integrar teste.
- **Risco/efeitos/testes/reversão/confiança/situação:** possível duplicação de loot ou alteração de UI nativa; teste de inventário, saldo e widget em ASE isolado; revert da DLL; confiança **baixa-média** para estado atual; **aguardando aprovação**.

### AUD-0010 — level-up pode ser omitido quando GameMode não resolve

- **Componente/gravidade/natureza:** EngramLevel; **médio; risco potencial intencional**.
- **Local:** `plugin/EngramLevel/src/EngramHooks.cpp:174-199`, `Hook_UPrimalCharacterStatusComponent_ServerApplyLevelUp`.
- **Problema/evidência/causa:** com supressão habilitada e `ApplyCrashMask` falso, o hook retorna sem chamar o original para evitar crash conhecido. O trade-off está documentado, mas pode perder um level-up real em transição/estado excepcional.
- **Consequência/condição/abrangência:** progressão do jogador não aplicada quando GameMode indisponível; mapas com plugin ativo. Frequência ND.
- **Correção proposta/arquivos:** medir condição real, confirmar assinatura/semântica no SDK e definir recuperação segura da operação pendente; `EngramHooks.cpp`, eventuais testes/harness. Não chamar original cegamente.
- **Risco/efeitos/testes/reversão/confiança/situação:** mitigação errada pode reintroduzir crash ASE; testar inicialização, relog, mindwipe e GameMode nulo em servidor isolado; revert e flag segura; confiança **média**; **aguardando aprovação**.

## 4. Plano de correção proposto — não executar sem aprovação

1. **Bloqueio imediato de distribuição do estado local do desktop:** resolver AUD-0001 e AUD-0002 juntos; validar construção/shutdown e consolidar monitor. Antes de habilitar restart automático, integrar AUD-0003. O logger atual também merece revisão de tipos e redação de segredos (`process_start: float` recebe `.isoformat()` em `server_manager.py:100`; `config_snapshot` é escrito sem sanitização). Esses dois pontos são observações suplementares, não contabilizadas como ocorrências independentes porque o logger não é chamado hoje.
2. **Integridade de inventário/economia:** desenhar um protocolo de intenção, idempotência e reconciliação para AUD-0004/0005; não fazer “swap de ordem” isolado. Requer changes coordenadas plugin↔schema↔web e testes de interrupção.
3. **Ciclo de vida e entregas assíncronas:** AUD-0006 e AUD-0007, em conjunto, com fila durável, drenagem de workers e contrato de idempotência da API.
4. **Homologações independentes:** reproduzir AUD-0009/0010; AUD-0008 somente em projeto de implementação próprio após gate de validação ASE.
5. **Auditoria complementar antes de autorização da Fase 2:** revisar fonte de todos os módulos C++ e Python relevantes, migrações/queries, testes, config por mapa, SDK e plugins de terceiros, CI/build estático e logs de ambientes isolados. Qualquer descoberta nova recebe ID próprio, sem ampliar automaticamente correções.

## 5. Pendências de verificação e limite desta Fase 1

Este é um **relatório preliminar parcial**, não certificação integral. Nenhum plugin está “Validado”. A exigência de avaliar semanticamente todo módulo próprio e os demais componentes relevantes ainda não foi satisfeita pela varredura estática e pela revisão aprofundada dos fluxos prioritários; portanto **não é correto declarar a Fase 1 integralmente concluída nem pedir aprovação global para corrigir todo o ecossistema**. Faltam principalmente: revisão profunda dos demais módulos da Web Store/backend, bancos e schemas reais, builds isolados de sete plugins C++, testes de falha/concorrência, validação de todas as configs operacionais, binários de cada mapa, logs de crash e comportamento em jogo. A comparação fonte↔build↔deploy e a análise de plugins externos permanecem desconhecidas. A verificação do painel Problems não garante “zero erros” global. `plugin/arkshop_web/static/primal_fear_ficha.json` falhou no parser PowerShell, mas **passou** em `json.loads` de Python; não é achado de JSON inválido.

Nenhuma alteração de Fase 2 foi iniciada. Recomendação administrativa: avaliar os riscos críticos imediatamente, mas manter a separação formal entre diagnóstico complementar e implementação autorizada.

## 6. Complemento da auditoria — 11/12/2026

### 6.1. Matriz de cobertura efetiva

`Varredura` significa leitura integral automatizada para AST, JSON, Ruff ou padrões textuais; **não significa** revisão lógica linha a linha. `Fluxos lidos` identifica os pontos em que foi feita análise manual de sequência, pré-condições e comunicação. Todos os números C++ excluem SDK e headers de terceiros.

| Componente | Varredura integral automatizada | Fluxos lidos em profundidade | Verificação executada | Não acessível/não concluído |
|---|---|---|---|---|
| ArkEventHunt | 19 arquivos próprios, 3.771 linhas; timers, threads, HTTP, hooks, exceções | `Main`, `HuntHttpClient`, `HuntHooks`, `HuntLifecycle` e contratos web A/B | revisão estática; MSVC `/Zs` em todos os `.cpp`: sem erros | SDK runtime, unload real, falhas prolongadas; demais comandos/config/registry/world não revistos semanticamente por completo |
| ArkPlayer | 14 arquivos, 2.064 linhas | `Main`, `PlayerCommands` `/loot`, integração de pontos e README | revisão estática, assinatura SDK de transferência; MSVC `/Zs` em todos os `.cpp`: sem erros | inventários/bags reais, hooks de dano e demais comandos não exauridos |
| CustomDinoDeliver | 15 arquivos, 2.693 linhas | `Main`, `DinoHttpClient`, trechos de `DinoDeliver`, claim/release/ack na Web Store | revisão estática; MSVC `/Zs` em todos os `.cpp`: sem erros; teste Python bloqueado na coleta | spawn/cryopod real, ciclo de vida de controller, demais módulos não exauridos |
| CustomShop | 51 arquivos próprios, 16.155 linhas (exclui `sqlite3.h`, `mysql.h` e outras partes vendor) | `Main`, `HttpClient`, `ShopCloudInventory`, `ShopMarket`, `ShopVitrine` e contratos de claim | revisão estática; MSVC `/Zs` em todos os `.cpp`: sem erros; `VitrineMatchSelfTest` passou em `%TEMP%`; teste Python bloqueado | economia/entitlements/points/teams/cryo e demais módulos não exauridos; build completo isolado não executado |
| EngramLevel | 11 arquivos, 1.759 linhas | `Main`, `EngramHooks`, README | revisão estática; MSVC `/Zs` em todos os `.cpp`: sem erros | level-up/mindwipe real e demais rotinas de grant não exauridas |
| FazendaRecursos | 13 arquivos, 2.540 linhas | `FarmCommands`, `FarmSync`, README e SQL de resgate | revisão estática; MSVC `/Zs` em todos os `.cpp`: sem erros | MySQL real, configuração por mapa, entrega in-game; restante não exaurido |
| Moderation | 7 arquivos, 820 linhas | `Main`, `Transport`, README e rotas web | revisão estática; MSVC `/Zs` em todos os `.cpp`: sem erros | `Collection`, `ItemManager`, `ItemAttributes` não exauridos; homologação runtime |
| StructureLimits | 11 arquivos, 1.935 linhas | `Main`, README, núcleo/outbox/config por compilação | testes de núcleo **passaram**; DLL observacional compilou em `%TEMP%` | nenhum teste de enforcement (inexistente); runtime ASE e cobertura de atores |
| Permissions | um JSON local; binário/fonte não encontrados nesta árvore | relação de dependência de outros plugins | JSON válido | versão efetiva, implementação e configuração de todos os mapas |
| arkshop_web | 244 `.py` incluindo testes: AST completa, sintaxe válida; JSONs de plugin: 59/59 válidos; Ruff em fonte e testes | `app.py` (rotas/boot), `custom_dino_service/routes`, `market_listings/routes`, `event_hunt_service/routes`, `db_pool`, `pending_jobs`, `chat_arkland_service`, `player_monitoring_routes`, testes correlatos | 3 testes não coletaram por AUD-0011 | 116 módulos próprios de produção (~81.933 linhas conforme inventário inicial), templates/JS, migrações e operações reais não revistos semanticamente por completo |
| desktop `src/` e `tests/` | AST Python incluída no total de **761 arquivos**, zero erros de sintaxe | `server_manager`, monitor novo, loop de performance, SSH e fluxo de inicialização | Ruff/Problems; sem teste runtime do Server Manager | demais módulos de UI/serviços não exauridos |

**Ferramentas e isolamento.** `ast.parse` em 761 arquivos Python de `plugin/`, `src/` e `tests/`: **0 erros**. `json.loads` em 59 JSON sob `plugin/`: **0 erros**, incluindo o JSON grande que o PowerShell não conseguiu analisar. Ruff do `.venv`, com `--no-cache`: 5.233 diagnósticos na seleção configurada; 83 na seleção `E4,E7,E9,F,B`. Na seleção `B023,E9,F` houve somente **5 B023**, nenhum `F`/`E9`. Três B023 foram examinados: `asm_dashboard.py:633` vincula o servidor via argumento default, portanto falso positivo funcional; `perf_monitor_loop.py:148-150` chama `_classify` no mesmo ciclo, sem escape observado; `ssh_panel.py:554` captura senha/frase em lambda enviada a worker e pode ter late binding se novos resultados forem processados antes da execução — risco residual, fora dos achados principais. A seleção de Ruff também sinaliza diretiva `noqa` inválida em `idempotency_store.py:20`. Outros diagnósticos são majoritariamente manutenção/estilo; não foram individualmente adjudicados, logo o critério “zero erros” permanece pendente.

MSVC 18.6 foi encontrado pelo `vswhere` embora `cl` não estivesse no PATH comum. `plugin/StructureLimits/build_core_tests.bat` compila em `%TEMP%` e terminou com **“StructureLimits core tests passed”**. `build_plugin_probe.bat` compilou/linkou DLL de observação em `%TEMP%` com sucesso. Não instalou DLL nem habilitou enforcement. Executou-se também `cl /Zs` (análise sintática, sem objeto/link) em **todos os `.cpp` próprios** de ArkEventHunt, ArkPlayer, CustomDinoDeliver, CustomShop, EngramLevel, FazendaRecursos e Moderation: **nenhum erro de compilação sintática**; o `VitrineMatchSelfTest.cpp` foi compilado e executado em `%TEMP%` com exit code 0. Os scripts `build_cl.bat` escrevem em `obj/`, sobrescrevem `bin/*.dll`, copiam configs e, em alguns casos, executam sincronização de versão; por isso **não foram executados diretamente** sob a proibição de alterar código/config/artefatos operacionais. Builds completos com link de cada plugin, redirecionados a diretório isolado, ainda não foram preparados. Pyright/Mypy não estavam disponíveis; `problems` do VS Code não expôs diagnósticos C++/Python de todos os arquivos e, na última consulta, respondeu “No client available to run problems”.

`pytest` da Web Store foi chamado com bytecode e cache desabilitados, `--basetemp` em `%TEMP%`, banco de teste isolado e `ARKSHOP_SKIP_DB_BOOT=1`. Três suites (`test_custom_dino_service.py`, `test_market_claims.py`, `test_market_claim_expiry.py`) **falharam na coleta**, antes de executar qualquer teste, pelo import de AUD-0011. Após a tentativa, `git status` passou de 269 para 270 entradas apenas por causa deste relatório; não houve alteração operacional introduzida pelo teste.

### 6.2. Novas ocorrências

#### AUD-0011 — Web Store falha no import do serviço de chat local

- **Componente/gravidade/natureza:** Web Store/chat; **crítico; erro confirmado neste checkout local**.
- **Local:** `plugin/arkshop_web/chat_arkland_service.py:21,388,411`; `plugin/arkshop_web/player_monitoring_routes.py:19`; `plugin/arkshop_web/app.py:20121`.
- **Problema/evidência/causa:** `chat_arkland_service` importa `ingest_session_event` de `player_monitoring_routes`, onde a função não existe. O import é transitivo do `app.py` e abortou a coleta de três suites com `ImportError`. O arquivo de chat é não rastreado, portanto não é atribuível a release/autor anterior apenas pelo Git.
- **Consequência/condição/abrangência:** boot da Web Store e testes que importam `app` falham com o estado local atual; comércio, Dino Lab, chat, painel e endpoints potencialmente indisponíveis. Não comprova que o deploy atual contém o arquivo.
- **Correção proposta/arquivos:** revisar contrato e reutilizar API real de monitoramento ou implementar export compatível em `chat_arkland_service.py`/`player_monitoring_routes.py` e ajustar registro em `app.py`, preservando semântica de sessão canônica.
- **Risco/efeitos/testes/reversão/confiança/situação:** risco de duplicar presença entre mapas; testar import, suíte de chat e monitoramento, inicialização sem banco e integração com sessões reais; rollback do conjunto chat por versionamento. Confiança **alta** no checkout; **aguardando aprovação**.

#### AUD-0012 — resgate do Comércio prossegue sem reserva confirmada

- **Componente/gravidade/natureza:** CustomShop/Comércio; **crítico; erro confirmado na condição de resposta inválida, impacto in-game ainda não reproduzido**.
- **Local:** `plugin/CustomShop/src/ShopMarket.cpp:1091-1114,1189-1216` (`CmdResgatarMercado`); API `plugin/arkshop_web/market_routes.py:1664-1679`.
- **Problema/evidência/causa:** falha de parse do POST `/api/market/claims/claim` produz objeto JSON vazio, mas `claim_json.value("ok", true)` usa **true** como default. O código adiciona `claim_id` a `claimed_ids` e pode spawnar/adicionar cryopod mesmo sem reserva. Além disso, não valida que o array `claimed` retornado contém o ID pedido. Os POSTs `/delivered` são ignorados quanto ao sucesso.
- **Consequência/condição/abrangência:** resposta vazia/malformada, falha HTTP ou claim concorrente podem conceder item/dino com claim ainda pendente ou depois reembolsado; possível duplicação e divergência econômica entre mapas. O GET anterior fornece blob de claim `PENDENTE` sem reservar (`market_listings.py:1570-1603`).
- **Correção proposta/arquivos:** exigir `ok=true` e confirmação inequívoca do ID/reserva antes de qualquer entrega; tratar ack como operação recuperável/idempotente em `ShopMarket.cpp` e `market_listings.py`/rotas.
- **Risco/efeitos/testes/reversão/confiança/situação:** falha fechada pode atrasar entregas; testar timeout, JSON inválido, HTTP 5xx, claim vazio/concorrente, ack perdido e reembolso com dois mapas, em harness e ASE isolado; rollback de protocolo coordenado. Confiança **alta** no erro lógico; **aguardando aprovação**.

#### AUD-0013 — `/loot` admite bag sem prova de titularidade

- **Componente/gravidade/natureza:** ArkPlayer; **crítico; risco potencial de exploração**, condicionado ao comando habilitado e comportamento ASE.
- **Local:** `plugin/ArkPlayer/src/PlayerCommands.cpp:617-646`, `CmdLoot`.
- **Problema/evidência/causa:** após `owned = OwnsId(cache_id, ids)`, a condição aceita `death_class && (cache_id == 0 || at_feet)` mesmo quando `owned` é falso. `at_feet` equivale a **12 fundações**, não “bag própria”. Quando `cache_id == 0`, qualquer death cache da classe dentro do alcance geral também passa. Não há verificação adicional de proprietário antes de transferir.
- **Consequência/condição/abrangência:** jogador pode potencialmente recolher bag de outro jogador, com perda/roubo de inventário e impacto PvP/economia. A classe e os campos efetivos da bag precisam ser observados em ASE para provar explorabilidade.
- **Correção proposta/arquivos:** estabelecer identidade autoritativa de dono no SDK/runtime e recusar alvo ambíguo; `PlayerCommands.cpp`, configuração e testes. Não usar proximidade como autorização.
- **Risco/efeitos/testes/reversão/confiança/situação:** proteção mais estrita pode impedir recuperação legítima de bags sem ID; testar bags próprias/de terceiros, IDs nulos, cadáveres, múltiplos jogadores e mods em servidor isolado; rollback por flag e versão de DLL. Confiança **alta** no predicado, **média** na explorabilidade real; **aguardando aprovação**.

#### AUD-0014 — `/loot` destrói cache sem confirmar transferência

- **Componente/gravidade/natureza:** ArkPlayer; **alto; risco potencial**.
- **Local:** `plugin/ArkPlayer/src/PlayerCommands.cpp:568-572,682-706` (`PullInventory`, `CmdLoot`); assinatura SDK `plugin/CustomShop/ArkServerAPI/version/Core/Public/API/ARK/Actor.h:2695`.
- **Problema/evidência/causa:** `ServerTransferAllFromRemoteInventory_Implementation` retorna `void`; o wrapper também retorna `void`. O loop chama a transferência e logo depois `Destroy(true,false)` na bag selecionada, sem confirmar que inventário remoto ficou vazio ou que itens entraram no inventário do jogador. Cobrança de pontos ocorre antes.
- **Consequência/condição/abrangência:** falha/transferência parcial por inventário cheio, estado de jogo ou hook pode excluir bag e conteúdo restante; jogador e economia afetados. A ordem é confirmada, mas a falha concreta ainda não reproduzida.
- **Correção proposta/arquivos:** validar resultado por diff consistente de inventário sob regras ASE e só destruir após confirmação autoritativa, com compensação de cobrança; `PlayerCommands.cpp` e integração de pontos.
- **Risco/efeitos/testes/reversão/confiança/situação:** conferência errada pode duplicar itens; testes com inventário cheio, peso, itens equipados, stack e falha de transferência; rollback da DLL com inspeção das bags. Confiança **alta** no risco; **aguardando aprovação**.

#### AUD-0015 — Dino Lab reabre entrega possivelmente concluída

- **Componente/gravidade/natureza:** CustomDinoDeliver/Web Store; **alto; risco potencial**.
- **Local:** `plugin/arkshop_web/custom_dino_service.py:76-106,1246-1327`; `plugin/CustomDinoDeliver/src/DinoHttpClient.cpp:298-312,371-503`.
- **Problema/evidência/causa:** após cinco minutos em `ENTREGANDO`, a Web Store retorna pedido a `PENDENTE` automaticamente. O plugin primeiro cria/entrega o dino e só então POSTa `/delivered`; o callback não verifica status e não há recibo durável no plugin demonstrado. Crash, timeout ou ack perdido após spawn permitem novo claim. O teste existente confirma **reclaim** de status stale, mas não simula spawn seguido de ack perdido.
- **Consequência/condição/abrangência:** possível segundo dino após reconexão ou transferência de mapa; também possível registro de identidade divergente no bloqueio Dino Lab. Sem evidência de duplicação real.
- **Correção proposta/arquivos:** recibo idempotente baseado em order ID/identidade real, reconciliação de `ENTREGANDO` antes de reabrir, fencing por claim e mapa; `DinoHttpClient.cpp`, `custom_dino_service.py`, rotas/schema.
- **Risco/efeitos/testes/reversão/confiança/situação:** resgates podem ficar presos se recuperação for conservadora; testar crash em cada fronteira e retry multi-mapa com identidade do dino, além de reversão de migração/versão. Confiança **alta** no risco; **aguardando aprovação**.

#### AUD-0016 — callbacks temporizados capturam ponteiro bruto e sobrevivem ao unload

- **Componente/gravidade/natureza:** CustomDinoDeliver/CustomShop; **alto; risco potencial de use-after-free/crash**.
- **Local:** `plugin/CustomDinoDeliver/src/Main.cpp:21-27,52-56,100-115`; `plugin/CustomShop/src/Main.cpp:39-50,142-158,266-290`; SDK `plugin/CustomShop/ArkServerAPI/version/Core/Public/Timer.h:25-31,75-77`.
- **Problema/evidência/causa:** timers `DelayExecute` capturam `AShooterPlayerController*` e só verificam `nullptr`; saída do jogador não zera o endereço. Polls se reagendam recursivamente. Os `Plugin_Unload` desregistram hooks, mas não mostram cancelamento desses `DelayExecute`; a API visível não oferece token de cancelamento. Possível callback após unload ou após destruição do controller.
- **Consequência/condição/abrangência:** crash, acesso a objeto destruído, entregas ao jogador errado se endereço reutilizado, ou callbacks duplicados em hot reload; mapas com esses plugins. Não há reprodução nem prova de como o Timer ArkApi se comporta no unload.
- **Correção proposta/arquivos:** agendar por SteamID/weak handle resolvido no momento, flag de geração/ativo e drenagem ou mecanismo de cancelamento suportado pelo SDK; `Main.cpp` dos dois plugins e chamadas correlatas.
- **Risco/efeitos/testes/reversão/confiança/situação:** perder entrega após relog se resolução falhar; testar logout antes de 8 s, reload de plugin, restart e stress multiusuário em ASE isolado, com detector de acesso inválido; rollback de DLL. Confiança **média-alta**; **aguardando aprovação**.

#### AUD-0017 — upload do Comércio não usa journal durável antes da remoção

- **Componente/gravidade/natureza:** CustomShop/Comércio; **alto; risco potencial** distinto do upload da nuvem em AUD-0004.
- **Local:** `plugin/CustomShop/src/ShopMarket.cpp:880-941`, contraste com `src/ShopVitrine.cpp:1399-1525`.
- **Problema/evidência/causa:** `CmdConfirmar` remove cryopod e só então POSTa `/api/market/upload`. Em resposta inválida tenta recriar item a partir do blob; se o servidor cair entre remoção e commit web, não há journal local observado nesse fluxo. Se o web commitou e a resposta se perdeu, o restore pode coexistir com listing persistido. `ShopVitrine` possui journal, mas não é usado no envio do Comércio.
- **Consequência/condição/abrangência:** perda ou duplicação de cryopod/listing sob crash/timeout; vendedor, comprador e economia entre mapas. `upload_id` pode ajudar deduplicação no web, mas não resolve por si só o estado do inventário in-game.
- **Correção proposta/arquivos:** protocolo de intenção durável/ack/reconciliação antes de remover e antes de restaurar, integrado a `ShopMarket.cpp` e endpoint de upload/web DB; reutilização de journal só após verificar contrato.
- **Risco/efeitos/testes/reversão/confiança/situação:** rollback incorreto pode criar item duplicado; testar falha antes/depois do commit, crash e repetição do mesmo `upload_id` em ASE isolado; reversão de DLL/schema compatíveis. Confiança **alta** no risco; **aguardando aprovação**.

#### AUD-0018 — HTTP síncrono no fluxo de entrega pode bloquear tick do jogo

- **Componente/gravidade/natureza:** CustomDinoDeliver e CustomShop; **alto; risco potencial de desempenho/indisponibilidade**.
- **Local:** `plugin/CustomDinoDeliver/src/Main.cpp:12-27`, `src/DinoHttpClient.cpp:18-36,371-503`; `plugin/CustomShop/src/Main.cpp:36-50,58-95`, `src/HttpClient.cpp:338-368`.
- **Problema/evidência/causa:** callbacks do timer chamam `DeliverPending`, que executa WinHTTP síncrono de claim e depois release/delivered, com timeouts configurados de até 5/5/8/8 segundos por operação em Dino Lab. CustomShop reconhece em comentário que N× chamadas no mesmo callback bloqueavam a game thread e agora espaça os jogadores, mas cada chamada isolada continua síncrona. A execução efetiva do Timer na game thread deve ser confirmada no runtime ArkApi; o comentário e uso indicam esse risco.
- **Consequência/condição/abrangência:** API lenta pode causar hitch/HangWatcher, especialmente em poll de vários jogadores e ack/retry; múltiplos mapas podem amplificar carga.
- **Correção proposta/arquivos:** HTTP em worker com snapshot de dados somente, retorno ao game thread para tocar objetos ASE, limites de fila e cancelamento; módulos `Main`/`HttpClient` de ambos.
- **Risco/efeitos/testes/reversão/confiança/situação:** chamadas ASE fora da thread correta causariam crash; medir latência/tick com API lenta, múltiplos jogadores e stop/reload; rollout por flag e rollback de DLL. Confiança **média-alta**; **aguardando aprovação**.

#### AUD-0019 — migração SQL da Fazenda sem reversão ou gate de versão

- **Componente/gravidade/natureza:** FazendaRecursos/Web Store/banco; **médio; risco potencial de migração**, sem evidência de schema aplicado.
- **Local:** `plugin/arkshop_web/migrations/fazenda_mysql.sql:1-163`; `migrations/README.md:1-21`.
- **Problema/evidência/causa:** o SQL manual mistura `CREATE TABLE IF NOT EXISTS` com `ALTER TABLE` de chaves primárias, índices e colunas, sem versão/registro de migração e sem script de reversão. O README instrui aplicação direta via cliente MySQL. DDL pode deixar evolução parcial se uma etapa falhar; o estado real do banco não foi consultado.
- **Consequência/condição/abrangência:** numa execução interrompida ou em schema divergente, plugin e Web Store podem observar colunas/chaves incompatíveis; estoque e pedidos multi-mapa afetados. Não foi demonstrada falha em produção nem se a automigração web cobre todas essas etapas.
- **Correção proposta/arquivos:** inventariar schema real e execução histórica; versionar etapas com pré-checagens e migração compensatória, plano de backup/restauração e compatibilidade plugin↔web; revisar `fazenda_mysql.sql`, mecanismo de migração e documentação.
- **Risco/efeitos/testes/reversão/confiança/situação:** DDL em produção pode bloquear tabelas ou alterar unicidade; ensaiar em cópia anonimizada dos schemas existentes, falha após cada comando e rollback de dados/código; confiança **média**; **aguardando aprovação**.

#### AUD-0020 — chat importa catálogo de servidores inexistente

- **Componente/gravidade/natureza:** Web Store/chat; **alto; erro confirmado no código local**, distinto do import de AUD-0011.
- **Local:** `plugin/arkshop_web/chat_arkland_service.py:176-184,195-197,242,472,696`; `plugin/arkshop_web/map_members_service.py:1-70` e todo o módulo.
- **Problema/evidência/causa:** método `catalog()` executa `from map_members_service import server_identity_catalog`, mas o módulo não define nem reexporta esse nome. Busca de importação AST sobre 114 módulos web encontrou este candidato; leitura do módulo confirmou ausência. Ao contrário, os candidatos de `permission_db_sync.py` são reexports `*` de `src.permission_entitlements_sync` e foram descartados como falsos positivos.
- **Consequência/condição/abrangência:** uma vez resolvido AUD-0011, chamadas de rotas/métodos de chat que usam `catalog()` falham com `ImportError`, afetando resolução de mapas, anúncios e sessões. Não prova que o chat esteja implantado: seus arquivos são não rastreados.
- **Correção proposta/arquivos:** localizar o catálogo canônico de identidade de servidores existente e ajustar import/contrato ou implementar export compatível, em `chat_arkland_service.py` e serviço de origem, preservando mapeamento permanente de mapas.
- **Risco/efeitos/testes/reversão/confiança/situação:** mapeamento incorreto pode rotear mensagens ao mapa errado; testes de rotas chat, aliases/IDs e mudança de mapa; rollback conjunto chat por versionamento. Confiança **alta** no defeito local; **aguardando aprovação**.

#### AUD-0021 — compra publica pedido antes da confirmação do débito

- **Componente/gravidade/natureza:** Web Store/CustomShop/economia; **crítico; erro de ordem de transações confirmado no código, incidente real não verificado**.
- **Local:** `plugin/arkshop_web/app.py:8897-8942` (`_create_order`), `14155-14162,14260-14369` (`player_purchase`), `9555-9614,9641-9678` (`claim_pending_orders`).
- **Problema/evidência/causa:** `_create_order` grava e confirma pedido `PENDENTE` antes de `player_purchase` iniciar a transação separada de débito de pontos. `claim_pending_orders` seleciona pedidos pelo status `PENDENTE`, sem gate de pagamento. Teste isolado adicional com Flask test client e SQLite temporário: após `_create_order(..., points_spent=100)` sem débito, `POST /api/pending/claim` autenticado retornou **HTTP 200, ok=true, 1 pedido**. Entre os commits o plugin pode reservar/entregar sem débito; se o débito lançar exceção, o `except` de compra reverte só a segunda sessão e retorna 500, sem cancelar o pedido já persistido. O ramo de saldo insuficiente tenta cancelar o pedido, mas a janela de corrida já existiu.
- **Consequência/condição/abrangência:** entrega de item/licença sem cobrança, pedido pendente órfão após falha e inconsistência econômica entre mapas. Requer polling concorrente ou falha da segunda transação; não há prova de exploração/produção.
- **Correção proposta/arquivos:** reservar/debitar e tornar pedido elegível para entrega em transação única ou usar estado intermediário `AGUARDANDO_PAGAMENTO` invisível à fila, com idempotência de compra e reconciliação de órfãos; coordenar `app.py`, modelos/migração e consumidor CustomShop.
- **Risco/efeitos/testes/reversão/confiança/situação:** alterar o gate pode reter pedidos legítimos ou cobrar sem liberar entrega; testar falha após cada commit, corrida com poll em dois mapas, saldo concorrente, licença, replay de request e rollback compensatório em banco de teste; reversão por versão de schema/serviço/plugin com reconciliação dos pedidos intermediários. Confiança **alta** no defeito lógico; **aguardando aprovação**.

#### AUD-0022 — TTL de configuração do idempotency_store é ignorado

- **Componente/gravidade/natureza:** Web Store/idempotência; **baixo; defeito confirmado de contrato de API**, sem impacto atual comprovado no caller principal.
- **Local:** `plugin/arkshop_web/idempotency_store.py:12-20,35-39` (`configure`, `claim`).
- **Problema/evidência/causa:** `configure(db_path, ttl_sec=...)` aceita TTL, mas só atribui `_db_path`; `claim()` mantém default 3600 segundos. A linha `_DEFAULT_TTL_SEC  # noqa: referenced for callers via get_ttl` não aplica o argumento e gera aviso de diretiva `noqa` inválida. Teste isolado: `configure(..., ttl_sec=1)`, claim em t=1000, outro em t=1002 com default retornou **False**; `claim(..., ttl_sec=1)` retornou **True**. `app.py` usa TTL explícito, logo esse uso principal não depende do argumento ignorado.
- **Consequência/condição/abrangência:** outros consumidores que confiem em `configure(ttl_sec)` retêm chaves por tempo incorreto; não foi identificado consumidor atual afetado.
- **Correção proposta/arquivos:** definir armazenamento do TTL configurado e precedência clara com override por chamada em `idempotency_store.py`; documentar contrato.
- **Risco/efeitos/testes/reversão/confiança/situação:** reduzir TTL indevidamente abre replay; testes de TTL default, configurado, override, reinício e concorrência em SQLite temporário; reversão por versão anterior preservando banco/TTL. Confiança **alta**; **aguardando aprovação**.

#### AUD-0023 — idempotência de compra degrada para memória sem trava/durabilidade

- **Componente/gravidade/natureza:** Web Store/economia; **alto; risco potencial** sob indisponibilidade do SQLite local.
- **Local:** `plugin/arkshop_web/app.py:584-627` (`_check_idempotency`, `_release_idempotency_key`), `14189-14196` (`player_purchase`); `idempotency_store.py:35-68`.
- **Problema/evidência/causa:** quando o store persistente não configura ou `claim()` falha, `_check_idempotency` silencia a exceção e usa dict em memória sem lock, perdido ao reiniciar. Compra aceita chave opcional e `_create_order` gera UUID novo; replay após restart/erro do SQLite pode ser aceito como compra nova. Requisições simultâneas também podem observar estado não coordenado em múltiplos processos. O fallback foi visto no código; não houve simulação multiprocesso nem incidente real.
- **Consequência/condição/abrangência:** mesma intenção de compra pode gerar dois pedidos/cobranças ou duas entregas entre instâncias da Web Store; jogadores, economia e plugins em vários mapas.
- **Correção proposta/arquivos:** idempotência transacional no mesmo banco da compra, chave vinculada a jogador/ação e resultado durável; falha fechada ou fila de retry quando indisponível. Revisar `app.py`, `idempotency_store.py` e schema de pedidos.
- **Risco/efeitos/testes/reversão/confiança/situação:** falha fechada pode atrasar compras e colisão de chave pode bloquear pedidos distintos; testar SQLite indisponível, restart, concorrência multiprocesso e replay após perda de resposta, além de rollback compatível. Confiança **alta** no caminho de degradação, **média** na frequência operacional; **aguardando aprovação**.

#### AUD-0024 — callback SSH pode usar credenciais de outra iteração

- **Componente/gravidade/natureza:** desktop/SSH; **médio; risco potencial de concorrência**, originado em diagnóstico Ruff B023.
- **Local:** `src/pages/ssh_panel.py:532-554`, `process_results`.
- **Problema/evidência/causa:** dentro do `while` de resultados, `password` e `phrase` são atribuídos a partir de um resultado e capturados por referência em lambda entregue a `_worker`. Se outra iteração atribuir novos valores antes da execução do worker, a lambda pode usar credenciais diferentes; `selected["profile"]` também é lido tardiamente.
- **Consequência/condição/abrangência:** autenticação no host/perfil errado ou falha de conexão durante operações simultâneas de UI; não foi reproduzido com Tk real.
- **Correção proposta/arquivos:** congelar perfil e credenciais no callback no momento do agendamento, sem registrar segredos; `ssh_panel.py`.
- **Risco/efeitos/testes/reversão/confiança/situação:** capturar perfil obsoleto após mudança de seleção; testar duas inspeções na mesma rodada, worker atrasado e troca de perfil com serviço SSH simulado; reversão do callback. Confiança **média**; **aguardando aprovação**.

#### AUD-0025 — logger de recuperação falha com timestamp conforme a própria assinatura

- **Componente/gravidade/natureza:** desktop/monitoramento; **médio; erro confirmado mas caminho hoje não integrado** (derivado de AUD-0003).
- **Local:** `src/server_manager.py:87-105` e `src/monitoring/unified_health_monitor.py:118-138`, ambos `RecoveryAuditLogger.log_pre_action`.
- **Problema/evidência/causa:** parâmetro `process_start` é anotado `float | None`/`Optional[float]`, mas o código chama `.isoformat()` se não nulo. Teste isolado em `%TEMP%` passou `time.time()` e ambos os loggers lançaram `AttributeError: 'float' object has no attribute 'isoformat'` antes de registrar a ação.
- **Consequência/condição/abrangência:** se o logger for ligado ao restart sem revisão, a auditoria pré-ação falha e o restart pode ser impedido ou executado sem trilha, conforme o futuro caller; todos os mapas geridos.
- **Correção proposta/arquivos:** definir tipo temporal único e converter explicitamente epoch para datetime UTC, sem usar valor bruto como objeto datetime; consolidar implementações em `server_manager.py`/`unified_health_monitor.py`.
- **Risco/efeitos/testes/reversão/confiança/situação:** interpretar epoch em unidade/fuso errado; testar float, None, timestamp inválido, pré/pós ação e falha de disco; rollback do logger antes de habilitar automação. Confiança **alta**; **aguardando aprovação**.

#### AUD-0026 — snapshot de configuração do audit logger não redige segredos

- **Componente/gravidade/natureza:** desktop/segurança; **médio; risco potencial**, pois o logger ainda não possui caller ativo (AUD-0003).
- **Local:** `src/server_manager.py:96-109` e `src/monitoring/unified_health_monitor.py:127-147`, `RecoveryAuditLogger.log_pre_action`.
- **Problema/evidência/causa:** `config_snapshot` é incorporado integralmente ao JSON persistido sem filtro por campo. Teste isolado com chave sintética `rcon_password` em `%TEMP%` confirmou que um valor sentinela aparece em claro no arquivo; nenhuma credencial real foi usada ou exibida. Se futuro caller passar config operacional, poderá gravar senha RCON/token.
- **Consequência/condição/abrangência:** divulgação local de credenciais em trilha de restart, com possível acesso a todos os mapas/serviços que as compartilhem.
- **Correção proposta/arquivos:** allowlist de campos não sensíveis antes de gravar, armazenamento com ACL restrita e teste de redação; `server_manager.py`, `unified_health_monitor.py`, eventual config serializer.
- **Risco/efeitos/testes/reversão/confiança/situação:** redação excessiva reduz evidência operacional; testar campos sensíveis aninhados, RCON/API tokens, permissões de arquivo e falha de auditoria; rollback com remoção segura dos arquivos de teste e rotação de credenciais apenas se exposição real comprovada. Confiança **alta** no mecanismo, **sem evidência de exposição real**; **aguardando aprovação**.

#### AUD-0027 — pedido CustomShop pode ser reaberto após entrega sem ACK

- **Componente/gravidade/natureza:** CustomShop/Web Store/entregas; **alto; risco potencial de duplicação**, distinto do Dino Lab (AUD-0015).
- **Local:** `plugin/CustomShop/src/HttpClient.cpp:489-712` (`DeliverPending`, `HttpPostJsonRetry`); `plugin/arkshop_web/app.py:9401-9490` (`recover_stale_entregando_shop_orders`), `9555-9678` (`claim_pending_orders`), `9962-10063` (`mark_pending_delivered_batch`); `plugin/arkshop_web/pending_jobs.py:41-110`.
- **Problema/evidência/causa:** após conceder itens/licença, o plugin tenta confirmar `/api/pending/delivered` até três vezes. Se o ACK falha, ele apenas registra erro e não persiste recibo local. A Web Store reabre automaticamente pedidos `ENTREGANDO` vencidos para `PENDENTE` (scheduler ou fallback no próximo claim), e o plugin pode reclamá-los novamente. O código já reconhece “items may already be in inventory — avoid blind REENVIAR”, mas o reprocessamento automático não observa inventário real.
- **Consequência/condição/abrangência:** dupla entrega de itens, kits, dinos, comandos ou licenças após falha de rede/DB/serviço no intervalo pós-entrega, com impacto em pontos/economia e vários mapas. Não há reprodução ASE de duplicação nem confirmação de deploy.
- **Correção proposta/arquivos:** recibo durável e idempotente por pedido/ação, reconciliação in-game/DB antes de reabrir e fencing por tentativa; coordenar `HttpClient.cpp`, `app.py`, `pending_jobs.py`, tabelas `orders`/`order_attempts` e consumidores de licença.
- **Risco/efeitos/testes/reversão/confiança/situação:** recuperação conservadora pode deixar pedidos presos; testar perda de ACK após item, kit, dino e licença, restart plugin/web, dois mapas e repetição concorrente; plano de reversão de protocolo/DB com fila de exceções para revisão manual. Confiança **alta** no risco lógico; **aguardando aprovação**.

### 6.3. Histórico, contratos e priorização consolidada

`git blame` localiza o predicado de `/loot` em commit `2f3bcf798` (04/10/2026), o agendamento do Dino Lab em `eae962430` (06/07/2026) e a lógica de claim do Comércio em `11ce5be14` (25/06/2026). Isso fornece cronologia de linhas, **não comprova autoria intelectual de agente nem regressão operacional**. Os imports do chat e monitor são alterações locais não rastreadas; o `git diff` mostra a integração do monitor em `src/server_manager.py`, mas não houve deploy verificado. O commit `efbc090c` adicionou Moderation e integrações web; nenhum achado foi atribuído a ele sem comparação funcional pré/pós. A presença de checkpoints de “Agent host session” em `git log --all` não autoriza responsabilizar um agente por qualquer defeito.

Complemento histórico Fase 1.3: o commit de `_create_order` que confirma `PENDENTE` é `f00a694eb` (07/06/2026); `player_purchase` chama essa função antes do débito desde `48f25a5d7` (17/06/2026), e o filtro de claim por `PENDENTE` foi introduzido em `2c00baa23` (20/06/2026). O recover de `ENTREGANDO` para `PENDENTE` é `12d3deef2` (19/07/2026), e o log/retry pós-ACK no plugin aparece em `2ce995ff3` (04/08/2026). Essa cronologia afasta a hipótese de que AUD-0021/0027 tenham sido necessariamente criados nas alterações **locais recentes**, mas não estabelece quando o efeito apareceu ou quem decidiu a arquitetura.

As seis DLLs locais ArkEventHunt, ArkPlayer, CustomDinoDeliver, CustomShop, EngramLevel e FazendaRecursos têm SHA-256 idêntico às cópias em `build/moderation-prod-src/plugin/*/bin/`; isto apenas identifica uma **cópia de build local**, não o que os servidores carregaram. A árvore `dist/release-worktree-v1.11.*` contém DLLs de tamanhos diferentes/mais antigas. Moderation não tinha cópia correspondente naquele snapshot; StructureLimits não possui DLL em `plugin/StructureLimits/bin/`. A comparação com DLLs de cada mapa segue pendente.

No host desta sessão, a consulta local a `Win32_Process` não retornou `ShooterGameServer.exe` e os caminhos de exemplo `C:\ARK\...\ArkApi\Plugins` e `D:\ARK\...\ArkApi\Plugins` não existiam. Isso não prova ausência dos servidores do cluster; apenas explica por que não foi possível inspecionar binários em execução a partir deste checkout.

**Contratos críticos cruzados:** CustomShop↔market claim exige resposta `ok` e `claimed` efetivo; ShopMarket não valida ambos (AUD-0012). CustomDinoDeliver↔Web Store usa status `PENDENTE → ENTREGANDO → ENTREGUE`, com reclaim automático sem evidência in-game (AUD-0015). ArkEventHunt↔API tem chave/idempotência no backend, mas o plugin não persiste o resultado até confirmação (AUD-0007); a idempotência do backend reduz repetição de crédito, não substitui entrega eventual. Fazenda e nuvem acoplam inventário ASE e transações MySQL sem commit atômico (AUD-0004/0005/0017). Permissions é dependência externa sem fonte local, e flags por mapa/deploy real são desconhecidos.

**Ordem proposta, sem execução:** (1) corrigir bloqueios de boot locais AUD-0001/0002/0011 somente após aprovação; (2) fechar resgate sem reserva AUD-0012 e autorização do `/loot` AUD-0013 antes de expor comandos; (3) desenhar protocolo de durabilidade/reconciliação coordenado para AUD-0004/0005/0007/0015/0017; (4) proteger ciclo de vida e tick AUD-0006/0016/0018; (5) validar AUD-0003/0009/0010 e seguir projeto planejado AUD-0008 em gate separado. Tudo requer testes ASE isolados antes de produção e rollback por versão/config/schema.

**Estado da Fase 1 após este complemento:** ainda **incompleta**. O trabalho avançou de amostragem para varredura integral automatizada e validação isolada do núcleo StructureLimits, mas a revisão semântica integral da Web Store, dos módulos C++ restantes, do banco aplicado e do cluster operacional continua pendente. Não há autorização implícita para corrigir qualquer achado.

## 7. Fase 1.3 — reavaliação, builds completos e contratos

### 7.1. Reavaliação individual de AUD-0001 a AUD-0020

Todos os achados mantêm sua natureza e gravidade anteriores; a evidência adicional abaixo **não significa correção**. O registro completo (causa, impacto, testes, reversão) está nas seções 3 e 6.2.

| ID | Caminho/funções reavaliados | Resultado e condição exata | Efeito derivado/coordenação |
|---|---|---|---|
| AUD-0001 | `ServerManager.__init__` → import `UnifiedHealthMonitor` | Reproduzido em processo com `start_background_workers=False` e APPDATA em `%TEMP%`: `ImportError`. | Bloqueia manager local; corrigir junto a 0002/0003/0025/0026. |
| AUD-0002 | mesmo construtor → `self.config_manager` | Com classe monitor substituída **somente em memória de teste**, reproduzido `AttributeError`; defeito fica mascarado por 0001. | Evitar integrar monitor com config inexistente; testar todos os caminhos de boot. |
| AUD-0003 | `RecoveryCircuitBreaker`, `RecoveryAuditLogger` e fluxo de restart | Objetos instanciados sem call sites de `can_restart`, `record` ou `log_pre_action`; não há proteção efetiva demonstrada. | 0025/0026 impedem integração ingênua; abrangência todos os mapas geridos. |
| AUD-0004 | `ShopCloudInventory::Upload` → remoção → transação MySQL → restore | Ordem confirmada; nenhum teste de crash in-game, logo perda/duplicação continua risco, não incidente. | Banco cloud, cliente e mapas compartilhados; protocolo durável, não simples inversão. |
| AUD-0005 | `CmdRedeem` → `GiveFarmStack` → `CompleteRedemptionStack` | Ordem confirmada; entrega pode ocorrer antes do commit de estoque. | Tabelas `farm_redemptions`, `farm_redemption_deliveries`, `farm_player_resources`; recibo idempotente multi-mapa. |
| AUD-0006 | `PostJsonDetached`, `ReliablePostJson`, `Plugin_Unload`, `HttpClient::Shutdown` | `DoRequest` e shutdown compartilham mutex para sessão HTTP, mas threads destacadas não são drenadas antes de DLL/logger sair. | Refinamento: não alegar corrida no handle enquanto mutex protege; risco de vida da thread/DLL permanece. |
| AUD-0007 | `ReliablePostJson` → 8 retries → log; endpoint web de complete/fail | Persistência local de resultado não observada; backend possui chaves de idempotência para pontuação, mas isto não garante entrega eventual do evento. | Coordenar plugin e API; falha de rede prolongada pode deixar claim `SPAWNED`. |
| AUD-0008 | `StructureLimits::Plugin_Init`, hooks observacionais, README | Core tests e build observacional passaram em `%TEMP%`; enforcement permanece ausente **por design**. | Projeto planejado separado; não classificar como defeito nem instalar como limitador. |
| AUD-0009 | README ArkPlayer e `CmdLoot` | Falha histórica de `/loot` não reproduzida; inspeção do comando descobriu 0013/0014, distintos. Dano visual segue ND. | Validar comportamento real com bag própria, outra bag e saldo. |
| AUD-0010 | hook `ServerApplyLevelUp` → `ApplyCrashMask` → original | Se não há GameMode, omite original intencionalmente para evitar crash conhecido; frequência real ND. | Alteração sem SDK/ASE isolado pode reintroduzir crash; manter distinção entre trade-off e defeito. |
| AUD-0011 | `app.py` → `chat_arkland_routes` → `chat_arkland_service` → `ingest_session_event` | 3 suites falharam na coleta por `ImportError`; função ausente no módulo importado. | Boot web local bloqueado; 0020 é segundo import incompatível que surgiria depois. |
| AUD-0012 | `CmdResgatarMercado` → POST claim → JSON parse/default `ok=true` → entrega | Falha de reserva vazia/malformada permite prosseguir; endpoint web só reserva com status `PENDENTE` e retorna `claimed`. | Coordenação CustomShop+Web Store; testar ack perdido/refund entre mapas. |
| AUD-0013 | `CmdLoot` → `OwnsId` → `death_class && (cache_id==0 || at_feet)` | Predicado permite alvo sem dono provado; alcance de proximidade 12 fundações. Explorabilidade ASE ND. | Segurança de inventário; não tratar distância como autorização. |
| AUD-0014 | `PullInventory` → SDK `ServerTransferAll...` (void) → `Destroy` | Sem confirmação de transferência antes de destruir cache. | Possível perda/cobrança sem item, especialmente inventário cheio; testes in-game indispensáveis. |
| AUD-0015 | `claim_custom_dino_orders` → recover stale → `DeliverPending` → ack | Teste SQL isolado: primeiro claim 1, após envelhecer 10 min, segundo claim 1, `retry_count=1`. **Não** testou spawn real. | Reprocessamento provado, duplicação de dino apenas potencial; coordenar web/plugin e identidade por mapa. |
| AUD-0016 | `Main.cpp` dos dois plugins → Timer `DelayExecute` com ponteiro bruto | SDK local expõe DelayExecute sem token de cancelamento visível; callbacks recursivos/ponteiros seguem ativos por prazo. | UAF/hot reload apenas potencial; confirmar semântica real do ArkApi. |
| AUD-0017 | `ShopMarket::CmdConfirmar` versus journal `ShopVitrine` | Comércio remove cryopod antes do POST e não usa journal desse outro fluxo; resposta perdida após commit é caso crítico. | Protocolar upload com intenção e reconciliação de inventário/web. |
| AUD-0018 | timer → `DeliverPending` → WinHTTP síncrono/retries | Timeouts 5/5/8/8 s em Dino Lab; CustomShop espaça chamadas mas não as torna assíncronas. Tick real/HangWatcher ND. | Worker só pode tocar ArkApi após retorno seguro à thread do jogo. |
| AUD-0019 | `fazenda_mysql.sql` e README de migração manual | DDL sem gate de versão/reversão; schema real e histórico de execução não acessíveis. | Backup/ensaio de migração em cópia, compatibilidade plugin/web por versão. |
| AUD-0020 | `ChatArklandService.catalog` → `server_identity_catalog` | Import ausente confirmado por AST e leitura do módulo, mas método não é executado enquanto 0011 bloqueia import inicial. | Segundo bloqueio para chat/mapeamento permanente de servidores. |

### 7.2. Builds e testes de Fase 1.3

- **Builds completos isolados:** MSVC 18.6, headers/`ArkApi.lib` do SDK local e libs MariaDB locais; comando `cl /LD /MT /O2 /W3 /std:c++20 /EHsc /d2FH4-` com fontes de `plugin/<nome>/src/*.cpp`, includes/defines equivalentes aos scripts e `/link` com `ArkApi.lib`, `winhttp.lib` e bibliotecas específicas. Diretório corrente/saída em `%TEMP%/arkland-audit-link-<nome>`; `VitrineMatchSelfTest.cpp` excluído da DLL (já foi executado separadamente). **ArkEventHunt, ArkPlayer, CustomDinoDeliver, CustomShop, EngramLevel, FazendaRecursos e Moderation compilaram e linkaram: exit 0.** Saídas temporárias: 879.616, 740.352, 853.504, 1.828.352, 670.720, 970.752 e 700.416 bytes, respectivamente. SHA-256 dessas DLLs difere das cópias `plugin/*/bin`; comando/flags/tempo de build não são idênticos ao release, portanto o hash diferente **não prova** divergência entre fonte e implantação. Nenhum script que sobrescreve `bin/` foi executado.
- **StructureLimits:** testes do núcleo e link observacional em `%TEMP%` haviam passado na fase anterior; `/Zs` dos sete plugins já havia passado. Não repetidos desnecessariamente nesta etapa. Nenhuma DLL temporária foi instalada.
- **Python independente:** `PYTHONDONTWRITEBYTECODE=1`, `ARKSHOP_SKIP_DB_BOOT=1`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, `pytest plugin/arkshop_web/tests/test_db_pool.py -q -p no:cacheprovider --basetemp %TEMP%/...`: **5 passed**. Os três arquivos de teste de marketplace/Dino Lab tentados anteriormente permanecem bloqueados na coleta por AUD-0011; não foram chamados “passados”.
- **Contratos simulados sem dados reais:** SQLite `:memory:` com `custom_dino_service.claim_custom_dino_orders` reproduziu reclaim de pedido stale (AUD-0015). `idempotency_store.configure(ttl_sec=1)` em SQLite sob `TemporaryDirectory`, com relógio simulado, reproduziu AUD-0022. `ServerManager(start_background_workers=False)` e loggers com APPDATA/arquivo em `%TEMP%` reproduziram AUD-0001/0002/0025/0026. Esses testes não avaliam ASE nem transações reais MySQL.
- **Alternativa não destrutiva para o bloqueio AUD-0011/0020:** em processo de teste isolado, os dois exports ausentes foram substituídos **somente em `sys.modules`**, em memória (`ingest_session_event` e `server_identity_catalog`), com `ARKSHOP_DATA_DIR`/banco/`basetemp` temporários; `app` importou. Os três arquivos `test_custom_dino_service.py`, `test_market_claims.py` e `test_market_claim_expiry.py` então executaram: **33 passed, 248 warnings** (principalmente `DeprecationWarning` de datetime/sqlite). Isso valida funções independentes de Dino Lab/claims sob shims; **não valida boot/chat reais**, nem corrige AUD-0011/0020. A primeira tentativa dessa alternativa apontou `--basetemp` para diretório pai inexistente (`D:/Temp`) e teve 33 erros de setup puramente ambientais; o caminho foi corrigido para `tempfile.gettempdir()` antes da execução bem-sucedida.
- **Fase 1.3 adicional com os mesmos shims/isolamento:** `pytest` nos cinco arquivos `test_order_cancel_policy.py`, `test_mp_reconcile.py`, `test_mp_webhook_signature.py`, `test_pix_payments.py`, `test_pending_delivery_optimizations.py`: **61 passed, 20 warnings**. `test_seasonland_delivery_reliability.py`: **13 passed, 19 warnings**. São validações Python de regras e recuperação em SQLite temporário, não de plugin ASE nem do boot sem shims. O caso de AUD-0027 continua risco de duplicação porque os testes de stale reabrem estado, sem observar inventário in-game após ACK perdido.
- **Teste isolado de AUD-0021:** com `app` importado sob shims e banco SQLite em arquivo temporário, `_create_order(..., points_spent=100)` retornou sem erro e consulta separada encontrou `status=PENDENTE` antes de qualquer débito; comando terminou exit 0 depois de `engine.dispose()`. A primeira tentativa observou o mesmo estado, mas terminou exit 1 ao limpar arquivo SQLite ainda aberto no Windows; tentativa subsequente com `sqlite:///:memory:` falhou antes do teste porque `_configure_database` passa kwargs de pool não aceitos por `SingletonThreadPool`. A execução final com arquivo temporário e descarte explícito do engine foi válida. Esse teste prova a janela de publicação do pedido, não uma entrega gratuita real.
- **Contrato HTTP de AUD-0021:** no mesmo isolamento (imports ausentes substituídos só em memória, `app._ARKSHOP_API_KEY` sintética e SQLite temporário), depois de `_create_order` sem débito, `Flask.test_client().post('/api/pending/claim', ...)` retornou **HTTP 200, `ok=true`, `items` com 1 pedido** (exit 0). Confirma que a fila pode reivindicar pedido ainda não cobrado; não executa o plugin ASE nem entrega no inventário.
- **Bloqueios explícitos:** Web Store `app.py` não inicializa **sem shims** neste checkout pelo import AUD-0011; testes de rotas/autenticação/pagamento de ponta a ponta não foram executados. Sem servidor ASE, banco real, RCON/Steam/Discord de teste ou DLL instalada, não há teste de hooks, logout, duplicação de item/dino, transferência multi-mapa nem carga/tick. A ferramenta Problems retornou “No client available”; Ruff foi o equivalente estático disponível.
- **Diagnostics VS Code, estado variável:** uma consulta posterior a `problems()` para os dois relatórios retornou “No errors found”; consulta global posterior também retornou “No errors found”, enquanto no início `problems()` listara diagnósticos no monitor e em outro momento respondera “No client available”. Isso mostra variação de provedor/indexação, não eliminação dos 5.233 avisos Ruff nem prova de “zero problemas” no workspace.

### 7.3. Triagem dos 5.233 diagnósticos Ruff

O JSON do Ruff foi processado integralmente, sem `--fix` e sem cache, para `src/`, `plugin/arkshop_web/` e `tests/`. **Zero ocorrências `F` e `E9`**, mas isso não garante correção de imports em runtime (AUD-0011/0020 são exemplos). Os maiores grupos são `BLE001` 1.259, `S110` 485 (frequentemente sobrepõe `BLE001` na mesma exceção), `UP006` 590, `UP045` 560, `UP037` 540, `I001` 553, `UP017` 292, `UP035` 259 e `RUF100` 105. A maior parte de `UP*`/`I001` é modernização/estilo; `BLE001`/`S110` requerem revisão por fluxo porque alguns catches são degradação intencional e outros ocultam falha de persistência/observabilidade. Não se converte contagem bruta em número de defeitos.

Na seleção `E4,E7,E9,F,B`, houve 83 diagnósticos: `E402` 20 (imports tardios, frequentemente por setup de path); `B007` 19 (variável de loop não usada); `B905` 16 (zip sem `strict`); `B023` 5; `B009` 5; `B904` 5; `E741` 4; `B010` 3; `B011` 2; `B018` 2; `B025` 1; `B008` 1. Os cinco B023 foram inspecionados: `asm_dashboard.py:633` vincula `srv` por argumento default (falso positivo funcional), `perf_monitor_loop.py:148/150` chama o closure no mesmo ciclo (sem late binding observado), `ssh_panel.py:554` permanece risco AUD-0024. `PLR0124` em `dino_levels.py:82` é verificação intencional de NaN (`raw != raw`), falso positivo. `RUF012` em `logging_setup.py:147` identifica estado de classe compartilhado intencional; vários outros são testes. `B025` em `db_local_server.py:502` é `except Exception` duplicado/inacessível, manutenção, não prova falha operacional. A diretiva `# noqa: referenced...` em `idempotency_store.py:20` é inválida e o código tem bug real AUD-0022. **Triagem individual de cada uma das 5.233 localizações não foi feita**; a categorização por código abrange todas e aponta os casos com risco funcional revisados.

### 7.4. Matriz de dependências e impactos

| Componente | Dependência/contrato verificado | Dados compartilhados | Propagação entre mapas e coordenação de correção |
|---|---|---|---|
| ArkPlayer | ArkApi; Permissions obrigatório; `CustomShop_*Points` opcional; `/loot` e demais comandos | saldo `players`, inventário/bags ASE | AUD-0013/0014 afetam qualquer mapa com comando habilitado; não alterar cobrança sem contrato Points/rollback. |
| CustomShop | Web Store: `/api/pending/{claim,delivered,release}`, `/api/market/...`, chat/equipes/tribos; MySQL; Permissions; Discord link para nuvem | `players`, `transactions`, `orders` via web, `player_cloud_*`, `player_entitlements`, `tribe_*`, `cross_server_chat*` | Itens, pontos e identidade compartilhados; AUD-0004/0012/0017/0018/0021/0027 exigem plugin+web+schema; rollout unilateral pode duplicar entrega. |
| CustomDinoDeliver | Web Store: `/api/pending/custom-dino/{claim,delivered,release}`, `X-API-Key`; ArkApi | `orders` `custom_dino`, `dino_records`/identidade | AUD-0015/0016/0018; vários processos podem reivindicar após timeout; fencing por mapa/claim e recibo precisam de ambos lados. |
| ArkEventHunt | Web Store `/api/event-hunt/a/claims/*`, `/api/event-hunt/b/instances/*`, `/api/teams/plugin/membership/*`; Permissions | claims, instances, scores, ledger de equipe | AUD-0006/0007; backend idempotente não substitui outbox do plugin; replay e unload coordenados. |
| FazendaRecursos | MySQL direto; config `Database` no CustomShop; Web Store/tabelas `farm_*` | `farm_player_resources`, `farm_uploaded_resources`, `farm_redemptions`, `farm_redemption_deliveries`, `farm_*configs` | AUD-0005/0019; estoque por `share_key`, entrega em mapas distintos; migration/schema e protocolo de recibo coordenados. |
| Moderation | Web Store `/api/plugin/moderation/{collections,item-reports,deliveries,ack}`; ArkApi | relatórios, regras por mapa, notificações | Chave API/ServerId e deploy por mapa; painel e plugin precisam concordar em estados e regras. |
| EngramLevel | ArkApi e GameMode ASE; configuração local | engramas/jogador no mundo | AUD-0010; restauração de flag/mindwipe deve ser testada em cada mapa e versão ASE. |
| StructureLimits | ArkApi; Web Store read-only; SQL proposto sem sink ativo | `structure_limits_*` planejadas, snapshots/outbox locais | AUD-0008 é desenvolvimento incompleto por escolha segura; não habilitar enforcement unilateralmente. |
| Permissions | Plugin de terceiros sem fonte/binário nesta árvore; API por grupos usada por ArkPlayer/CustomShop e admin de eventos | banco `ark_permission` documentado | Sem versão/config dos mapas não há garantia de contrato; atualização do terceiro pode invalidar permissões e cobranças. |
| Web Store | Steam OpenID/session, MercadoPago, MySQL/SQLite, Discord, RCON/agente, todos os plugins | `orders`, `players`, mercado, equipe, fazenda, moderação, sessões | AUD-0011/0020 bloqueiam boot/chat local; AUD-0021/0023 afetam compras cluster-wide; deploy web incompatível com DLLs antigas é risco crítico. |
| Desktop Server Manager | Config, BattleMetrics, RCON, A2S, monitor novo | estado local e trilha de restart | AUD-0001/0002/0003/0025/0026; reinícios afetam múltiplos mapas; não integrar guard/audit parcialmente. |

**Próxima ordem técnica antes da Fase 2:** (a) fechar boot/contratos locais 0001/0002/0011/0020; (b) eliminar janela compra↔debito↔fila 0021 e fail-open 0012, garantindo compatibilidade DLL/web; (c) autorização de bag 0013/0014; (d) desenhar protocolo durável conjunto para 0004/0005/0007/0015/0017/0023/0027; (e) ciclo de vida e desempenho 0006/0016/0018; (f) observabilidade/restart 0003/0025/0026; (g) demais validações 0009/0010/0019 e projeto planejado 0008. Nenhuma dessas propostas é autorização de implementação.

### 7.5. Limites remanescentes e integridade

Foram cobertos **todos os `.cpp` próprios por compilação+link isolados** e os Python indicados por AST/Ruff, mas isso não constitui revisão semântica completa dos ~16 mil LOC C++ CustomShop nem ~82 mil LOC de produção Web Store. Os módulos extensos de economia, marketplace, Discord, chat, moderação, conteúdo e UI foram mapeados por imports, endpoints, tabelas e padrões, com leitura profunda concentrada nas fronteiras que transferem valor/controle; não se pode declarar todos livres de defeitos adicionais. Permissions não possui fonte/binário local. Não há banco aplicado, servidores ASE, logs ou DLLs efetivamente carregadas neste host para comparação operacional. Portanto a administração dispõe de base para **autorizar correções específicas**, mas **a Fase 1 não pode ser certificada como auditoria integral do cluster** sem acesso read-only a esses recursos e sem testes em ambiente ASE isolado.

Estado Git antes dos builds: **241 arquivos rastreados modificados e 29 entradas não rastreadas**, sendo uma delas este relatório criado na auditoria anterior. Os builds/testes desta etapa escreveram apenas em `%TEMP%` e não alteraram fontes, configs, bancos reais ou DLLs existentes. Não houve deploy, migração, restart ou correção operacional.
