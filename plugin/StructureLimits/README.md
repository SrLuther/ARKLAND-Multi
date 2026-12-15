# ARKLAND Structure Limits

## Estado da integração no checkout atual

O código desta linha inclui o comando de jogador `/limites` e o ledger
observacional. Para disponibilizar o comando, a configuração precisa ter
`Enabled=true` e `LiveInventoryEnabled=true`, identidade do mapa e caminhos
absolutos para snapshot e outbox. A configuração instalada em modo de
observação pode manter `LPG=0`: `/limites` informa que o teto ainda não foi
configurado e mostra somente a contagem observada do jogador/tribo. Isso não
representa cobertura autoritativa nem valida autoria para todas as estruturas.

`PlacementPilotEnabled` e `GeneralEnforcementEnabled` continuam opt-in e
exigem limites configurados. A fiscalização geral ainda depende de certificado
independente, licença persistente íntegra e validação do fluxo de recusa antes
do consumo; uma instalação ou observação bem-sucedida não comprova esses gates.
`StructureLimits.Reload` compara toda a configuração imutável (inclusive flags
de fiscalização e licenças) e só aceita mudanças de LPG, percentual e limites
específicos; uma divergência rejeita a operação e preserva o estado anterior.
O gerenciador cria a configuração inicial observacional, mas este registro de
código não comprova build, instalação ou resposta em runtime nos cinco mapas.
Quando a fiscalização ou o piloto com licença está ativo, `/limites` informa
também a capacidade total LPE/LEE e sua decomposição em limite primário + extra;
sem licença persistente, a resposta mantém explícito que extras não estão
disponíveis.

## Lançamento da licença global — WebStore / Gerenciador 1.12.50

Venda liberada por autorização do administrador: **uma licença por conta Steam,
um vencimento de 30 dias e validade compartilhada pelos cinco mapas**. Renovar
acumula mais 30 dias; não existe contratação separada por mapa. O prazo começa
na contratação. A distribuição e confirmação de recebimento por servidor são
informadas separadamente e não bloqueiam a venda global. Permanecem os controles
de saldo, débito transacional e repetição idempotente da mesma compra.

WebStore 1.12.50 aplicada em produção: API confirmou `sale_available=true`,
botão exibiu `Contratar / renovar por 30 dias` habilitado. Nenhuma compra real
foi feita pelo agente. Gerenciador 1.12.50 inclui a DLL 0.9.20-dev e o indexador
1.0.1; atualização dos mapas restantes será feita pelo administrador no gerenciador.

## Consulta de destino livre — 0.9.20-dev

O WebStore 1.12.49 não copia mais a origem bruta de camas ou outras estruturas.
O botão consulta `StructureLimits.TeleportSpot` com o ID da estrutura e o SteamID
da sessão administrativa. O administrador precisa estar conectado, vivo, a pé e
com colisão ativa no mapa selecionado. A consulta não executa o teleporte.

A DLL usa o ator vivo, procura um ponto a 2–5 metros, verifica piso sob o centro
e quatro bordas e consulta a colisão do personagem no destino. Se não houver
confirmação, a interface não fornece comando. A resposta é vinculada ao mapa,
execução e jogador e só é aceita por dez segundos. Mapas com DLL antiga ficam
sem o botão habilitado, nunca com fallback para a origem da estrutura.

Use o comando recém-obtido imediatamente e a pé. O espaço pode mudar após a
consulta; essa checagem não comprova nem elimina a causa do crash de câmera.
Validação de compilação/integracão não substitui homologação da geometria no ARK.

## Modo contínuo — 0.9.19-dev, 04/12/2026

**Licença persistente e LEE confirmados no ARK:** foi emitida concessão de teste
persistente por 15 minutos, recibo 1 (`grant_test`, preço zero), sem alterar saldo.
Não foi uma compra pelo site: a concessão foi registrada nas tabelas do plugin e
o publicador real do WebStore a projetou para o 05; DLL confirmou revisão 1/hash.
O jogador colocou mais quatro AutoCrafters: cinco primários + ceil(5×75%) = nove.
Journal confirmou quatro `placement_quota_committed`, eventos com sufixos -5/-7/-9/-11
da execução `814853BF-85F2-4155-8208-542925F6EEFA`, todos
`uses_specific_extra=true` e `uses_global_extra=false`. O décimo foi recusado por
`Blueprint-specific capacity exhausted` (-13); retenção confirmou 12/12 e zero
callbacks (-14). Total nativo nove, quatro commits, nenhuma reserva pendente,
fiscalização saudável e duas retenções aprovadas, zero falhas. LEE e sincronização
persistente desta classe estão comprovados; isso não comprova LPE real, checkout
comercial pelo site, renovação no ARK, expiração/revogação desta concessão ou outros
mapas/mods. A concessão expira automaticamente; estruturas existentes são preservadas.
Não repetir a colocação/retirada básica desta classe sem mudança relevante.

**Ensaio humano confirmado no 05:** com cinco AutoCrafters na tribo e sem licença
persistente ativa, a tentativa do sexto foi recusada. Jogador confirmou 16 itens
antes/depois e mostrou a mensagem de cota na captura. O journal confirmou
`placement_limit_denied` com motivo `Active license required for extra capacity`
(evento `814853BF-85F2-4155-8208-542925F6EEFA-3`) e `general_veto_retention`
com 16/16, zero callbacks de colocação e `preserved=true` (evento da mesma execução
com sufixo `-4`). Uma recusa, nenhum commit/reserva pendente, modo geral ativo e
saudável, uma retenção aprovada e zero falhas. O sinal comercial **deste mapa**
passou a true. Isso comprova o caminho sem licença do modo contínuo; não representa
compra/liberação global, licença persistente com extras no ARK ou homologação dos
outros mapas. Não repetir esse ensaio sem mudança relevante.

**Aplicação confirmada no 05:** 0.9.19-dev, 259 estruturas, 75%, runtime/journal
saudáveis e licença persistente confirmada. Auditoria independente da execução
`814853BF-85F2-4155-8208-542925F6EEFA` conferiu 259/259, zero erros de parser,
divergências ou bloqueadores. Certificado aceito e modo geral ativado automaticamente:
`enforcement=true`, `general_enforcement.active=true`, escopo
`all_players_all_blueprints`. Pilotos continuam desligados; nenhuma licença real
emitida/cobrada. Nenhum servidor foi desligado por esta aplicação.

SHA-256 instalado: `BC43CF3B1A91C89B0965FBDF58564BEEE165F42774061F99BD719DF33CA17957`.
Backups/recibos: `E:/ARKLAND_Backups/StructureLimits/general-0.9.19-20261204`.
Na validação inicial o sinal comercial permaneceu falso, sem interação do jogador;
o ensaio posterior acima conferiu a retenção. Não se declara homologação completa
do ARK nem liberação dos demais mapas.

Validação financeira adicional no **MariaDB do host, em tabelas TEMPORARY da
conexão privada**: compra, replay idempotente, renovação, expiração, isolamento de
conta, revogação, projeção, rollback financeiro e recusa por saldo insuficiente
aprovados. Cada checkout verificou mesma sessão física e as cinco tabelas temporárias;
reconexão proibida. Nenhum saldo/licença/tabela de produção recebeu escrita. Encerrar
a conexão descartou as fixtures. Suíte C++ aprovada, incluindo o monitor de recusas
e recuperação do journal após bloqueio real de handle Windows.

`GeneralEnforcementEnabled=true` seleciona fiscalização das **cotas reais** para
todos os jogadores e classes, separada dos pilotos temporários. Exige plugin e
observação ativos, licença persistente habilitada/saudável e certificado independente
do inventário da execução. O modelo distribuído continua desligado. A ativação
aguarda o certificado; não transforma contagem observada em autoridade.

Com o modo ativo, todas as colocações passam por reserva/commit/cancel do motor,
incluindo classes sem LEG. LPG/LPE e LEG/LEE usam a configuração oficial; 75% é
arredondado para cima, preservando LEE explícito. O extra é compartilhado pelo
proprietário/tribo, mas cada jogador precisa da própria licença. O modo geral usa
somente a projeção persistente, sem concessões temporárias de piloto.

Cada recusa real captura quantidade antes da chamada original, exige fronteira
de item verificável e audita retenção/callback após dois segundos. Repetições não
adiam a conferência. Não é necessário armar um teste por jogador/blueprint. Falha
de fonte, identidade ou retenção suspende a fiscalização, preserva construções e
publica o motivo. Um timeout da conferência recusa a tentativa sem liberar as
seguintes. Suspensão não religa sozinha com um inventário antigo: reconciliar e
usar `StructureLimits.Enforcement start`; `stop` encerra o modo. Nova carga ainda
precisa de auditoria independente desta execução, realizada por ferramentas.

`placement.general_enforcement` diferencia habilitado, solicitado, ativo, motivo
de espera, verificações pendentes e retenções aprovadas/falhas. O sinal comercial
depende de recusa real conferida; habilitar o modo por si só não libera cobrança.
Uma auditoria unitária/simulada não é apresentada como retenção comprovada no ARK.

O journal agora repete a troca atômica diante de leitores Windows que não permitem
exclusão do handle e recupera saúde após falha transitória de I/O. Eventos/estado
ficam retidos para nova tentativa. Descarte por overflow ou erro estrutural continua
fatal; não é apagado por uma gravação posterior. Status inclui último erro e contador
de falhas de I/O. O teste abre o arquivo sem FILE_SHARE_DELETE e confere a recuperação.

## Continuidade em 03/12/2026 — 0.9.18-dev no 05

Percentual extra alterado por solicitação do administrador para **75% nos cinco
mapas**, preservando LPG, LEG e todos os LEE explícitos. Arquivo, configuração
salva do painel e runtime confirmaram 75% via `StructureLimits.Reload`, sem
reinício. LPG 2.500 corresponde a LPE 1.875 e capacidade 4.375. Configurações dos
mods, inclusive os tetos próprios do SeedFarm, não foram alteradas.

No 05, sincronização persistente habilitada e confirmada por revisão/hash, com
política `confirmed_until_expiry`. Nenhuma licença foi emitida ou cobrada. A tarefa
de distribuição automática nos demais mapas foi desativada a pedido de parada
do administrador e permanece desativada.

O OwnerIndexer **1.0.1** corrige a ausência válida de TribeId em um perfil ASE solo.
Após validar o executável com cópias dos cinco arquivos de proprietário, a projeção
passou a reconhecer um solo e duas tribos. As quatro fundações antes sem dono
receberam atribuição pelo perfil real; saves e processos de jogo preservados.
28 testes do auxiliar aprovados. SHA-256 do auxiliar:
`235643F215C568875522AF554ECF2B4EA31419807D8AE501C4301326B3EC8059`.

Auditoria independente da carga 0.9.17-dev: **259/259 estruturas correspondentes**,
zero erros de parser, divergências ou bloqueadores. A DLL recusava o registro do
certificado porque PlacementPilotEnabled estava desligado. A 0.9.18-dev remove
esse acoplamento: certificação continua exigindo as provas independentes e saúde
do runtime/journal, sem habilitar piloto ou fiscalização. DLL compilada e aplicada
somente no 05 por recarga, com configurações/processos preservados. SHA-256:
`BD2A5503AC264C513768BA3F449536E09218FB86ADB007077CB623D2B17F6272`.
A auditoria da nova carga foi refeita com seu próprio run_id
`7748A583-69DE-4442-B041-6C4A130E55D3`: 259/259 correspondências, zero erros,
divergências ou bloqueadores. Certificado **aceito** com PlacementPilotEnabled
desligado: `certified_current`, `complete_inventory=true`, zero donos não resolvidos.
O certificado anterior não foi reutilizado como autoridade. Fiscalização geral e
contratação comercial continuam pendentes; a correção não representa sua conclusão.

Backups e recibos privados:
`E:/ARKLAND_Backups/StructureLimits/owner-indexer-1.0.1-20261204`.

## Continuidade em 03/12/2026 — 0.9.17-dev aplicada em 03 e 05

Atualização remota concluída por SSH em 03/12 às 22:47 (Brasília): WebStore
1.12.47 em execução, migração 002 aplicada e ambas as tabelas InnoDB conferidas.
Backup integral do banco (80.125.418 bytes), executável anterior e cópias por mapa
preservados no host em `E:/ARKLAND_Backups/StructureLimits/release-1.12.47-20261203`.
Nenhuma licença emitida nem cobrança realizada durante a aplicação.

DLL 0.9.17-dev recarregada e saudável em 05 e 03, que estavam vazios. Nenhum
processo de mapa foi encerrado ou reiniciado; configurações e catálogo preservados.
01/02/04 permanecem em 0.9.16-dev com jogadores. A tarefa
`ARKLAND-StructureLimits-Update-0.9.17-20261203` verifica mapas vazios a cada dois
minutos por um dia, sem desligar servidores; seu recibo `plugin-rollout-status.json`
registra o andamento. O 05 está disponível para o ensaio humano de `/limites`,
colocação/remoção e conferência do painel. Bloqueios gerais continuam desligados.

SHA-256 do WebStore instalado:
`4A82EB9E0938D13CBAE1C00D263A14093297B048F8FDA47ACB91FD637BC6A0B7`.
Versão pública 1.12.47, rejeição de compra anônima e espelhamento apenas do robô
foram conferidos. API autenticada consulta a licença persistente e lista impedimentos
por mapa. Venda continua indisponível pelos requisitos abaixo; implantação não
equivale a homologação comercial.

A licença comercial antes não tinha implementação: o site retornava sempre
`sale_available=false`/`license=null`, e o jogo tinha apenas concessões temporárias
de homologação. A implementação agora inclui:

- compra/renovação de 30 dias por SteamID com débito condicional, recibo idempotente,
  validade acumulada e ledger financeiro na mesma transação;
- revogação administrativa persistente, sem remover construções;
- exportação atômica por mapa, worker da DLL sem SQL/disco na decisão de construir,
  validação de instância/hash/tipos e rejeição de retrocesso na mesma execução;
- leitura após reinício, atualização de validade no núcleo e suspensão da
  fiscalização afetada quando a fonte de licenças não puder ser validada;
- confirmação de revisão/hash pelo jogo e motivos concretos por mapa na interface.
  Repetir uma contratação após falha de conexão consulta o mesmo recibo.

A fonte financeira é o banco da Web Store; os arquivos nativos são projeções
reconstruíveis. Não se atribui autoridade à contagem observada nem se ativa a
fiscalização pela simples presença de uma licença. Uma licença registrada no banco
é mostrada separadamente da confirmação de ativação nos mapas.

### O que ainda impede concluir e liberar a venda

1. Concluir a distribuição da DLL em 01/02/04 quando estiverem vazios. A migração
   [002_persistent_licenses.sql](migrations/002_persistent_licenses.sql) e o backend/UI
   já foram aplicados. Não há DDL na inicialização da DLL nem criação implícita de
   tabelas durante a contratação; engines não transacionais são recusadas.
2. Confirmar a política offline. O código oferece opt-in
   `LicenseOfflinePolicy="confirmed_until_expiry"`: uma validade já confirmada
   continua até vencer quando o publicador estiver indisponível; revogações são
   recebidas quando a sincronização retorna. Não foi inventado um TTL comercial.
   Essa política precisa ser escolhida antes de habilitar o opt-in. O modelo
   continua desabilitado; a outra política consultada ainda não está implementada.
3. No 05 já atualizado, configurar `PersistentLicensesEnabled=true`
   e `PersistentLicensesFile` com o caminho absoluto de `licenses.json` dentro da
   pasta do plugin. O publicador web somente escreve nesse destino registrado.
   Alterações desse opt-in exigem nova carga da DLL, não apenas `Reload` dos limites.
4. Fazer auditoria/certificação do inventário **da execução atual** por mapa e
   homologar retenção, primário, LPE/LEE, expiração/revogação, reconexão e reinício
   com a nova integração. Os testes locais não substituem esse ensaio no ARK.
5. Concluir a fiscalização geral: o runtime atual fiscaliza escopos controlados
   de blueprint e continua declarando `general_enforcement=false`. Portanto,
   não se vende uma promessa de extras globais com base apenas no piloto de uma
   classe. A interface informa esse impedimento em vez de um bloqueio fixo genérico.
6. Integrar o histórico de movimentações de 30 dias/outbox ao site, concluir a
   sincronização remota de contadores e homologar fusão/transferência de propriedade,
   decay, cobertura de mods/stasis e recuperação diante de falhas.

O worker lê arquivos locais confiados à administração do host. SHA-256 detecta
corrupção e vincula a confirmação ao conteúdo; não substitui controle de acesso ao
diretório. A proteção contra retrocesso é por execução. Restaurar um backup antigo
de `licenses.json` com o publicador desligado não é um procedimento de recuperação:
após restauração, reconstruir a projeção a partir do banco antes da fiscalização.

Antes da aplicação, a consulta ao site encontrou 0.9.16-dev nos cinco mapas,
todos com `complete_inventory=false`, `uncertified` e `enforcement=false`.
A aplicação preservou os bloqueios desligados e não emitiu certificados.

Validação local desta preparação: 41 testes Python selecionados, seis testes
JavaScript e suíte standalone C++ aprovados; DLL 0.9.17-dev compilada. SHA-256
da DLL final: `42A9B4C4795C9711FE1945671FBB64611E92514167EF80FB475F93C4C5A85571`.
Inclui concorrência/repetição, renovação acumulada, rollback financeiro, isolamento
de contas, revogação, confirmação por mapa e recuperação da projeção após nova carga.
MariaDB e o caminho de colocação no ARK ainda exigem validação integrada; os testes
financeiros desta rodada utilizaram SQLite isolado, sem tocar no banco real.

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
