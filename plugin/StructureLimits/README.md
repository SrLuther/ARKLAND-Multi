# ARKLAND Structure Limits

## Preparação — 0.9.12-dev: tribos offline

A DLL passa a supervisionar `ARKLAND-OwnerIndexer.exe` em worker separado. Ao detectar índice ausente, fontes alteradas ou novos arquivos, o auxiliar reconstrói as atribuições com o parser ASE empacotado, cópias estáveis e hashes conferidos. O ID interno de cada tribo precisa corresponder ao nome do arquivo; perfil solo exige ausência explícita de tribo e não pode contradizer os membros das tribos. Nome e ID são publicados mesmo sem jogadores conectados.

O pacote deve incluir **DLL + PluginInfo + auxiliar**, preservando a configuração. O índice padrão é `offline-owners.json` na mesma pasta do plugin; quando a configuração não informa caminho, esse padrão é usado. Um índice existente pode indicar o diretório de save da mesma instância; sem ele, a descoberta exige uma única pasta candidata. Arquivos não são analisados na thread do jogo, nem o índice concede autoridade para ativar limites. Falha de leitura, identidade ou processo mantém o proprietário como não resolvido e publica o diagnóstico de atualização automática. Atribuição automática ainda depende de validação em jogo após aplicar esta versão.

## Evolução — 0.9.11-dev (release 1.12.44, 29/11/2026)

LEE personalizado por blueprint: o painel aceita uma quantidade inteira de vagas extras, inclusive zero. Campo vazio usa `ceil(LEG × ExtraPercentage / 100)` (25% por padrão). Exemplo: LEG 5 e LEE 5 permitem dez estruturas com licença; sem licença o teto permanece cinco. O percentual global/LPE e outras classes permanecem independentes. Salvar e recarregar preserva o modo automático ou personalizado. A DLL precisa suportar `specific_extra_override`; o instalador 1.12.44 distribui os componentes compatíveis. Publicar o instalador não instala automaticamente a DLL no 05; aplicação e teste em jogo permanecem separados.

JSON por estrutura: `{"Blueprint":"/Game/.../Auto.Auto","LEG":5,"LEE":5,"Name":"AutoCrafter"}`. Remova `LEE` ou use null para voltar ao automático. Alterar LEG não recalcula um LEE personalizado; no modo automático, o valor acompanha LEG e percentual.

## Evolução atual — 0.9.10-dev (28/11/2026)

Avisos automáticos de preparação não repetem a cada rearme; mensagens de recusa respeitam 2 segundos por jogador/estrutura. O veto continua sendo aplicado em todas as tentativas.

Licença temporária de homologação via RCON, com jogadores conectados:

```text
StructureLimits.License grant <SteamID64> 30
StructureLimits.License expire <SteamID64>
```

Requer fiscalização configurada ativa ou preparada. Duração de 1 a 60 minutos (padrão 30), somente em memória, sem cobrança ou persistência comercial. A licença preparada só entra em uso após comprovação de retenção. Para LEG 5 e percentual 25%, a capacidade é 5 + ceil(1,25) = 7; o 8º posicionamento deve ser recusado. A expiração preserva estruturas existentes e recusa novas colocações acima da capacidade primária. Trocar a DLL elimina licenças temporárias.

## Evolução atual — 0.9.9-dev (28/11/2026)

O administrador pode preparar fiscalização contínua de um LEG por classe com `StructureLimits.Enforcement prepare <SteamID64 de comprovação> <blueprint de ator configurado>`. Exige inventário certificado nesta execução. Quando o participante estiver na cota e tiver o item no inventário, a primeira tentativa é recusada e sua retenção conferida; sucesso ativa automaticamente o LEG configurado para **todos os jogadores daquela classe**, preservando as construções existentes. `/limites` e o status diferenciam preparação, fiscalização ativa e suspensão. Essa ativação é desta execução: recarga de configuração a preserva, mas reinício/troca de DLL exige nova certificação e comprovação. Não habilita licença comercial nem representa homologação de LPE/LEE.

Na 0.9.15-dev, a atualização observacional de proprietários avança em até 64 passos/500 µs por ciclo, compartilhando o alvo de 2 ms da leitura de atores. `owner_refresh` informa progresso/reinícios; `work_timings` mede tempos reais, inclusive construção de status e atualizações síncronas exigidas pela fiscalização. Uma operação individual não pode ser interrompida; construção/publicação completa ainda é medida fora desse orçamento. Status periódico não dispara conferência integral do registro. Para capturar um checkpoint de auditoria, solicite `StructureLimits.Status` e capture a publicação recém-atualizada: diagnóstico válido exige revisão idêntica e até cinco segundos entre conferência/publicação. A fiscalização nunca usa esse diagnóstico em cache como autorização.

O `Name` cadastrado em cada limite específico acompanha o arquivo nativo e a recarga. `/limites` mostra esse nome em uma linha por estrutura, usando o nome descritivo observado no jogo quando não há nome cadastrado; não mostra caminhos completos de blueprint ao jogador.

**Validação em 29/11/2026, 0.9.13-dev:** LEE do AutoCrafter e LPE no piloto isolado passaram pelos ensaios solo documentados em [HOMOLOGACAO_2026-11-27.md](HOMOLOGACAO_2026-11-27.md). A fiscalização geral, outros jogadores/classes e licenças comerciais persistentes continuam pendentes. Os perfis `global-extra` e `specific-extra` preparam uma rodada com e sem licença, capacidade extra esgotada, vencimento e renovação. Cada perfil usa uma vaga primária e percentual temporário de 1%, somente para o participante/blueprint escolhidos. A configuração oficial não muda. O administrador usa `StructureLimits.Quota license grant` para dez minutos temporários, `expire` para expirar essa licença isolada e `renew` para exercitar a renovação acumulada de 30 dias. Nenhum comando cobra pontos nem concede licença comercial. Parar/desconectar destrói o núcleo temporário.

A Minha Área passa a ter configuração administrativa de preço da licença de 30 dias, LPG, percentual extra e LEG/LEE por ator, com busca das estruturas efetivamente observadas. Alterações são preparadas por servidor; gravar também o arquivo do plugin é uma opção explícita com backup e verificação de revisão. Salvar não recarrega o plugin nem ativa bloqueios. A contratação permanece indisponível durante a homologação e até existir sincronização persistente de licenças com o jogo.

### Rodada humana pendente — reunir antes de outra atualização

O painel administrativo oferece **Recarregar plugin via RCON** por servidor, usando `StructureLimits.Reload` sem descarregar a DLL e sem exigir servidor vazio. O comando lê e valida o arquivo em worker, aplica LPG/percentual/LEG no tick e publica o resultado por request_id; identidade, caminhos e hooks não são alterados por essa operação. Inventário, licenças do núcleo e certificado são preservados; eventual piloto temporário é encerrado, e colocações em andamento adiam a aplicação por até cinco segundos. Transporte inconclusivo não é repetido automaticamente. A busca por SteamID resolve a tribo pelo jogador conectado, por perfil ASE e lista de membros estáveis no save, ou pelo último vínculo sincronizado do mesmo servidor; exibe nome/ID da tribo e suas estruturas sem transformar filiação em autoria individual.

1. Após certificar a nova execução, provar o veto/retenção para a fundação escolhida nessa carga, com criativo desligado e inventário estável.
2. Cota primária global e específica: permitir uma vaga, recusar a tentativa seguinte sem consumir item, remover a peça permitida e reutilizar a vaga. Encerrar e limpar as peças novas entre os perfis.
3. `global-extra`: ocupar a vaga primária, recusar acesso ao extra sem licença, conceder a licença temporária e verificar LPE compartilhado até seu teto.
4. `specific-extra`: repetir a autorização e o teto de LEE; o perfil fornece folga global suficiente para isolar o limite específico.
5. Expirar a licença temporária com espaço livre no extra e verificar a recusa de nova colocação. As construções existentes devem permanecer. Renovar e conferir restauração da autorização e soma de 30 dias na segunda renovação.
6. Remover somente as peças de teste, conferir retorno ao inventário original e executar `StructureLimits.Quota stop`. Registrar resultados separadamente para primário, LPE, LEE, retenção, expiração e renovação; compilar ou salvar configurações na página não homologa esses casos.

### Inventário certificado — 0.9.5-dev

**Estado do piloto 05 após a retomada:** a versão otimizada passou pela auditoria independente (234/234 construções, zero divergências) e o servidor aceitou o certificado da execução atual. A leitura confirmou `certified_current` e `complete_inventory=true`; bloqueio geral continua desligado. A rodada humana de cota global/específica ainda precisa ocorrer, após comprovar retenção do blueprint nesta carga. Evidências e sequência operacional em [HOMOLOGACAO_2026-11-27.md](HOMOLOGACAO_2026-11-27.md).

A auditoria distingue atores com **propriedade comprovadamente ausente** de atores cuja propriedade é incerta. Os neutros permanecem identificados no relatório; nomes de dono, referências a jogador/dino domesticado, colocação observada por jogador ou divergência entre save e runtime impedem essa classificação. Um ator neutro que ganhar dono provoca suspensão e nova reconciliação. Não há filtro manual por nomes de classes.

O censo é conferido com o save e um SHA-256 canônico de ID/classe/ator/propriedade/XYZ, separado da revisão de metadados do journal. `--certificate-output <arquivo-novo.json>` só produz certificado após auditoria elegível. A submissão por `StructureLimits.Certify <JSON compacto>` ocorre no canal RCON autenticado do administrador; não é um endpoint de jogador. A aceitação confere escopo/digest atuais e registra a proveniência no journal, sem I/O de arquivo no callback.

As referências fracas são criadas no censo, em `BeginPlay` e na colocação concluída; nenhum ponteiro cru é enviado a workers. Cada decisão do piloto verifica os atores vivos contra o inventário do núcleo, com orçamento de cinco milissegundos e suspensão se não puder completar. Alterações nas coleções gerais de atores continuam diagnosticadas. Para a nova cobertura, a admissão exige a comparação independente completa do save mais o registro de ciclo de vida reconciliado; a estabilidade das coleções sozinha não certifica nada.

### Ciclo de teste de cota

Depois de certificar o inventário e comprovar retenção do item nesta carga, o RCON administrativo aceita `StructureLimits.Quota start <SteamID64> <blueprint de ator> global` ou `specific`. O primeiro modo define LPG temporário como a contagem atual do participante mais uma vaga; o segundo deixa folga global e uma vaga no LEG escolhido. Extras são zero nesses perfis de teste. `configured` usa os limites configurados no núcleo isolado. Nenhum modo modifica a configuração oficial, o banco ou estruturas existentes.

O teste é: uma colocação permitida, outra recusada com item retido, remoção da peça permitida e nova colocação permitida. A participação é restrita ao jogador e blueprint escolhidos; uma colocação externa não reconciliada suspende o piloto. `StructureLimits.Quota stop`, desconexão, limpeza do mundo, erro de identidade/journal ou timeout de reserva encerram a sessão. Ao iniciar/recarregar, certificado, provas e piloto ficam inativos. Esta etapa não habilita fiscalização geral.

### Transporte administrativo do certificado

O certificado completo é preservado como JSON de auditoria. No 05, esse objeto extenso encerrou a conexão RCON; o envelope posicional menor chegou ao handler. [rcon_admin.ps1](tools/rcon_admin.ps1) envia os mesmos 15 campos numa ordem fixa, abaixo de um orçamento conservador de 480 bytes, e o plugin reconstitui o objeto antes das mesmas validações. O limite é uma proteção do auxiliar, não uma afirmação do tamanho máximo de todos os servidores ARK. Não envie senha por argumento nem remova hashes ou escopo para reduzir a mensagem.

```powershell
.\tools\rcon_admin.ps1 -InstancePath 'E:\Mapas\05' -CertificateFile '<certificado-completo.json>'
.\tools\rcon_admin.ps1 -InstancePath 'E:\Mapas\05' -Command 'StructureLimits.Status'
```

Exija resposta explícita de aceitação e `inventory_certificate_state=certified_current`. Certificar inventário não habilita fiscalização geral nem substitui a prova de retenção do blueprint escolhido na execução atual.

## Reconciliação — 0.9.4-dev

Reconciliação do censo por identidade completa e execução: `run_id`, `inventory_revision` e `reconciliation` no RCON/arquivo observado. A última varredura é comparada ao ledger por ID, classe, nome, propriedade e XYZ; alterações após a varredura, ausência de estruturas, conflitos e atribuições sem prova ficam explícitos. Coleções alteradas durante scan não contam como estabilidade. `live_checkpoint_consistent` é somente uma condição local: exige ainda auditoria independente do save e não habilita limites.

O auditor informa `activation_blockers`, `run_scoped_checkpoint` e agrupamento dos atores não classificados, com a evidência de cada ator preservada. Capturas anteriores sem identificador de execução não são certificadas retroativamente. A nova versão também consulta proveniência do ator e o tipo que o item consumido constrói, sem criar itens/carregar assets nem descartar automaticamente classes desconhecidas. A comparação atual encontrou as 234 construções do censo no save, sem divergências; 49 paredes de horda e duas barragens permanecem em investigação. Build/implantação em [HOMOLOGACAO_2026-11-27.md](HOMOLOGACAO_2026-11-27.md).

Depois da conclusão de `SaveWorld`, [capture_checkpoint.ps1](tools/capture_checkpoint.ps1) recebe `-NativeStateFile`, `-SaveFile`, `-OutputDirectory` (novo e fora do Saved vivo) e `-ExpectedInstance`. Ele confere SHA-256/tamanho/timestamp da origem e da cópia, exige run/revisão estáveis antes/depois e `journal_state_revision_match=true`. Grava `world.ark`, `live.json` e `manifest.json` privados para a auditoria, sem enviar comandos ao jogo. Requer o runtime 0.9.4 e recusa revisões incoerentes ou estados antigos; capturas sem manifesto final após erro não são verificadas.

## Piloto de posicionamento — 0.9.3-dev

Integra a decisão de colocação ao núcleo (reservar, confirmar/cancelar e suspender em falha) e fornece o primeiro veto controlado. Com `PlacementPilotEnabled=true`, o administrador usa `StructureLimits.Pilot <SteamID64 conectado> next` pelo RCON. O piloto recusa **uma única tentativa final que o jogo permitiria**, apenas desse jogador, e expira em 120 segundos. É possível trocar `next` por um blueprint exato. `StructureLimits.Pilot cancel` cancela uma tentativa ainda armada.

Antes de armar, desligue o modo criativo e deixe a estrutura escolhida no inventário. O item deve estar pronto antes de executar o comando, sem craftar, receber ou transferir itens durante a medição. Depois, faça uma única tentativa em um local permitido pelo jogo e aguarde dois segundos sem mover/craftar o item nem tentar novamente. `StructureLimits.Status` apresenta `placement.pilot_state`, `item_before`, `item_after` e `placement_callbacks_after_veto`. `item_preserved` só significa que aquele blueprint preservou a quantidade nessa tentativa e não gerou callback de colocação; não certifica todos os mods. `inventory_changed_before_hook` invalida a prova e preserva o retorno original do jogo. Não são alterados, repostos ou retirados itens pelo plugin.

O opt-in é falso no exemplo. Nenhum piloto é armado ao iniciar/recarregar o plugin. A contagem básica já validada não precisa ser repetida. As fundações Tek vanilla e metálica S+ foram homologadas no 05: **uma recusa de cada classe, quantidade agregada preservada (19/19 e 11/11, respectivamente) e zero callbacks de colocação após cada veto**, com confirmação do administrador e RCON `item_preserved`. A evidência não é transferida automaticamente entre classes ou execuções. O bloqueio geral continua dependendo de inventário completo e validação do caminho de colocação; os indicadores globais continuam falsos.

## Histórico — 0.9.2-dev (27/11/2026)

Atribuição offline por índice de fatos exportado de cópias estáveis de tribos/perfis com o parser fixado. Um worker lê o índice e verifica os hashes dos arquivos reais na instância; não existe I/O de perfil, SQL ou rede no callback do jogo. Fontes alteradas deixam de autorizar essa atribuição. Dados nativos têm prioridade, e cada estrutura informa `owner_source`.

No 05 vazio, as 231 estruturas foram atribuídas às duas tribos corretas (227 e 4), preservando todos os IDs. Não foi necessário repetir o teste de colocar/remover estruturas. Fiscalização e inventário completo permanecem desligados. O caminho solo tem testes locais, mas não foi homologado com jogador solo no piloto. Evidências e atualização do índice em [HOMOLOGACAO_2026-11-27.md](HOMOLOGACAO_2026-11-27.md).

## Histórico — evolução 0.9-dev (26/11/2026)

A build piloto do 05 agora exporta identidade dos atores, proveniência das observações, catálogo de classes do SDK e evidências dos atores excluídos por identidade/propriedade ausente. A última varredura concluída fica separada da varredura corrente e registra mutações de coleções e conflitos.

A ferramenta [save_audit.py](tools/save_audit.py) compara uma cópia estável do save com esse censo. No piloto, as 231 estruturas observadas corresponderam ao save em nome, classe, proprietário e XYZ, com diferença zero. A auditoria também identificou 221 atores de origem no mapa, sem dono jogador, e manteve 32 atores dinâmicos como classificação pendente. O resultado global não foi promovido a inventário completo: `complete_inventory=false`, `enforcement=false`.

Foram aprovados 24 casos C++ e 14 testes do comparador. A versão foi carregada somente no 05, preservando os processos de jogo. Evidências, limitações e procedimento em [IMPLANTACAO_0.9.md](IMPLANTACAO_0.9.md). O teste em jogo seguinte é conferir estabilidade da contagem ao mudar de região.

## Histórico — evolução 0.8-dev (26/11/2026)

O runtime agora mantém inventário observado por StructureID, com consulta `/limites`, confirmação de colocação pelo retorno bem-sucedido de `FinalStructurePlacement`, remoção idempotente pelo ciclo `Destroyed` durante servidor pronto e coordenadas XYZ/latitude/longitude usando a conversão do SDK para o mapa atual.

`LiveInventoryEnabled` é opt-in e desativado no modelo. A varredura incremental cobre PersistentLevel, demais níveis residentes e LocalStasisActors, deduplicando IDs. Ela respeita orçamento de 2 ms/512 entradas por tick. Ausência em uma varredura não remove um registro. Supply crates e previews são excluídos. Atribuição de tribo usa a associação comprovada de controladores conectados; jogador solo requer SteamID associado ao PlayerDataID. Atores ainda sem identidade atribuível permanecem no inventário técnico, sem serem atribuídos arbitrariamente a jogadores.

`observed-inventory.json` é um estado derivado e explicitamente parcial, gravado atomicamente por worker. Eventos confirmados ficam na outbox durável; não são apagados por idade. A fila é limitada e sinaliza falha ao saturar. Serialização do inventário completo e disco ficam no worker; callbacks nunca esperam rede/SQL. O estado observado anterior não é restaurado como verdade após reinício.

`StructureLimits.Status` no RCON informa saúde do worker, contagens, scans, conflitos e estado de fiscalização. `/limites` apresenta contagem observada, LPG/LEG e aviso de inventário em validação. Não exibe LPE/LEE no jogo.

**Ainda não aplica bloqueios.** A cobertura de estruturas descarregadas/save, o veto antes do consumo de materiais e as regras de propriedade/transferência precisam ser comprovados. Uma destruição não informa automaticamente a causa: pickup, demolição, dano e decaimento compartilham a liberação do ID observado, sem inventar a origem. Encerramento/carregamento são ignorados enquanto o servidor não está pronto. Falhas de disco não produzem garantias de recuperação de eventos que ainda estavam somente em memória.

Compilação: os scripts aceitam `STRUCTURELIMITS_SDK_ROOT` para reaproveitar um SDK existente. Somente este plugin é compilado. A instalação piloto continua restrita ao servidor 05; seções abaixo registram as etapas anteriores e suas limitações históricas.

Plugin em desenvolvimento para ARK: Survival Evolved / ArkServerAPI. Este diretório contém núcleo C++ independente do jogo, parser/validador JSON, persistência local, outbox durável, testes locais, schema versionado e build observacional. **Ainda não é um plugin funcional de limites**: a build 0.2-dev foi carregada no servidor de teste 05 (ARK 361.7 / ArkServerAPI 3.56) e registrou uma verificação final permitida para uma fundação de madeira do Structures Plus. A build local 0.4-dev inicializa o núcleo, abre a outbox, carrega snapshots somente como candidatos não validados e instala hooks observacionais por opt-in; também exclui callbacks lifecycle de atores derivados da classe-base de supply crate. A versão 0.4-dev não foi carregada em servidor. Continua sem bloquear construção, sem fazer inventário completo do mundo, sem integração MySQL e sem prova de consumo de materiais.

## Regras já representadas no núcleo

- LPG e LEG primários; LPE e LEE calculados com `ceil(limite primário × ExtraPercentage / 100)`.
- Licença individual de 30 dias, com renovação acumulada. A licença somente autoriza consumir extra compartilhado.
- Contabilização separada por tribo; jogador sem tribo usa uma chave individual SteamID.
- Reservas atômicas de vaga para que tentativas concorrentes não ultrapassem o limite em memória.
- Fusão validada exclusivamente contra o teto global combinado; licenças e limites específicos não participam.
- Fiscalização suspensa até receber inventário completo, validado e correspondente ao mapa e pasta da instância.
- A ativação também exige evidência interna explícita de que o hook de colocação foi validado; não existe opção JSON para forçar essa condição.
- Parser de configuração que exige parâmetros válidos e rejeita limites específicos duplicados.
- Outbox local por arquivo, com ID idempotente, escrita temporária seguida de flush e publicação atômica no Windows. A remoção do evento só ocorre por chamada explícita de confirmação.
- Snapshot local versionado, com CRC32, limite de tamanho, escrita e troca atômicas; o carregamento retorna apenas um candidato e nunca marca o inventário como completo/validado.
- Worker genérico de sincronização da outbox fora da thread do jogo, com retry, confirmação somente depois do sink e sem descarte de evento em erro; o sink deve impor timeout e idempotência.
- `/limites` tem um formatador de dados para exibir LPG e LEG primários e encaminhar LPE/LEE ao site; o comando do jogo ainda não está conectado.

## Integração local com a web

A Minha Área ganhou a aba **Limites** e o endpoint autenticado somente de leitura `/api/player/structure-limits`. Ele está preparado para apresentar configuração por mapa, LPG/LPE, LEG/LEE, estado do inventário, licença e eventos com retenção de 30 dias. Até existir um vínculo seguro com a identidade atual da tribo, a API retorna contagens e eventos somente do owner solo cujo SteamID corresponde à sessão autenticada; dados de tribo não são inferidos de cache antigo. Se as tabelas não estiverem instaladas, a página informa que a integração está pendente. O sink da outbox, a migração autorizada, o vínculo instância↔servidor e a sincronização de dados ainda não existem; por isso a interface não significa que os servidores já estejam publicando contagens.

## Segurança e limites atuais

O núcleo não identifica por conta própria quais atores do mundo são estruturas válidas, não faz inventário Ark, não atribui autoria a estruturas antigas, não observa transferência de propriedade, não valida o timing do hook de construção e não consulta licenças remotas. A fiscalização permanece fail-open enquanto não há snapshot validado. O probe registra retorno do `IsAllowedToBuild` somente em verificações finais, depois de chamar a implementação original; esse retorno não prova que a estrutura foi colocada nem que materiais foram consumidos. O callback `Destroyed` é uma pista de ciclo de vida, não prova pickup ou demolição; a build 0.2-dev só registra candidatos com metadados de dono/tribo. `BeginPlay` é opt-in separado porque dispara também durante carregamento e pode gerar alto volume. Supply crates derivados da classe-base do SDK são excluídos dos logs lifecycle na 0.4-dev; outros falsos positivos continuam possíveis. A integração histórica 0.2-dev com o servidor de teste 05 não equivale à validação da nova build. O schema SQL não foi aplicado.

O arquivo `configs/config.json.example` é um exemplo deliberadamente desabilitado, com `LPG=0`; não é uma configuração operacional. O parser rejeita chaves JSON duplicadas para impedir que edições ambíguas sejam aceitas com o último valor silenciosamente prevalecendo. `ObservationProbeEnabled` e `LifecycleObservationEnabled` são opções diagnósticas distintas e desativadas por padrão. `LifecycleObservationEnabled` observa o callback `Destroyed` apenas quando encontra metadados de propriedade/tribo; `LifecycleBeginPlayObservationEnabled` controla separadamente o callback ruidoso de carregamento e também fica desativado. Configuração habilitada requer caminhos absolutos para `LocalSnapshotFile` e `LocalOutboxDirectory`. `migrations/001_structure_limits.sql` é somente um artefato versionado para futura revisão/autorização.

`build_plugin_probe.bat` compila a DLL 0.4-dev com todos os componentes de núcleo e persistência local. A DLL permanece diagnóstica: ao iniciar, registra identidade/capacidades e estado do snapshot/outbox, mas não considera snapshot anterior como inventário atual e não ativa fiscalização. Não instalar essa build como limitador de estruturas.

## Testes do núcleo

Com Visual Studio C++ instalado:

```powershell
plugin\StructureLimits\build_core_tests.bat
```

`build_core_tests.bat` descobre o Visual Studio, compila em `%TEMP%` e executa os testes standalone do núcleo. `CMakeLists.txt` oferece também targets de biblioteca e CTest quando CMake estiver disponível. `build_plugin_probe.bat` somente compila/linka em `%TEMP%` a DLL de observação; esse artefato não é copiado ao servidor nem é DLL de enforcement. A versão 0.4-dev ainda precisa ser validada em ambiente isolado compatível com a versão exata do ARK/ArkServerAPI antes de qualquer uso.

## Avanço para ARKLAND Multi v1.12.25

Em 25/11/2026, a build observacional 0.6-dev foi instalada somente no servidor de teste 05 e carregou após a reinicialização do processo. O log confirmou inicialização e manteve enforcement suspenso/fail-open; o servidor e os demais mapas não tiveram alterações nesta etapa. O probe agora inclui `blueprint_key` na verificação final para orientar a validação em jogo. A instalação ainda não comprova o resultado de novas construções, remoções, consumo de materiais, inventário completo, integração MySQL ou aplicação de limites.

A identidade de blueprint é normalizada de forma central antes da comparação de limites específicos: aceita caminhos `Blueprint'...'` e nomes completos de classe ArkApi, remove wrappers/prefixos UObject, `Default__` e o sufixo `_C`, e normaliza caixa e separadores. Colisões depois da normalização são rejeitadas. Isso reduz divergências de formatação entre a classe observada e o blueprint configurado; não converte uma enumeração parcial em inventário completo nem habilita enforcement.

## Próxima etapa local — 0.7-dev

`ResidentInventoryProbeEnabled` é uma opção diagnóstica desativada por padrão. Com opt-in, uma chamada no timer do ArkServerAPI espera o mundo e um jogador conectado, percorre uma vez os atores de todas as `UWorld.Levels` carregadas e registra métricas de estruturas e qualidade dos IDs/metadados. Supply crates derivados da classe-base conhecida são excluídos e o mesmo ponteiro de ator não é contado duas vezes. A varredura é explicitamente parcial: não lê stasis nem registros diretamente dos saves, não prova atribuição de tribo e não cria `WorldSnapshot` validado. Portanto, não autoriza limites nem altera contagens. O propósito é medir cobertura no ambiente de teste e descobrir o próximo bloqueio para o inventário autoritativo.
