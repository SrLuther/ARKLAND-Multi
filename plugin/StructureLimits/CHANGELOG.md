# Changelog — ARKLAND Structure Limits

## [0.9.21-dev] — 2026-12-21

- Versão própria para o binário rastreado: `0.9.20-dev` identificava pelo menos
  três binários distintos (changelog citava SHA `23B84642...`, a DLL rastreada
  tinha `a9cf897e...`). Sem mudança de código ou de regras de negócio; apenas
  recompilação serial completa (`build_cl.bat` via `run_plugin_build.ps1`, exit 0,
  indexador regenerado com PyInstaller 6.20.0 em venv isolada via
  `OWNER_INDEXER_PYTHON`) e nova identificação. Binários rastreados (fase 2b):
  `StructureLimits.dll` 1.311.744 bytes, SHA-256
  `e4d3839a789993179b16c02b805454f4c6f5d1472bc2568eeb3515910f957eda`;
  `ARKLAND-OwnerIndexer.exe` 8.637.751 bytes, SHA-256
  `e50e02aac98efec8253f1d74388157772d1a86c7ac49f1593d67227c4f9d29e4`.
  A DLL não é reproduzível bit a bit (timestamp do PE): qualquer recompilação
  muda o hash e exige novo registro. Testes: `build_core_tests.bat` exit 0 e
  `plugin/StructureLimits/tests` 45 passed (executor oficial, isolamento válido).
- `build_core_tests.bat` corrigido (executável de teste não era encontrado com
  `NoDefaultCurrentDirectoryInExePath`); testes de núcleo reexecutados: exit 0.
- Pendente: recertificação do inventário do mapa 05 (exige janela autorizada e
  jogo, PLG-18); teste em runtime da 0.9.21-dev.

## Alterações locais — 2026-12-14

- Base 0.9.20-dev integrada ao checkout principal para registrar `/limites`
  somente com inventário ao vivo habilitado. O modo observacional aceita LPG
  não configurado e informa isso no chat em vez de exibir um teto fictício.
- Pilotos e fiscalização geral continuam exigindo limites válidos; ativação
  geral permanece desligada por padrão e requer certificação/licenças próprias.
- `/limites` passa a mostrar LPE/LEE como capacidade total licenciada nos modos
  de fiscalização ativa e piloto com licença de teste; sem licença continua
  explícito que só valem os limites primários. As regras de cota não mudaram.
- Suíte standalone do núcleo aprovada; DLL de validação compilada serialmente
  pelo runner com exit code 0 (1.311.744 bytes, SHA-256
  `23B8464240D9E7E605EB9C3F1C8C26AD8000BAFD3E0B2D5EDFF5DBB0B58B0D93`). A
  configuração de exemplo continua desabilitada; artefato ficou em `%TEMP%`.
- Build/instalação/runtime nos mapas permanecem pendentes; nenhum servidor ou
  arquivo local de configuração foi alterado.

## Resiliência do outbox — 2026-12-14

- A leitura agora impõe limites por evento, por lote carregado e de enumeração,
  valida IDs no disco e evita alocar memória sem controle para arquivos
  corrompidos ou volumes extremos.

## Teste de regressão do outbox — 2026-12-14

- Teste de regressão confirma rejeição de eventos maiores que 4 MiB tanto na
  entrada quanto na leitura do outbox.

## [0.9.20-dev] — 04/12/2026

- Lançamento comercial autorizado na WebStore 1.12.50: licença única por SteamID, validade global de 30 dias nos cinco mapas. Pendências da distribuição/ativação viraram informações por servidor e não bloqueiam a venda global; política administrativa, preço e persistência financeira continuam obrigatórios. Confirmados em produção `sale_available=true` e botão habilitado, sem compra pelo agente. Pacote do gerenciador 1.12.50 inclui a mesma DLL e OwnerIndexer 1.0.1.

- Distribuição avançou para os mapas 01 e 03, ambos vazios nas duas conferências antes de cada troca. DLL idêntica à do 05 (SHA256 `EA44BCBBEC9DF96DFF2086DF6BFA4C64CFDACA18AB3BDDEF8263ED4EBE28EBE0`), OwnerIndexer 1.0.1, licença persistente com política explícita `confirmed_until_expiry` e modo contínuo solicitado; runtime e journal saudáveis. Processos dos cinco jogos preservados, limites e percentual 75% preservados. Certificação dos inventários atuais de 01/03 ainda pendente; 02/04 não alterados porque ocupados. Primeira tentativa de 01 foi revertida por política de licença ausente; a tentativa corrigida passou.

- Aplicado somente no 05 vazio, sem reiniciar processos nem alterar a configuração durante a troca. WebStore 1.12.49 publicado por SSH. Auditoria da execução `10EDCD14-A43F-443B-8023-955AFD2FCF6F`: 263/263 estruturas, nenhuma divergência; certificado aceito, fiscalização contínua e projeção persistente saudáveis. Os nove AutoCrafters foram preservados após o vencimento da concessão de teste às 19h29min17s.
- Ensaio pós-expiração concluído no 05: LEG de AutoCrafter temporariamente 9, percentual 75% preservado, total 16, isolando licença de capacidade. Evento da execução atual `-4` recusou por `Active license required for extra capacity`; evento `-5` confirmou 13/13 itens, zero callbacks e retenção aprovada. **LEG original 5 restaurado no arquivo e runtime via Reload**; nove estruturas preservadas, fiscalização contínua/certificado/sincronização saudáveis, zero reservas pendentes. Baseline privado em `.local/teleport-0.9.20/expiry-test-baseline.json`. Nenhuma nova licença concedida. Esse ensaio não conclui a homologação dos demais mapas nem todos os cenários comerciais.
- Consulta de teleporte recusou jogador desconectado e não encontrou destino confirmado ao redor da cama com jogador conectado; nenhum comando foi fornecido e nenhum jogador foi movido. Homologação positiva da geometria permanece pendente e foi adiada para priorizar o plugin de limites.

- Consulta somente de leitura `StructureLimits.TeleportSpot <SteamID64> <structure_id>`: usa o ator atual e a colisão do personagem conectado a pé; busca até 24 pontos a 2–5 metros, confere piso sob cinco pontos e rejeita sobreposição. Não move personagens, não altera colisão e não usa coordenadas enviadas pelo navegador. Limites de tempo e frequência evitam varreduras ilimitadas.
- WebStore 1.12.49 deixa de copiar a origem da estrutura. A resposta precisa corresponder ao mapa, execução, estrutura e administrador, ser recente e conter a confirmação nativa. Sem suporte, sem jogador conectado ou sem destino válido, nenhum comando é fornecido. A verificação é pontual; não garante que o local continue livre ou que falhas de câmera do cliente não ocorram.
- Compilação e validação de integração são registradas separadamente da homologação real da geometria no jogo.

## [0.9.19-dev] — 04/12/2026

- Licença persistente de teste gratuita (15 minutos, recibo 1) passou pelo publicador WebStore e confirmação da DLL. No 05, quatro extras de AutoCrafter foram commitados: LEG 5 + LEE 4 = 9 a 75%; décimo recusado com 12/12 itens preservados. Quatro commits e nenhuma reserva pendente; runtime saudável. Não representa compra comercial no site nem teste real de LPE, renovação/expiração/revogação ou demais mapas.

- Ensaio humano posterior no 05: sexto AutoCrafter recusado sem licença, 16 itens antes/depois, zero callbacks após veto e nenhuma reserva pendente. Journal confirmou recusa por licença ausente e retenção aprovada; modo contínuo permaneceu ativo/saudável e sinal comercial do 05 passou a true. Caminho com licença persistente no ARK e demais mapas continuam separados desta comprovação.

- Aplicado no 05 e confirmado em execução: 259 estruturas auditadas, certificado atual, 75%, fiscalização contínua ativa para todos os jogadores/classes, sincronização persistente e journal saudáveis. Nenhum servidor desligado pela aplicação. Venda permanece bloqueada até a retenção de uma recusa real no novo modo e prontidão dos demais mapas; não representa homologação completa.
- Validação financeira no MariaDB com cinco tabelas temporárias isoladas da sessão, guard de checkout e reconexão proibida: compra/replay, renovação, expiração, isolamento, revogação/projeção, rollback financeiro e saldo insuficiente aprovados. Sem escrita em saldos ou licenças de produção.

- Implementa modo contínuo opcional `GeneralEnforcementEnabled`: ativa o motor real de LPG/LPE e LEG/LEE para todos os jogadores/blueprints após certificado independente da execução e confirmação da projeção persistente de licenças. Não usa cotas reduzidas nem licenças temporárias. Configuração de exemplo permanece desligada; opt-in exige observação e licença persistente habilitadas e é incompatível com pilotos temporários.
- A decisão reserva e confirma capacidade para todas as classes, incluindo as sem LEG. A cota extra permanece compartilhada por tribo, com autorização individual da licença; renovação/expiração/revogação seguem a projeção persistente. Configurações recarregadas preservam o motor e os contadores; licença temporária de piloto não entra no modo contínuo.
- Monitora as recusas reais: captura a quantidade antes do IsAllowedToBuild original, recusa apenas com fronteira verificável e confere retenção/callbacks após dois segundos. Repetições não renovam o prazo, itens compartilhados por mais de um ator são auditados juntos, capacidade é limitada e falhas suspendem a fiscalização sem remover construções. Capacidade comercial não é declarada apenas por habilitar o modo: depende de recusa real com retenção conferida e nenhuma verificação pendente/falha.
- Corrige o journal que permanecia marcado como indisponível mesmo após recuperar a gravação. Publicação atômica tenta novamente quando um leitor Windows impede a troca do arquivo; falhas de I/O preservam fila/estado e podem recuperar saúde, enquanto descarte de dados/overflow permanece fatal. Status publica o último erro e o número de falhas de I/O. Teste mantém um handle sem FILE_SHARE_DELETE, comprova a falha e confere a recuperação/publicação após liberá-lo.
- Mantém a validade do inventário sob fiscalização pelo certificado inicial e registro de ciclo de vida, validado antes de decisões e periodicamente. Mudança desconhecida de identidade/proprietário, journal indisponível ou licença inválida suspendem o escopo e exigem reconciliação; um timeout de conferência recusa a tentativa sem liberar todas as seguintes. Start/stop administrativo é separado de pilotos.
- Testes automáticos cobrem 75%, múltiplos jogadores/classes, capacidade compartilhada, expiração/revogação/renovação, fronteira de item, callbacks após veto, prazo fixo, desconexão e limite da fila de auditoria. Homologação no ARK e distribuição seguem separadas da compilação; configurações de mods não são alteradas.

## [0.9.18-dev / OwnerIndexer 1.0.1] — 03/12/2026

- Corrige perfis ASE solo cujo campo TribeId foi omitido por ter o valor padrão: exige MyData não vazio, objeto principal presente e ausência de ambas as grafias do campo. Campo explicitamente nulo, dados desconhecidos e filiação contraditória continuam recusados. Resolve a causa das quatro fundações solo não atribuídas no 05 sem modificar o save.
- Registra a versão do auxiliar na projeção e na resposta de execução. Testes distinguem ausência válida de valor nulo, perfil incompleto e conflito com membros de tribo.
- Desvincula o registro do certificado de inventário da opção PlacementPilotEnabled. A auditoria exige observação, runtime/journal saudáveis e as mesmas provas independentes de execução, identidade e hash; não habilita piloto nem fiscalização.
- Percentual extra solicitado pelo administrador alterado de 25% para 75% nos cinco mapas, com confirmação de arquivo/painel/runtime via StructureLimits.Reload, sem reinício. LPG/LEG/LEE explícitos e configurações de mods preservados.
- Aplicado somente no 05 por recarga, sem reiniciar jogos. Auditoria independente da nova execução conferiu 259/259 estruturas e o certificado foi aceito com PlacementPilotEnabled desligado: certified_current e complete_inventory=true. Sincronização persistente saudável; fiscalização geral e contratação comercial permanecem pendentes.

## [0.9.17-dev] — 03/12/2026

- Implementa a base persistente de compra, renovação acumulada e revogação da licença de 30 dias. Débito, recibo idempotente, validade e ledger financeiro compartilham uma transação; requisições concorrentes/repetidas não duplicam cobrança. Migração explícita aplicada remotamente após backup integral; tabelas InnoDB conferidas, sem emissão de licenças ou cobrança na implantação.
- Adiciona projeção local por instância, leitura por worker, conferência de SHA-256 e revisão, recuperação após nova carga e revogação explícita por validade zero. Falha da fonte suspende o escopo afetado antes de uma decisão de bloqueio; não remove estruturas nem ativa fiscalização.
- Substitui indisponibilidade fixa por requisitos verificáveis no backend e lista de pendências por mapa no painel. Diferencia licença registrada e confirmação pelos mapas. Retentativa após resposta incerta preserva o identificador da compra.
- Corrige o runner C++ para reprovar também códigos de encerramento negativos do executável. Mantém opt-in desabilitado; política offline, certificação e fiscalização geral ainda são condições pendentes para liberar a venda.
- Aplicação SSH: WebStore 1.12.47 confirmado na URL pública e DLL 0.9.17-dev saudável em 05/03 por recarga, sem reinício de mapas. 01/02/04 ocupados aguardam tarefa que só recarrega o plugin quando o mapa fica vazio. Versões, hashes, backups e pendências registrados no README; nenhum servidor de jogo desligado.

## [0.9.16-dev] — mensagem de capacidades extras — 29/11/2026

- A frase sobre capacidades extras (LPE/LEE) e licença começa em linha própria, abaixo de todos os limites específicos do comando /limites. Preserva o texto e as regras de capacidade.

## [0.9.15-dev] — orçamento cooperativo de proprietários — 29/11/2026

- Divide a atualização observacional de tribos offline, jogadores solo, tribos residentes e jogadores conectados em até 64 passos por ciclo, com alvo de 500 µs compartilhando o orçamento de 2 ms da varredura de atores. Apenas candidatos completos são publicados; mudanças de array/mundo/fontes descartam o candidato e reiniciam a leitura. Ponteiros de registros nativos não são guardados entre ciclos; o acesso por índice revalida limites e usa o stride refletido do jogo.
- A publicação periódica não percorre novamente todo o registro de estruturas. Status guarda diagnóstico da última conferência explícita com revisão e horário; validade antiga ou de outra revisão é recusada. RCON Status mantém a conferência explícita e auditoria/checkpoint exigem revisão correspondente e no máximo cinco segundos entre conferência e publicação. Certificação e colocação continuam exigindo a validação completa nesta chamada; nenhum resultado parcial habilita fiscalização.
- O catálogo de classes segue em deltas JSON por identidade completa para o worker do journal; a lista completa é montada fora da thread do jogo. Não transfere ponteiros do SDK. Teste verifica atualização da mesma classe, cópia independente dos dados e preservação de classes de mods diferentes com o mesmo nome curto.
- Expõe tempos reais de blocos de proprietários, leitura de atores, atualização síncrona e construção de status, além de progresso/reinícios. Limites são cooperativos: uma operação nativa e a publicação completa ainda podem exceder o alvo; a medição informa isso. O timeout estrito de cotas não foi removido nem considerado resolvido por esta otimização.
- Corrige acesso a PlayerState ausente durante conexão/desconexão e o caminho de reconhecimento do jogador solo. Compilação nativa e núcleo C++ aprovados; 39 testes Python e três subtestes aprovados. Aplicação experimental somente no 05 vazio por unload/load, sem reinício do mapa; validação de catálogo/varreduras em andamento. 04 mantém 0.9.14-dev durante o teste do administrador, e 01–03 continuam sem StructureLimits.
- Validação inicial do build com worker: três varreduras saudáveis no 05, 259 estruturas e 6.381 classes; máximo amostrado de construção de status caiu de 41.305 para 5.458 µs, e proprietários cooperativos chegaram a 81 µs. Quatro estruturas solo continuam sem dono comprovado, mantendo a fiscalização indisponível. Não representa homologação geral nem teste de bloqueio no 04.

- Instalação durante parada autorizada: StructureLimits 0.9.15-dev conferido por SHA-256 em 03 (Alps Omega), 04 (Valguero Omega) e 05 (The Island), incluindo auxiliar de proprietários e avisos de licença. ChatArkland 0.1.4 também conferido nos três. Backups preservados; mapas deixados desligados para ajuste do VisousBOX pelo administrador. Bloqueio/pilotos/probes permanecem desligados; observação habilitada. LPG preservado: 03=1000, 04/05=2500; regras Omega 15+15/10+10. Conferência do runtime após essa parada ainda pendente; 01/02 fora desta aplicação.

## [0.9.14-dev] — travessia da lista nativa de tribos — 29/11/2026

- Corrige a leitura da lista residente `AShooterGameMode.TribesData`: o tipo FTribeData do SDK é opaco e não pode ser percorrido com sizeof(T) pelo iterador C++. Usa GetStructSize<FTribeData>() para o stride real, sem copiar/destruir dados nativos, com limites de tamanho, contagem/capacidade e overflow.
- Regressão cobre múltiplos registros com tipo opaco de um byte, tamanho real maior, rejeição do stride incorreto e entradas inválidas, preservando o buffer original. Motivado pelo acesso inválido do 04, cujo dump inclui conversão de nome na rotina RefreshOwners; seção .text do binário de diagnóstico igual à DLL instalada.
- DLL compilada e testes do núcleo aprovados, incluindo a regressão do stride de tribos. Administrador confirmou remoção preventiva de 01–04 e autorizou retomada somente em 04/05. Após SaveWorld/DoExit sem jogadores, DLL/metadata/auxiliar instalados nesses dois mapas e inicialização solicitada às 19h57, com piloto desligado; validação do runtime e estabilidade em andamento. 01–03 permanecem sem o plugin. A divisão adicional de proprietários/publicação em blocos para desempenho ainda não faz parte desta correção.
- Validação inicial após a carga: 04 concluiu duas varreduras (2.567 estruturas/quatro tribos) e 05, 24 (262/duas tribos), com runtime saudável, índice offline verificado, resposta A2S/RCON e sem dump novo. Bloqueio/pilotos desligados; acompanhamento prolongado e homologação geral permanecem necessários. Distribuição ao gerenciador/WebStore incluída na release 1.12.45; aplicação nativa restrita a 04/05.

## [0.9.13-dev] — recusa temporária por orçamento de conferência — 29/11/2026

- Status e log de inicialização passam a usar a versão do cabeçalho; havia texto fixo 0.9.10-dev mesmo em DLLs posteriores.
- Corrige a suspensão permanente da fiscalização quando a conferência completa do registro de cotas excede 5 ms durante o posicionamento. Essa tentativa é recusada no mesmo hook já comprovado, sem reserva/commit; escopo e contagens permanecem ativos para uma nova conferência integral na próxima tentativa. Não usa registro parcial nem aumenta o orçamento do callback.
- Status expõe `validation_deferred` e `validation_retry_reason`; aviso privado limitado pelo intervalo existente orienta tentar novamente. Falhas de identidade/journal continuam com o tratamento anterior.
- Motivado pela reprovação humana do A2: após uma colocação fiscalizada, `quota_registry_time_budget` suspendeu o escopo e o jogador chegou a 14 AutoCrafters com teto esperado 10. Aplicada ao 05; repetição A1–A6, revogação/reativação, reconexão, recusa temporária por timeout e recuperação aprovadas no escopo AutoCrafter. LPG/LPE isolados também testados, incluindo renovação acumulada. Não equivale à homologação geral nem a licença comercial persistente; evidências e pendências no documento de homologação.

## [0.9.12-dev] — atualização automática de tribos offline — 29/11/2026

- Adiciona o auxiliar local `ARKLAND-OwnerIndexer.exe`, acionado pelo worker da DLL quando o índice está ausente, desatualizado ou surgem fontes novas. Lê cópias imutáveis em memória de arquivos ASE de tribo/perfil, confere identidade, membros, hashes e estabilidade antes/depois e publica o índice atomicamente. Não consulta rede/SQL nem carrega arquivos no callback de construção.
- Preserva origem por instância, tratamento de jogadores solo, invalidação das fontes alteradas e ausência de autoridade de fiscalização no índice. Nome e ID de tribos offline passam ao estado publicado e à tabela web. Dados nativos residentes continuam prioritários.
- O processo auxiliar tem orçamento de memória, timeout e encerramento supervisionado. Falhas preservam o índice anterior no disco, sem reaproveitá-lo como atribuição válida quando as fontes divergirem. A descoberta recusa diretórios de save ambíguos e arquivos parciais/incompatíveis.
- Pacote e instalação incluem o auxiliar; o caminho padrão é `offline-owners.json` na pasta do plugin. Caminhos personalizados de índice continuam manuais. Compilação e validação local não substituem a aplicação e conferência do ID em jogo.
- Validação: núcleo C++ e 19 testes Python selecionados aprovados; teste integrado da DLL/worker com o auxiliar compilado detectou as duas tribos esperadas a partir de cópias reais conferidas por hash. Nenhuma aplicação em produção foi executada nesta preparação.

## [0.9.11-dev] — LEE personalizado por estrutura — 29/11/2026

- Mantém `ceil(LEG × ExtraPercentage / 100)` como padrão e aceita `LEE` inteiro opcional em cada `SpecificBlueprints`. Ausente/null usa o automático; zero desativa o extra da classe; LEG 5 com LEE 5 permite até dez com licença ativa.
- Painel permite editar a quantidade extra, mostra o cálculo automático e o total com licença e preserva a escolha ao salvar, recarregar e conferir a configuração nativa. LPE e demais blueprints mantêm o percentual global.
- Núcleo, recarga e mensagens do jogo usam a mesma configuração. Exige DLL compatível; a publicação do aplicativo 1.12.43 não inclui esta alteração posterior. Implantação e homologação em jogo permanecem pendentes.
- Testes: núcleo C++ aprovado com extra de 100%, exigência de licença, teto de dez, zero, retorno ao automático, overflow e recarga preservando contagem/licença; 11 testes Python e dois testes JavaScript aprovados. Carga inicial e recarga normalizam os mesmos blueprints.

## [0.9.10-dev] — avisos e licença temporária — 28/11/2026

- O aviso de preparação da retenção é emitido uma vez por solicitação, sem repetição a cada expiração/rearme. Recusas de posicionamento têm intervalo de 2 segundos por SteamID e blueprint; o bloqueio continua sendo aplicado a todas as tentativas. A colocação que completa a capacidade emite um aviso, sem notificações periódicas para estruturas já excedidas.
- `StructureLimits.License grant <SteamID64> [minutos 1..60]` e `expire <SteamID64>` administram uma licença temporária em memória no escopo configurado, inclusive quando preparado para o jogador de comprovação. Usa a licença real do motor, preservando LEG e percentual extra; não cria direito comercial nem cobrança. Após atualizar a DLL, os comandos funcionam com jogadores conectados.
- `/limites` apresenta o prazo da licença temporária e a composição LEG + LEE da classe fiscalizada. O status publica licenças e intervalo dos avisos. Retenção e LEE humanos devem ser confirmados no jogo após a instalação desta versão.

## [0.9.9-dev — fiscalização do LEG por classe] — 28/11/2026

- Adiciona `StructureLimits.Enforcement prepare <SteamID64 de comprovação> <ator configurado>`: exige certificado independente atual e uma classe de estrutura já observada. Aguarda o jogador atingir o LEG e ter o item correspondente no inventário, recusa a primeira tentativa e confere retenção por dois segundos; só então ativa o limite configurado para todos os jogadores da classe selecionada.
- A fiscalização ativa não termina com a desconexão do participante. Mantém contagens de outras colocações, remoções e reservas; recarregar a configuração preserva a fiscalização ativa. Falhas de registro/identidade suspendem a operação e ficam expostas no status. Estruturas já acima da cota não são removidas.
- Censo adiciona fatos de tipo dos objetos/CDOs já residentes, sem carregar assets nem contá-los como estruturas. A passagem inicial usa o mesmo orçamento incremental de 2 ms/512 entradas e não é repetida integralmente a cada censo.
- Testes do núcleo aprovados, incluindo 13 estruturas diante de LEG 5, contagem idempotente de colocações não restritas e recarga preservando contagens/licenças. Retenção humana do AutoCrafter e LPE/LEE continuam pendentes até comprovação no jogo.

## [0.9.8-dev — nomes legíveis no /limites] — 28/11/2026

- Preserva `Name` do cadastro ao gravar a configuração do plugin e o lê na carga/recarga nativa.
- `/limites` mostra os nomes cadastrados e um limite específico por linha; usa o nome descritivo de uma estrutura observada quando o cadastro não tem nome. O fallback nunca imprime o caminho completo do blueprint.
- Alteração somente de apresentação: blueprints, propriedade, cotas e contagens são preservados. Homologação de extras permanece pendente.

## [0.9.7-dev — recarga nativa e consulta por tribo] — 28/11/2026

- `StructureLimits.Reload` lê e valida a configuração fora do game thread e aplica LPG, percentual extra e LEG sem descarregar a DLL ou exigir servidor vazio. Preserva contagens, licenças, execução e certificado; pedidos publicam estados pending/applied/failed e não interrompem uma colocação pendente.
- Estado observado publica nome das tribos residentes e vínculo dos jogadores conectados. O painel resolve SteamID para tribo e consulta estruturas tribais, com conferência alternativa de perfil ASE e membros da tribo para jogadores offline.
- Comando confirmado no 05 com a mesma execução e 231 estruturas. LPE/LEE e licença comercial continuam pendentes de homologação; bloqueio geral continua desligado.

## [0.9.6-dev — preparação dos testes de LPE/LEE] — 27/11/2026

- Adiciona perfis isolados `global-extra` e `specific-extra`, com uma vaga primária e extra de 1% para manter a rodada humana curta. O percentual oficial do mapa é preservado. Iniciam sem licença; `StructureLimits.Quota license grant`, `expire` e `renew` afetam somente o núcleo temporário do participante. Não geram cobrança, licença comercial ou persistência no banco.
- O grant temporário dura dez minutos; renew exercita a renovação acumulada de 30 dias do núcleo e expire permite verificar vencimento sem esperar o prazo real. Desconexão/parada descarrega todo o núcleo temporário. Alterações de licença exigem inventário reconciliado e nenhuma reserva pendente.
- Journal registra se cada colocação confirmada usou LPE/LEE e a validade da licença temporária. Estado nativo publica a configuração efetivamente carregada, separada de arquivos ou configurações preparadas no site.
- **Ainda sem homologação humana de cota primária, LPE, LEE, renovação ou vencimento nesta versão. Bloqueio geral continua desligado.**

## [0.9.5-dev — certificação e piloto de cota contínua] — 27/11/2026

- Corrige o relógio da verificação de atores e recompila o runtime com otimização. O orçamento de admissão é de 5 ms, incluindo atualização de proprietários, conforme documentado; relatórios de falha também informam `elapsed_us`. Exceder o orçamento continua suspendendo o piloto, sem aceitar inventário parcial.
- Certificação administrativa aceita envelope posicional de 15 campos para o transporte RCON nativo. A expansão restaura todos os campos do certificado original antes das mesmas verificações de escopo, hashes e saúde. `tools/rcon_admin.ps1` faz a conversão, limita o comando a 480 bytes e não recebe senha pela linha de comando; o certificado completo continua preservado na auditoria.
- Separa propriedade comprovadamente ausente de propriedade não resolvida. A auditoria mantém cada ator neutro em uma lista própria, conferindo classe/nome/XYZ, IDs zero nas duas fontes, nomes de proprietário vazios, ausência de vínculo a jogador e de colocação pelo jogador observada. Não presume origem NPC, não atribui cota a um jogador e não usa uma lista manual de classes excluídas.
- Registra referências fracas dos atores do censo e acompanha `BeginPlay`, colocação e destruição. Antes de cada decisão do piloto, confere todas as construções com dono contra o estado do núcleo; ausência, novo ator com dono, troca de proprietário, conflito ou orçamento excedido suspendem o piloto antes da recusa. O `StructureIDMap` exposto pelo SDK foi observado vazio neste servidor e não é usado como fonte de autoridade.
- Auditor produz certificado compacto para submissão administrativa autenticada por RCON. A aceitação confere instância, execução, resumo SHA-256 das identidades, fontes do relatório e reconciliação atual. Serialização/dados usam o worker existente; a decisão no jogo não lê arquivos nem faz SQL/rede.
- `StructureLimits.Quota start <SteamID64> <blueprint de ator> <global|specific|configured>` inicia somente após certificado e prova de retenção do blueprint nesta carga. Os modos global/específico abrem uma vaga temporária no limite correspondente e usam um núcleo isolado; a configuração oficial permanece preservada. Escopo de um jogador/blueprint, parada explícita, desconexão e falhas encerram o piloto. Nunca inicia automaticamente.
- Liga reserva/commit/remoção ao teste contínuo: colocar uma peça ocupa a vaga, exceder a cota recusa, remover libera a vaga. `/limites` apresenta os valores temporários ao participante. Bloqueio geral continua desativado; a rodada humana de cota é registrada separadamente.

## [0.9.4-dev — reconciliação por execução] — 27/11/2026

- Identifica cada carga por `run_id` e publica uma revisão monotônica do inventário, sem presumir StructureIDs persistentes entre partidas.
- Journal publica a revisão efetivamente aplicada aos registros e sinaliza divergências com os metadados. Captura privada `tools/capture_checkpoint.ps1` recusa estados antigos, inconsistentes, de outra instância ou que mudaram durante a cópia; confere hash da origem/cópia e vincula manifesto à execução/revisão. Não salva nem altera o mundo.
- Compara o ledger com a última varredura concluída por ID, classe, nome de ator, proprietário e XYZ; informa faltantes, alterações e atribuições não resolvidas. Varredura com mutação de coleção não aumenta a sequência de estabilidade. Igualdade de totais não é certificação de inventário completo.
- Auditor independente incorpora o escopo da execução e os impedimentos de ativação. Agrupa atores pendentes e preserva suas evidências nativas; arquivos antigos sem escopo continuam comparáveis, mas não se tornam aptos à ativação.
- Diagnóstico de atores excluídos inclui proprietário de ator, instigador, nome de proprietário, criação e correspondência com a estrutura do item consumido. Somente consulta CDO já carregado; divergência ou campo ausente não exclui automaticamente uma classe de mod.
- Um blueprint sem prova de veto suspende a futura fiscalização antes de preservar a decisão original do jogo; não mantém um contador ativo enquanto permite uma construção sem reserva.
- Comparação privada atual do 05: 234/234 construções correspondentes ao save, zero diferenças de classe/propriedade/posição ou erros do parser; 51 atores pendentes (49 paredes de horda e duas barragens de castor). Compilação completa aprovada; instalada por recarga somente no 05 vazio, cinco processos preservados, grupos 230/4 e revisões de estado/journal coerentes. Fiscalização geral continua desativada. Evidências na homologação de 27/11.

## [0.9.3-dev — integração do posicionamento e piloto de veto] — 27/11/2026

- Liga o hook final à reserva do núcleo e ao commit/cancelamento após `FinalStructurePlacement`; reserva pendente sem conclusão suspende a fiscalização em vez de liberar uma vaga e continuar bloqueando com contagem incerta.
- Piloto RCON de uso único, opt-in `PlacementPilotEnabled`, restrito a um SteamID conectado e a um blueprint ou à próxima tentativa válida. Expira após 120 segundos e não ativa limites gerais.
- Captura quantidades do inventário ao armar, confere o item consumido pela estrutura no hook e compara novamente dois segundos após o veto. Mudanças anteriores à tentativa invalidam a prova; não há reposição artificial de itens. Registra eventual colocação após a recusa e só registra evidência para o blueprint efetivamente exercitado.
- RCON expõe piloto, reservas, recusas e evidências; `/limites` informa ao alvo quando o piloto está armado. Falha de journal/runtime suspende a autorização de bloqueios.
- Acrescenta marcadores nativos de estrutura de ambiente e item consumido aos atores excluídos, e comparação de identidades entre varreduras consecutivas. São evidências para a cobertura, não um atalho para declarar inventário completo.
- Provas humanas no 05 com fundação Tek vanilla e fundação metálica S+: cada tentativa recusada preservou a quantidade agregada observada (Tek 19/19; S+ 11/11), sem callbacks de colocação após o veto, com estado `item_preserved` e confirmação do administrador. Evidências restritas aos dois blueprints exercitados nesta execução; não certificam todas as classes dos mods. `complete_inventory=false` e bloqueio geral por limites permanecem desativados.
- Instalada somente no 05 após salvamento e encerramento autorizados; backup do mundo com 69.383.352 bytes, outros quatro processos preservados, consulta pública A2S e RCON confirmados. Runtime/journal saudáveis, 231 construções e grupos 227/4. Os IDs de execução foram renumerados no reinício, mas as 231 identidades físicas corresponderam sem divergência de classe/nome/proprietário/XYZ. SHA-256 da DLL instalada: `92CB43E0D3BC4F3087B0413184CE6CEEAAF24D01F081E149A4D8AC598C601E29`.

## [0.9.2-dev — atribuição offline verificável] — 27/11/2026

- Índice observacional exportado de cópias verificadas de `.arktribe`/`.arkprofile`, parser fixado na revisão revisada e escopo da instância explícito.
- Leitura e SHA-256 em worker sem ponteiros do jogo, SQL ou rede. Origem alterada invalida a evidência; o ledger não ressuscita a atribuição invalidada. Dados nativos têm prioridade.
- Proveniência `owner_source` por estrutura e diagnóstico `offline_owners` via RCON. Perfis sem tribo explícita não são tratados como tribo artificial; solo exige identidade e time compatíveis.
- Fiscalização e inventário completo continuam desativados. O índice de proprietários não constitui um snapshot completo nem valida veto antes do consumo de recursos.
- Homologação no 05 vazio: 231/231 vínculos offline, grupos 227 e 4, nenhum ID perdido/novo e conflitos zero; os cinco processos de jogo foram preservados. 30 funções de teste C++ e 26 testes Python aprovados. Evidências em `HOMOLOGACAO_2026-11-27.md`.

## [0.9.1-dev — correções após rodada humana] — 26/11/2026

- Homologação do administrador: contagem da tribo começou/terminou em 227; colocar incrementou e remover decrementou uma unidade; distância não derrubou a contagem. SSH confirmou cinco IDs de TekLight, cada um com um evento de colocação e um de remoção, nenhum deles ainda ativo. O teste não comprova decay nem identifica a causa específica das remoções.
- A comparação do inventário geral encontrou 13 novos atores DeathItemCache e nenhum ID da referência inicial desaparecido. Essas bolsas não tinham atribuição de tribo/Steam e não alteraram o 227 mostrado ao jogador; a falha de classificação do ledger geral ficou explícita.
- Adiciona exclusão de caches gerados usando marcadores nativos de contêiner (`bUseDeathCacheCharacterID` e `DeathCacheCreationTime` válido), sem lista manual de blueprints. A auditoria exige os mesmos marcadores antes de tratar um ator como cache.
- Latitude/longitude passam a usar a escala/origem do mapa sem o `floor(...*10)/10` do helper do SDK. Mantém XYZ e sinaliza a calibração utilizada; eventos antigos não são reescritos. Testes cobrem 36,06/59,12 e calibração padrão.
- 25 casos standalone C++ e 15 testes do comparador aprovados. Fiscalização permanece suspensa. Implantação e confirmação dos marcadores no piloto devem ser registradas separadamente.

## [0.9-dev — auditoria independente de inventário] — 26/11/2026

- Identidade do ator (`actor_name` e nome completo) e fontes de observação por registro: PersistentLevel, outros níveis, stasis e colocação concluída. Conflitos de nome completo para um mesmo StructureID ficam explícitos; fontes repetidas não duplicam a contagem.
- Catálogo de classes classificadas pelo SDK, sem lista manual de inclusão/exclusão. Snapshot separado da última varredura concluída, com contagens por fonte, mudanças nas coleções e duplicidade de IDs. Diagnóstico exporta os atores sem identidade/propriedade e registra limites do catálogo; exceder esses limites não declara cobertura validada.
- Consulta adicional ao cadastro de tribos residente no GameMode, sem carregar perfis ou executar I/O no callback. No piloto sem jogadores esse cadastro retornou vazio; não representa solução completa para propriedade offline.
- Ferramenta opcional `tools/save_audit.py` para ler cópia estável de save ASE, conferir hash/instância, comparar atores/classes/proprietários/XYZ e distinguir duplicatas idênticas de conflitos. Parser MIT fixado em commit; leitura sob demanda e liberação de propriedades. A ferramenta recusa o save vivo e não ativa fiscalização.
- Auditoria real do formato 11 do 05: 84.286 objetos, 39.557 registros de atores e zero erros reportados pelo parser. As 231 estruturas observadas corresponderam por nome, classe, proprietário e XYZ, com diferença máxima zero. Colapsadas 226 duplicatas de metadados idênticos. Identificados 221 atores de origem no arquivo do mapa, sem proprietário jogador. Permanecem 32 atores dinâmicos para classificar, além de mutações das coleções durante scan; resultado global de completude continua reprovado.
- 24 casos standalone C++ e 14 testes do comparador aprovados; DLL x64 compilada e carregada somente no 05 vazio, por recarga do plugin. Configuração preservada e cinco processos de jogo mantidos. Banco, site e plugins de outros mapas preservados. O ARK executou o salvamento normal solicitado; não houve edição ou restauração de save. Cópias privadas foram usadas para auditoria.
- DLL final: 779.264 bytes, SHA-256 `43E40E44D4E0DB7BB7CD87CE2DFC4D7A1AE1BBAD4133C20ABD76868080730213`. Inventário continua parcial e fiscalização desativada. Registro detalhado em `IMPLANTACAO_0.9.md`.

## [0.8-dev — desenvolvimento posterior ao ARKLAND Multi 1.12.34] — 2026-11-26

- Runtime deixa de produzir somente linhas de diagnóstico e mantém inventário observado por StructureID. Contagens de adição, remoção e reatribuição são idempotentes; callbacks repetidos não somam nem descontam duas vezes. IDs removidos não retornam por uma varredura defasada.
- Hook de `FinalStructurePlacement` registra colocações somente depois de o original retornar sucesso; verificações `IsAllowedToBuild` continuam sem ser tratadas como construção. Nenhuma decisão do jogo é alterada.
- Remoções `Destroyed` durante servidor pronto liberam apenas IDs presentes. A causa permanece não especificada; não se presume que todo callback seja ação de jogador. Cobertura de decay e mods continua em homologação.
- Varredura incremental de PersistentLevel, níveis residentes e LocalStasisActors, com deduplicação, exclusão de supply crates/previews e orçamento por tick. Ausência em uma coleção parcial nunca é interpretada como destruição.
- Corrige a cópia repetida de `TArray` causada pelos getters do SDK. A varredura acessa referências aos campos nativos durante o callback, sem manter ponteiros para uso por workers ou entre ticks. No piloto, completou a visita a 92.405 entradas e manteve 231 estruturas observadas, todas com coordenadas, sem conflitos de ID.
- Latitude/longitude por conversão do SDK, XYZ, blueprint canônico, time, PlayerDataID e vínculo SteamID/tribo quando comprovado. Troca de time invalida a atribuição anterior.
- Comando `/limites` integrado ao jogo para LPG/LEG observados, com aviso explícito de inventário parcial. RCON `StructureLimits.Status` permite conferir saúde e contagem sem depender do painel web.
- Worker grava estado derivado atomicamente e eventos em outbox; serialização integral e disco fora da thread do jogo. O estado anterior nunca habilita fiscalização.
- Opt-in `LiveInventoryEnabled`; o modelo permanece desativado. Não habilita enforcement nem declara completo o inventário residente/stasis. Rede/SQL, inventário completo do save e veto pré-consumo permanecem etapas pendentes.
- Testes locais acrescentam idempotência, remoção repetida, retenção em scans parciais, isolamento solo/tribo, troca de proprietário, conflitos de ID e journal assíncrono. A instalação/homologação real é registrada separadamente.
- Instalada somente no mapa 05, processo 6924. Carga confirmada no ArkApi 3.56, consulta RCON funcional e journal saudável. Na primeira etapa, colocação/remoção ainda aguardavam sequência em jogo do administrador; a validação posterior está registrada abaixo. SHA-256 instalado: `1C5F6CD5BD480E5FDF8333A69AECC3DC5407040802166777FAD45CBE4CDD7A60`.
- Homologação posterior em 26/11: administrador confirmou visualmente `/limites` passando de 227 para 228 e retornando a 227. O log do 05 correlacionou colocação concluída e remoção do mesmo StructureID, enquanto o ledger total passou de 231 para 232 e voltou a 231. Essa evidência valida o par observado de adição/remoção; não identifica a causa da remoção, não comprova decay e não habilita fiscalização. A DLL do 05 não foi alterada nesta conferência.

## [0.7-dev — alvo ARKLAND Multi v1.12.26] — 2026-11-25

Status: probe local em desenvolvimento; ainda não instalado no servidor.

- Adiciona `ResidentInventoryProbeEnabled` (desativado por padrão). Quando ativado, uma varredura única é executada no timer do ArkServerAPI depois que o mundo e ao menos um jogador estiverem presentes.
- Percorre os atores das `UWorld.Levels`, identifica estruturas por `APrimalStructure`, elimina referências repetidas ao mesmo ator, exclui supply crates derivados da classe-base conhecida e registra totais de níveis, atores, estruturas, metadados de time/jogador, IDs ausentes/duplicados e crates excluídos.
- O resultado declara explicitamente `complete_inventory=false`: atores em stasis/descarregados, registros persistidos no save e atribuição confiável de proprietário/tribo não são garantidos por essa enumeração. A varredura nunca alimenta snapshots nem ativa enforcement.
- Objetivo: medir a cobertura real do SDK no mapa de teste e orientar a próxima prova de inventário. Por ser opt-in e somente leitura, a configuração padrão não altera o comportamento atual do servidor.

## [0.6-dev — alvo ARKLAND Multi v1.12.25] — 2026-11-25

- Validação em jogo no servidor 05: após as ações do administrador, o log correlacionou chamadas `TryMultiUse` e `Destroyed` pelos mesmos StructureIDs, incluindo a fundação S+ `239749036`, que também aparecia em um `final-check` anterior. O callback `BPOnStructurePickup` e o hook `Demolish` não foram observados nessa sequência; `handled` variou entre falso e verdadeiro. Motivo: distinguir quais sinais de remoção o servidor realmente emite para essas estruturas. Conclusão limitada: a interação e o teardown foram observados, mas ainda não há prova suficiente para contar uma recolha ou demolição como remoção autoritativa. Enforcement continua suspenso.
- DLL 0.6-dev e `PluginInfo.json` instalados somente em `E:/Mapas/05` após cópia de segurança dos arquivos anteriores. Reiniciada apenas a instância 05 pelo gerenciador; o log do PID 7600 confirmou inicialização do StructureLimits e manteve enforcement suspenso/fail-open. Nenhuma construção foi bloqueada. Hash SHA-256 da DLL instalada: `E256FE5C2B17E567F60F56F2D35705D9468BEAA4A4D0BB94C57056CB27AD0F4D`.
- Adiciona uma chave canônica de blueprint compartilhada entre configuração, nomes de classe ArkApi, snapshots e reservas. Aceita o wrapper `Blueprint'...'`, prefixos de classe UObject, `Default__`, sufixo `_C` e diferenças de caixa/separador; rejeita colisões após normalização. Baseado nos formatos da referência `referencias-plugins/Ark-Server-Plugins/StructuresLimit/StructuresLimit/StructuresLimit.cpp`. A chave normalizada também é registrada como blueprint_key no log de verificação final para validação em jogo. Isso prepara a correspondência LEG/LEE, mas não valida inventário completo nem ativa fiscalização.

## [UNRELEASED] — 2026-11-24 (0.5-dev)

Status: diagnóstico em validação no servidor de teste 05; limites ainda não são aplicados.

- Adicionados hooks diagnósticos para `APrimalStructure.Demolish` e `APrimalStructure.BPOnStructurePickup`. Os logs incluem `StructureID`, SteamID quando disponível, presença do item criado e tipo de pickup, além do callback genérico `Destroyed` para correlação.
- Motivo: `Destroyed` isolado não diferencia recolhimento, demolição, decay, dano, streaming ou outros teardowns. Os caminhos específicos permitem investigar a origem da remoção antes de contar/liberar capacidade.
- Limite da evidência: o callback de pickup e a chamada de demolição ainda precisam de validação em runtime vanilla e modded; não são promovidos a eventos contábeis autoritativos nesta build. A fiscalização permanece suspensa e fail-open.
- Build MSVC x64 concluída; DLL SHA-256 `5D8A384B5C78CF6406757F71A22C6E038A65F7D75B1D4AECD9853C2D72B41BA6`. Pacote local: `StructureLimits-removal-probe-0.5-dev.zip`.

## [UNDEFINED] — 2026-11-24 (0.4-dev)

Status: **UNDEFINED** — desenvolvimento local; pacote diagnóstico não publicado.

- Filtro de observação de ciclo de vida para atores que derivam da classe-base de supply crate do SDK. A evidência coletada no servidor 05 mostrou crates vanilla e de mods com StructureID e metadados de propriedade preenchidos, portanto ID/owner/team não bastam para qualificá-los como construções de jogadores. Motivo: retirar esse falso positivo conhecido dos candidatos `BeginPlay`/`Destroyed`. Resultado esperado: supply crates derivados dessa classe não geram logs de lifecycle; outras classes de atores auxiliares ainda exigem classificação. O filtro não cria nem valida um inventário completo.
- Proteção contra ausência de objeto default ao formatar classe do ator nos logs lifecycle; blueprint permanece `<unknown>` quando o SDK não fornece CDO, evitando dereference nulo no probe.
- Proteção equivalente no hook observacional de posicionamento e limpeza de hooks que tenham sido instalados parcialmente se a inicialização falhar. Motivo: evitar dereference nulo e deixar hooks ativos após uma falha de configuração/persistência.
- DLL 0.4-dev compilada e linkada localmente com MSVC contra o SDK configurado. Pacote local: `StructureLimits-observer-probe-0.4-dev.zip`; a build ainda não foi carregada no servidor.

## [UNDEFINED] — 2026-11-24

Status: **UNDEFINED** — desenvolvimento local; pacote diagnóstico não publicado.

- Runtime diagnóstico 0.3-dev: `Plugin_Init` agora instancia o motor de limites em modo suspenso, valida identidade/capacidades, inicializa a outbox local e carrega o snapshot apenas como candidato não validado; registra quantidades/estado sem ativar enforcement. `Plugin_Unload` libera os objetos locais. Motivo: conectar o runtime ArkServerAPI aos componentes de regra e persistência sem confiar em snapshot antigo nem bloquear construção. Resultado esperado: inicialização observável e fail-open até existir inventário live completo e hook de veto comprovado. Ainda não integra MySQL nem gera contagens reais.
- Configuração estrita: flags observacionais agora são parseadas uma vez junto ao restante da configuração; o parser rejeita chaves JSON duplicadas em qualquer objeto. O exemplo removeu a repetição de `LifecycleBeginPlayObservationEnabled`. Motivo: evitar divergência entre duas leituras do JSON e impedir configuração ambígua aceita silenciosamente. Resultado esperado: erro explícito antes de instalar hooks quando a configuração tiver duplicatas.
- Build do probe agora compila e vincula também snapshot, outbox e worker de sincronização para formar a DLL de runtime 0.3-dev. Metadados e documentação distinguem a nova build da 0.2-dev já testada. Ainda não é plugin de enforcement nem deve ser instalada como tal.

## [UNDEFINED] — 2026-11-23

Status: **UNDEFINED** — desenvolvimento local; pacote diagnóstico não publicado.

- Build diagnóstica 0.2-dev compilada com sucesso para ArkServerAPI 3.56. O log remoto do servidor de teste 05 (PID 8556) confirmou a chamada `IsAllowedToBuild` para uma nova fundação de madeira: `result=1`, `structure_id=1301987594`, SteamID `76561198171864983`, blueprint `BP_Foundation_Wood_C`; a configuração mapeia `TheIsland` para `E:/Mapas/05`. `LifecycleObservationEnabled=false` no momento dessa ação, portanto o recolhimento não deixou callback observável. A nova build inclui XYZ solicitada no hook de posicionamento, registra posição XYZ/ownership em callbacks Destroyed somente para atores com metadados de dono/tribo, e separa `BeginPlay` em opt-in desligado por padrão para evitar o flood de carga do mapa. Motivo: tornar o próximo teste de pickup/recolocação rastreável sem tratar supply crates ou `BeginPlay` como inventário. Resultado esperado: capturar o callback Destroyed do teste de jogador e compará-lo à verificação de posicionamento, ainda sem enforcement; XYZ permanece coordenada bruta, não latitude/longitude. Artefato: `StructureLimits-observer-probe-0.2-dev.zip`, DLL 520.704 bytes, SHA-256 `F864B5F4B98C8A36B575EA35CF2168ED75459D1F0737A8FA532882F109E95E12`.
- Continuidade do teste remoto em 23/11/2026: após quatro verificações finais de posicionamento registradas em 14:03 para o blueprint `BP_Foundation_Wood_C` do Structures Plus, `LifecycleObservationEnabled` foi alterado de `false` para `true` somente na configuração da instância de testes 05. Foi preservada uma cópia local anterior da configuração em `%TEMP%`; em seguida, apenas o servidor 05 foi reiniciado. No novo processo (PID 4536), o log do ArkServerAPI registra a inicialização do StructureLimits e `Loaded all plugins`, sem erro do plugin; o processo voltou a `running` e a listagem Steam passou de `unavailable` para `available`. A primeira leitura pós-inicialização registrou centenas de eventos (462 `BeginPlay` e 164 `Destroyed` até aquela amostra), incluindo classes de estruturas de eventos; isso confirma atividade dos callbacks, mas demonstra que não podem ser interpretados como inventário ou recolhimento de jogador. O recolhimento feito antes de habilitar a observação não pode ser validado retroativamente; repetir o evento após a inicialização é necessário. Motivo: habilitar evidência de ciclo de vida sem alterar o comportamento do jogo. Resultado esperado: registrar callbacks para investigação, sem enforcement. Nenhum outro servidor foi alterado.
- Continuidade da validação em 23/11/2026: o log do processo 4536 acumulou 714 eventos `begin_play` e 245 `destroyed_callback`, muitos para blueprints `SupplyCrate_*` (incluindo crates de mods), confirmando que os callbacks abrangem atores de mapa e são falsos positivos para inventário de estruturas construídas por jogadores. Foi encontrado `ShooterGame/Saved/Logs/Dump-109261568.dmp`, gerado às 14:55:35; o minidump registra exceção `0xC0000005` (access violation) em endereço pertencente a `ShooterGameServer.exe`. Sem símbolos e stack resolvidos, a causa não pode ser atribuída ao plugin nem a um evento de jogador. A observação de lifecycle foi desativada somente no servidor 05, mantendo `ObservationProbeEnabled=true`; a configuração anterior foi copiada para `%TEMP%` antes da mudança. O servidor 05 foi reiniciado como processo 14384; StructureLimits e os demais plugins registraram carga sem erro. Após a fase `A2S` e a confirmação da Steam, o estado final voltou a `running / available` (publicado na lista Steam). A nova execução teve zero eventos lifecycle, como esperado, e ainda não tem verificações de posicionamento porque não havia jogadores conectados. Motivo: interromper o ruído dos callbacks globais e preservar o hook de posicionamento para testes. Resultado esperado: o próximo log conter apenas verificações de posicionamento, sem `BeginPlay`/`Destroyed`; uma nova tentativa de construção/recolhimento é necessária para validar comportamento do jogador. Nenhum outro servidor foi alterado.
- Estrutura do pacote alinhada ao carregador do ArkServerAPI: DLL, metadados e configuração ficam juntos em `ArkApi/Plugins/StructureLimits/`; o SDK enumera pastas de plugins e procura `<pasta>/<pasta>.dll`. Motivo: manter o pacote organizado por plugin e garantir descoberta pelo loader. Esperado: instalação agrupada sem deslocar a DLL para a raiz `Plugins`.
- Caminho de log do probe corrigido na documentação para `ShooterGame/Binaries/Win64/logs/ArkApi_<PID>_<data>.log`, conforme `Tools::GetCurrentDir()` do SDK e evidência da instância de teste. Motivo: encontrar o log certo sem presumir `ArkApi/logs`.
- Instância 05 (`TheIsland`) configurada e iniciada para validação: o `MapName` remoto foi corrigido do marcador `MAPA_DO_SERVIDOR_DE_TESTE` para `TheIsland`, preservando cópia anterior local. No log de inicialização, `Plugin_Init` executou, os hooks diagnósticos foram ativados e o ArkServerAPI registrou `Loaded all plugins`; nenhum erro do StructureLimits apareceu. O processo permaneceu `running` durante aproximadamente um minuto de observação. Ainda não houve tentativa de construção por jogador, então o callback de colocação em jogo não foi validado; a listagem/query continuou `unavailable` e será acompanhada separadamente.

- Compilado o probe observacional do ArkServerAPI com o SDK local e preparado um pacote ZIP separado para instalação exclusivamente em servidor isolado. Motivo: transformar a próxima etapa em um teste reproduzível dos hooks, em vez de manter apenas uma instrução abstrata de que o probe pode ser compilado. Resultado esperado: coletar logs de verificações finais de construção e callbacks de ciclo de vida sem alterar decisões do jogo. O pacote não aplica limites, não consome nem devolve materiais e não deve ser usado para validar cotas em produção.
- Incluídos configuração diagnóstica de exemplo, instruções em português, locais de instalação/log e critérios de coleta. Motivo: deixar explícito o que o usuário precisa preparar e como reconhecer se o hook está sendo chamado. A configuração usa caminhos genéricos de teste e precisa ser ajustada para a instância isolada antes da instalação.
- Identificada a compilação local final do DLL `StructureLimits.dll` (517.120 bytes; SHA-256 `99997F34B916EB8D762A2D26535BE995E0FE9ABB92AB47B568582997AC101573`). Motivo: registrar identidade do artefato distribuído para conferência. A compilação não valida compatibilidade com o servidor real; não houve instalação, carregamento ou teste em jogo.

## [UNDEFINED] — 2026-11-21

Status: **UNDEFINED** — desenvolvimento local; não publicado.

- Núcleo C++ inicial: cálculo LPG/LPE e LEG/LEE por `ExtraPercentage`, licença individual cumulativa de 30 dias, contagem independente de jogador solo, identidade mapa+pasta, validação de snapshot, reservas concorrentes, reatribuição de propriedade e decisão de fusão pelo limite global. Motivo: transformar regras já aprovadas em lógica pura testável antes de tocar no runtime do ARK. Esperado: decisões consistentes, contagens no proprietário atual e sem overbooking dentro do núcleo.
- Segurança do enforcement: snapshots incompletos/desconhecidos mantêm a fiscalização suspensa; reservas podem ser confirmadas, canceladas ou liberadas idempotentemente. Motivo: evitar bloqueio com evidência incompleta e reduzir divergência por eventos repetidos. Hooks de jogo não estão conectados, portanto nenhuma construção é bloqueada nesta versão.
- Outbox Windows local: grava evento em arquivo temporário, força o conteúdo ao disco, publica atomicamente, reabre pendências após reinício e sinaliza arquivos temporários interrompidos sem descartá-los; evento permanece até confirmação explícita. Motivo: estabelecer base para sincronização assíncrona posterior. Ainda não foi conectada a MySQL.
- Schema inicial versionado, config exemplo `Enabled=false`, harness de testes e documentação. Motivo: estabelecer artefatos revisáveis sem aplicar migração ou configuração em produção. Esperado: facilitar integração futura controlada.

## [UNDEFINED] — 2026-11-22

Status: **UNDEFINED** — desenvolvimento local; não publicado.

- Parser JSON estrito: valida identidade da instância, LPG, percentual, outbox e blueprints sem duplicidade; a ativação exige snapshot completo e uma evidência interna de hook validado. Motivo: impedir que erro de configuração ou hook ainda não provado habilite bloqueio inseguro. Esperado: o modo seguro permanecer fail-open até comprovação.
- Robustez: preserva reservas de construção em voo ao suspender enforcement e impede que um novo snapshot as substitua antes de serem resolvidas; transferência de propriedade move a contagem e o outbox sinaliza arquivos temporários interrompidos. Motivo: manter contadores coerentes em transições e reinícios.
- Testes ampliados passaram com MSVC C++20, cobrindo parser, instância divergente, reserva de licença compartilhada, limites reduzidos, reatribuição e recuperação do outbox. Isso continua sendo teste do núcleo local, sem validação de hooks, materiais, mods, MySQL ou servidor.
- Snapshot local: adiciona formato JSON versionado com CRC32, teto de 128 MiB, escrita atômica e verificação de identidade/IDs; snapshot reaberto é candidato não validado e temporários interrompidos são sinalizados mesmo sem arquivo final. Motivo: permitir recuperação sem confundir persistência com prova do estado atual do mundo. CRC32 cobre corrupção acidental, não adulteração deliberada.
- Worker de sincronização: envia eventos da outbox fora da thread do jogo e só remove evento depois do sucesso do sink; falhas deixam o evento para nova tentativa. Motivo: separar rede/SQL do caminho de autorização. A semântica é at-least-once; futuro sink deve aplicar idempotência por ID e timeout finito. Sink MySQL e integração Plugin_Init continuam ausentes.
- Configuração: configuração habilitada agora requer caminhos absolutos distintos para `LocalSnapshotFile` e `LocalOutboxDirectory`. Testes de snapshot/corrupção/mismatch, temporário órfão e retry do worker passaram no MSVC C++20; queda de energia real, Ark, MySQL e ambiente de servidor não foram testados.
- Probe ArkServerAPI: adiciona `Plugin_Init`/`Plugin_Unload` e hook observacional do `IsAllowedToBuild`, desativado por padrão; em chamada final executa primeiro o original e registra apenas resultado/ID/SteamID/classe, sem alterar veto ou afirmar que houve colocação. Motivo: obter evidência de chamadas no runtime antes de desenhar enforcement. O DLL compilou/linkou com o SDK local, mas não foi instalado ou executado; timing de materiais e runtime continuam desconhecidos.
- Probe ArkServerAPI: adiciona observação dos callbacks `APrimalStructure.BeginPlay` e `APrimalStructure.Destroyed`, registrando ID e classe antes/depois do ciclo original conforme seguro. Motivo: coletar evidência do ciclo de vida para distinguir atores carregados do save de callback de destruição e apoiar a investigação dos hooks; resultado esperado: logs diagnósticos sem alterar o comportamento do jogo. `BeginPlay` não é tratado como construção e `Destroyed` não é tratado como remoção autoritativa; ambos continuam sem validação em servidor e não habilitam enforcement.
- Configuração do probe: separa `LifecycleObservationEnabled` de `ObservationProbeEnabled`, ambos desativados por padrão. Motivo: impedir instalação acidental de callbacks de alto volume quando só se deseja observar a verificação de posicionamento; resultado esperado: observação do ciclo de vida só ocorre por opt-in explícito e continua sem enforcement.

## Limitações históricas da base anterior (até 0.7-dev)

- Não há DLL de enforcement utilizável; há apenas probe observacional compilável, ainda não executado em servidor.
- Inventário do mundo, atribuição de autoria, hooks de construção/remoção/fusão e segurança pré-consumo não foram comprovados.
- Na base antiga, persistência local e worker genérico existiam sem integração ao scan/ciclo de vida e `/limites` ainda não estava conectado. Consulte o estado 0.9.20-dev no topo para o comportamento implementado e os gates que ainda faltam validar.
- Schema não aplicado; servidor, saves e banco de produção não foram acessados ou alterados.
