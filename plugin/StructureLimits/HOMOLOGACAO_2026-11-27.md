# Atribuição offline — StructureLimits 0.9.2-dev

## Confirmação humana — oitavo AutoCrafter — 29/11/2026

### Rodada seguinte — licença vencida

- Ciclo 5 → 4 → 5: administrador confirmou recolhimento, colocação permitida na vaga liberada, retorno a 5/5 e recusa seguinte preservando os 16 itens no inventário. Fecha a rodada humana de liberação/reposição da vaga do AutoCrafter com licença inativa; não amplia a evidência a outras classes ou ao limite global.

- Etapa 6 → 5: novas capturas mostram LPG 231/1000, AutoCrafter 5/5, licença temporária inativa, inventário com 16 AutoCrafters e mensagem de recusa. O administrador confirmou "tudo preservado", complementando a preservação de itens nas tentativas em 6/5 e 5/5. Confirmadas remoção unitária e recusa no teto primário. A imagem única do inventário não é apresentada como medição automática antes/depois; a retenção é sustentada pela confirmação humana.

- Etapa 7 → 6: administrador recolheu um AutoCrafter; captura mostra LPG 232/1000 e AutoCrafter 6/5. A captura seguinte mantém 6/5, licença inativa e mensagem de cota atingida/posicionamento recusado. Confirmadas redução unitária exibida e recusa acima do primário. A preservação do item nesta tentativa específica ainda não foi informada, nem há imagens de inventário antes/depois dessa etapa.

- O administrador enviou capturas de `/limites` com AutoCrafter 7/5, licença temporária inativa e indicação de preservação das estruturas existentes; inventário com 14 AutoCrafters e mensagem de posicionamento recusado. Confirmou expressamente que não permite colocar e não consome o item. Há uma captura de inventário, portanto a igualdade antes/depois é confirmação humana, não comparação de duas imagens.
- RCON na mesma execução `61420480-4928-4162-B169-69C1CB485EF8`, versão 0.9.10-dev: recusas passaram de 4 para 5; colocações confirmadas permaneceram em 2, nenhuma reserva pendente, runtime/journal saudáveis e fiscalização do AutoCrafter ativa. O par antigo 16/16 do piloto de retenção não é usado como quantidade desta tentativa, que mostra 14 no inventário.
- Uma leitura de status retornou `quota_registry_time_budget` (5.011 µs), com registro de cotas inválido naquele instante. Essa ocorrência deve ser acompanhada; não foi omitida nem tratada como prova de inventário continuamente válido.
- A leitura seguinte voltou a `quota_registry.valid=true` em 2.816 µs; recusas/colocações mantidas em 5/2, zero reservas, fiscalização ativa sem motivo de suspensão. A recuperação foi observada, sem alteração de configuração ou recarga do plugin.

- O administrador confirmou nesta sessão que a tentativa de colocar o oitavo AutoCrafter foi recusada, o item permaneceu no inventário e nenhuma estrutura foi criada.
- Essa confirmação complementa a rodada de LEG 5 + LEE 2. O horário exato da tentativa e as quantidades de itens antes/depois não foram informados; não se atribui automaticamente a essa tentativa um registro RCON anterior de retenção.
- Próxima rodada: conferir a contagem atual e a licença, testar recusa após vencimento preservando estruturas existentes e validar remoção/liberação de vaga. Licença renovada, LPE e homologação geral permanecem pendentes.

## Retomada — inventário certificado e rodada de cota preparada (0.9.5-dev)

- O impedimento real em produção era `quota_registry_time_budget`: a verificação integral encerrava aos 2 ms e mantinha o piloto inativo. Corrigido o relógio ausente na build pendente, compilado com otimização e separado o orçamento de admissão (5 ms, incluindo proprietários) da varredura incremental (2 ms/512 entradas por tick). Exceder o orçamento continua recusando prontidão; não foi removida a conferência integral.
- Também foi corrigido o transporte do certificado. O objeto JSON completo encerrava a conexão RCON; o envelope posicional menor alcançou o handler e foi explicitamente recusado antes do suporte ser implementado. Agora os mesmos 15 campos são expandidos e passam pelas mesmas verificações. O auxiliar versionado [rcon_admin.ps1](tools/rcon_admin.ps1) impõe orçamento conservador de 480 bytes; o máximo exato do transporte nativo não foi determinado.
- DLL final x64/O2 instalada somente no 05, vazio nas verificações antes da aplicação: SHA-256 `8E077AEF9434016593380F9081D3DF57E272F46CA3E3385A96208A1F08B4D477`. A versão continua `0.9.5-dev`. Configuração preservada e cinco processos de jogo mantidos, sem reinicializar mapas. Backups, checkpoint e relatório completos permanecem privados no servidor, em `E:/ARKLAND_Backups/StructureLimits/0.9.5-dev-20261127-cert-rcon`.
- Captura final vinculada à execução `2B916995-6D06-4CBD-9CD2-906E1C9C48F8`, revisão 234: save ASE v11 com 68.881.972 bytes, SHA-256 `05f98d467cde40f8c557208249cbd9c7880932c6052fe1c3bce03ff61c70716d`. Parser fixado e limpo em `1d9a3e2b1a8052fdfc187174edfc920ca53216f3`; auditoria de 104.334 objetos/48.944 registros de ator.
- **234/234 construções correspondentes**, delta XYZ zero, nenhum conflito de identidade/classe/propriedade, nenhum proprietário pendente e nenhum erro de parser. Foram conferidos 221 atores estáticos e 71 atores dinâmicos sem proprietário, preservando suas evidências. `checkpoint_matches=true`, `run_scoped_checkpoint=true`, `activation_blockers=[]`. A existência de mutações nas coleções gerais foi mantida no relatório; a elegibilidade usa comparação independente do save mais registro de ciclo de vida reconciliado, não estabilidade isolada de coleções.
- Submissão RCON aceita: `Inventory certified for this run/revision`. Leitura posterior: `inventory_certificate_state=certified_current`, `complete_inventory=true`, runtime/journal saudáveis, inventário 234. A conferência de 913 referências levou 2.875 µs nessa leitura, com todos os 234 atores com dono conferidos.
- **Fiscalização geral permanece desligada (`enforcement=false`) e o piloto de cota ainda está inativo.** Não houve rodada humana de cota nesta retomada. As provas de retenção da carga anterior não foram restauradas: `proven_blueprints=[]` na leitura final. O próximo passo é o participante entrar com modo criativo desligado e fundações Tek prontas; comprovar a recusa controlada nesta carga e então fazer o ciclo de uma vaga nos modos global e específico, usando o mesmo runtime/certificado enquanto válidos.

### Rodada humana seguinte, sem reinicializar o mapa

1. Participante conecta no 05 com pelo menos cinco fundações Tek no inventário, modo criativo desligado e local de construção válido.
2. Administrador identifica o SteamID conectado e arma uma recusa controlada para o blueprint exato. Participante tenta uma vez, aguarda dois segundos sem manipular o item; RCON deve confirmar `item_preserved` e zero callbacks de colocação após o veto.
3. Administrador inicia `StructureLimits.Quota start <SteamID64> <blueprint de ator Tek> global`. O perfil temporário abre somente uma vaga acima da contagem atual do participante; não modifica o LPG oficial.
4. Participante coloca uma fundação (permitida), tenta a próxima (recusada sem consumo), demole a que foi permitida e coloca novamente (vaga liberada). Remove a fundação do teste ao terminar; administrador confere eventos/contagem e encerra com `StructureLimits.Quota stop`.
5. Repetir o ciclo com `specific` para exercitar o LEG, sem reinstalar ou reiniciar. Certificado, prova do blueprint e saúde devem continuar válidos; qualquer suspensão exige diagnóstico antes de prosseguir.

Essa rodada comprova os dois caminhos de cota exercitados; não equivale à conclusão de licenças, fusões/transferências, integração MySQL/web nem fiscalização geral de todas as classes.

## Preparação 0.9.6-dev e página administrativa

- A correção do administrador foi incorporada: **LPE e LEE ainda não foram testados no jogo**. Também permanecem pendentes cota primária contínua, licença temporária, renovação e vencimento nesta versão. Veto de uso único com item preservado e contagem básica homologados anteriormente não substituem essas provas.
- DLL 0.9.6-dev compilada com `/O2`, SHA-256 `FA528868162789C03F294762CB11E2958817B133193D544624BDBA9E33AA284F`, preparada em `E:/ARKLAND_Backups/StructureLimits/0.9.6-dev-20261127`. **Não instalada nesta etapa:** o administrador continuava conectado no 05. A versão carregada permanece 0.9.5-dev; nenhuma recarga foi imposta ao jogador.
- Na última conferência, runtime/journal da 0.9.5 continuavam saudáveis, `enforcement=false` e o certificado anterior estava em `revision_changed`. Não se reutilizará essa certificação para declarar a execução nova pronta; o inventário será reconciliado e certificado novamente após a aplicação.
- A nova build reúne perfis primários e extras, validade temporária, expiração e renovação, para uma única rodada após a aplicação. O núcleo de teste é isolado por jogador/blueprint, usa 1% temporário nos perfis extras e descarta a licença ao parar/desconectar. Não concede licença comercial nem cobra Âmbares.
- Controles da Minha Área publicados como atualização de homologação sobre a WebStore 1.12.42, SHA-256 `70273A7C69B8DEE83D195B4DD449FB2E6B2C037E3F83E11D27EB110DE979E1E3`. Configuração administrativa de preço e política de licença de 30 dias; LPG/percentual/LEG/LEE por servidor; seleção de blueprint a partir de estruturas observadas; busca por estrutura, tribo e vínculo SteamID registrado. Contratação permanece indisponível durante a homologação e até a sincronização persistente de licenças.
- As configurações preparadas ficam no arquivo privado `structure_limits_control.json` da WebStore, com auditoria/revisão e escrita atômica. Gravar também o arquivo do plugin é opção explícita com backup, verificação de revisão e preservação das demais opções. Salvar não recarrega o plugin nem transforma uma configuração preparada em aplicação confirmada; a confirmação requer estado nativo recente com a configuração efetivamente carregada.
- Conferência local de interface e gravação: LPG 200/25% → LPE 50/capacidade 250; LEG 10/25% → LEE 3; reabrir preservou os valores. Esses números foram usados somente na prévia local e **não configuraram o 05**. Jogador comum não recebeu os controles e a API administrativa retornou 403 na verificação local.
- Pacote congelado conferido contra o módulo e os três arquivos de interface atuais. Em produção: HTML e assets novos disponíveis, rota administrativa recusando requisição anônima, catálogo mestre preservado por hash e cinco processos de jogo mantidos. Backup privado do executável/configuração e SQL de 72.449.983 bytes em `E:/ARKLAND_Backups/StructureLimits/web-controls-20261127`.
- A primeira troca encontrou bloqueio do executável e a versão anterior foi recuperada. A troca final usa espera pela liberação e substituição atômica; a conferência por identificadores ASCII evita falso erro de codificação do PowerShell. A loja respondeu após a aplicação e a página pública confirmou os novos controles.
- Continuam pendentes: instalação do pacote 0.9.6 no 05 vazio, certificação da nova execução, rodada humana completa, fiscalização normal, sincronização MySQL/site e implantação nos demais mapas. Esta atualização de página não equivale à conclusão do plugin.

## Estado 0.9.5-dev — inventário certificado

- Corrigido o erro de compilação no relógio da conferência de atores e recompilado o runtime com `/O2`. Orçamentos separados: censo incremental 2 ms/512 entradas por tick e conferência integral de admissão 5 ms, incluindo atualização de proprietários. Falhas também registram `elapsed_us`; não se aceita inventário parcial por exceder o orçamento.
- DLL final: SHA-256 `8E077AEF9434016593380F9081D3DF57E272F46CA3E3385A96208A1F08B4D477`. Aplicada somente ao 05 após RCON confirmar ausência de jogadores, com mundo salvo, configuração preservada e os cinco processos mantidos, sem reinício de mapa. Backup privado: `E:/ARKLAND_Backups/StructureLimits/0.9.5-dev-20261127-cert-rcon`.
- Execução `2B916995-6D06-4CBD-9CD2-906E1C9C48F8`, revisão 234. Captura com 68.881.972 bytes, SHA-256 `05f98d467cde40f8c557208249cbd9c7880932c6052fe1c3bce03ff61c70716d`, manifestos/revisões conferidos e parser fixado/limpo em `1d9a3e2b1a8052fdfc187174edfc920ca53216f3`.
- Auditoria independente: 104.334 objetos, 48.944 registros de ator, **234/234 construções correspondentes**, delta XYZ zero, zero erros de parser, zero divergências de classe/propriedade/identidade e nenhum impedimento de ativação no escopo auditado. Foram conferidos 221 atores estáticos e 71 atores sem dono na categoria correspondente. A mutação de coleção registrada não foi omitida: a cobertura deste protocolo exige comparação do save e conferência do registro de ciclo de vida.
- O certificado JSON completo encerrou a conexão RCON; o envelope posicional menor chegou ao handler. O protocolo agora expande os mesmos 15 campos antes das mesmas validações. [rcon_admin.ps1](tools/rcon_admin.ps1) conserva o certificado completo, compacta o transporte, limita comandos a 480 bytes e lê a credencial local sem incluí-la na linha de comando.
- **Certificado aceito pelo plugin**, com resposta explícita e leitura posterior `inventory_certificate_state=certified_current`, `complete_inventory=true`, runtime/journal saudáveis. Na leitura: 234 construções, 940 referências percorridas e `elapsed_us=3027`. Atores neutros podem nascer/desaparecer; esses números não são um total permanente do mundo.
- `enforcement=false`, piloto de cota inativo e provas de retenção da carga atual ainda vazias. A próxima rodada humana reúne prova de veto/retenção da fundação escolhida e ciclo de cota global/específica: uma colocação permitida, seguinte recusada com item retido, remoção libera vaga e nova colocação é permitida. Não substituir esse ciclo pela contagem básica de três peças já homologada.
- Ainda faltam fiscalização normal e seus critérios de ativação, homologação de propriedade/tribo/licenças nas integrações reais, sincronização persistente/site e implantação nos demais mapas. A certificação do 05 não conclui essas entregas.

## Evidências no piloto 05

- Antes: runtime 0.9.1-dev saudável, inventário observado de 231 estruturas, sem tribos residentes e sem atribuição de tribo nos registros enquanto não havia jogadores.
- Foram copiadas duas tribos e dois perfis de `Saved/savegame`, conferindo SHA-256 de origem antes/depois e da cópia. Zero erros de parser na revisão fixada `1d9a3e2b1a8052fdfc187174edfc920ca53216f3`. As cópias/manifesto ficam no backup privado `owners-checkpoint-20261127-044359`.
- As duas tribos correspondem ao `TargetingTeam` das 231 estruturas. O índice exportado contém somente as duas fontes necessárias às atribuições de tribo; os perfis não foram transformados artificialmente em tribos solo.
- DLL 0.9.2-dev aplicada somente no 05 após confirmação RCON de ausência de jogadores. SHA-256: `A57879A0A3CE3FC03149F2996F651736C95FD7C2066D95798A6C1B6308E7F27E`.
- Após concluir a varredura com o índice disponível: **231/231 atribuições offline verificadas**, grupos de **227 e 4**, conflitos zero. Todos os IDs anteriores preservados, sem IDs novos. Não houve jogador conectado nessa validação nem reinício dos cinco processos de jogo.
- Runtime/journal saudáveis; `offline_owners.state=verified`. SHA-256 do índice privado: `fb51047e0d8cfc546a6b91a06ff4565547cc54958d24b90d897535a1a39b3965`.
- A primeira leitura após a carga ainda estava numa varredura parcial. A confirmação dos 231 vínculos foi feita posteriormente, na quinta varredura, com snapshot separado `after-complete-owner-scan.json`; reconhecer duas tribos não foi tratado como prova de atualização de todos os registros.

## Validação de implementação

30 funções de teste C++ e 26 testes Python aprovados (mais três subtestes do auditor). Incluem instância/pasta errada, fontes duplicadas, identidade incompatível, revisão do parser, invalidação da evidência, origem nativa retida, verificação SHA-256 em arquivos temporários reais e encerramento do worker. Os arquivos reais do jogo foram apenas lidos/copiados; o teste de alteração de fonte usou arquivos temporários.

## Geração e atualização do índice

[owner_directory.py](tools/owner_directory.py) aceita um checkpoint privado com `manifest.json` e arquivos copiados. Recusa parser diferente/sujo, origem fora da instância, hash/tamanho divergente, ambiguidades e saída que substituiria entradas. Não analisa o diretório vivo. Usa `raw_tribe_id`; o fallback de auto-tribo do parser não é prova de tribo real.

```powershell
python tools/owner_directory.py --checkpoint <copia-privada> --parser-root <parser-fixado> --expected-instance 09THE05 --output <indice-privado.json>
```

`OfflineOwnersFile` é opcional e vazio por padrão. O arquivo produzido é privado e não entra no ZIP experimental. No piloto aponta para o índice dentro da pasta do plugin. O worker confere os hashes das fontes da instância a cada cinco segundos; se mudarem, o índice deve ser reexportado a partir de novas cópias verificadas. A substituição do índice pode ser lida sem reiniciar o mapa. Isso ainda não é um serviço completo de atualização automática das fontes.

## Publicação e conferência após aplicação

A [release 1.12.41](https://github.com/SrLuther/ARKLAND-Multi/releases/tag/v1.12.41) contém o instalador, o changelog desta evolução e o pacote `StructureLimits-0.9.2-experimental.zip`. O ZIP possui configuração desabilitada por padrão e não inclui o índice privado nem arquivos reais de personagens/tribos.

A WebStore foi aplicada e conferida pela API pública e por uma nova página do site, ambas na versão 1.12.41. SHA-256 do executável instalado: `9FFA1783D676ADF295B5414D8187D9E399D4869F1F74D4D3A46ADBDD9B8BF965`. Backup privado do banco antes da aplicação: 72.817.251 bytes; esquema preservado, sem nova migração nesta versão. Gateway online e configuração do chat na revisão 12.

Os cinco processos de jogo presentes imediatamente antes da aplicação continuaram com os mesmos PIDs e caminhos. Na conferência posterior do plugin, após 50 varreduras: runtime/journal saudáveis, 231 atribuições offline, grupos 227/4, conflitos zero e nenhuma diferença no conjunto de StructureIDs em relação à varredura completa homologada. Inventário completo e fiscalização permaneciam desligados.

O empacotamento utilizou a opção explícita de cache incremental do PyInstaller. Os gates do executável congelado aprovaram dependências, histórico até 1.12.41, apresentação online e adiamento dos anúncios diante de público vazio, inclusive com positivo antigo no cache. Nenhum plugin oficial sem alterações foi recompilado.

## Trabalho ainda pendente

`complete_inventory=false` e `enforcement=false` continuam obrigatórios. Atribuição de proprietários não prova cobertura de todas as estruturas: a auditoria anterior ainda apontava 32 atores dinâmicos pendentes, mutações de coleções e cobertura de stasis por validar. Licenças remotas, integração final com a loja, fusão/transferência, decay e veto antes do consumo de materiais continuam pendentes. O caminho solo foi testado no núcleo, não com personagem solo real neste piloto. Recuperação após recarga do plugin foi comprovada; não foi realizado novo reinício completo do servidor.

## Reinicialização autorizada — 0.9.3-dev

- Após a etapa 0.9.2 descrita acima, o administrador autorizou desligar o 05 para instalar a 0.9.3. O mundo foi salvo e o encerramento confirmado por RCON com resposta `Exiting...`. Foi preservado o comando de inicialização em arquivo privado e criada cópia offline do mundo (69.383.352 bytes).
- DLL instalada: `92CB43E0D3BC4F3087B0413184CE6CEEAAF24D01F081E149A4D8AC598C601E29`. Processo do 05 substituído; os outros quatro processos de jogo foram preservados. O plugin carregou e a consulta pública A2S retornou o mapa TheIsland. RCON confirmou runtime/journal saudáveis, quatro varreduras concluídas, 231 estruturas, duas tribos, grupos 227/4, evidências offline verificadas, fila em memória vazia e piloto inativo (`idle`). Nenhuma tentativa foi recusada automaticamente na inicialização.
- A cópia recém-salva, analisada pelo parser fixado, contém 105.119 objetos e 49.309 registros de ator. Houve 231 correspondências com o censo anterior, sem erros de parser, faltantes ou divergências de propriedade/posição. O checkpoint ainda contém 110 atores auxiliares pendentes (108 paredes de horda e dois beaver dams); essa auditoria não declarou completude.
- Na nova partida, todos os StructureIDs dessas 231 construções foram renumerados: a diferença entre conjuntos tem 462 entradas, mas a reconciliação por blueprint/nome de ator/TargetingTeam/OwningPlayerID/tribo/XYZ encontrou 231 correspondências, sem chaves repetidas ou divergências (tolerância 0,05). IDs de execução não podem ser tratados como identidade persistente entre partidas. O snapshot anterior permaneceu candidato não validado e não foi restaurado como contador autoritativo.
- O arquivo atual `ShooterGame.log` permaneceu sem marcador de início durante essa verificação. A prontidão foi comprovada por A2S ativo, RCON, versão da DLL e varreduras concluídas; os logs do ArkApi confirmaram o carregamento da 0.9.3.
- As provas de veto vanilla e de uma fundação S+ foram concluídas nas seções seguintes. Bloqueio geral e inventário completo continuam falsos.

## Veto com retenção — fundação Tek vanilla

- A primeira janela de 120 segundos expirou antes da tentativa. As três colocações relatadas foram permitidas e contabilizadas: grupo do administrador de 227 para 230, ledger geral de 231 para 234, `bypassed=3`, `denied=0` e nenhuma evidência de veto. Esse ensaio expirado não foi tratado como aprovação nem como recusa do piloto.
- Após rearmar, o administrador confirmou a recusa e que o item não foi consumido. A captura RCON privada `after-tek-veto-status.json` confirmou `pilot_state=item_preserved`, `denied=1`, `item_before=19`, `item_after=19`, `placement_callbacks_after_veto=0` e nenhuma reserva pendente. O total observado permaneceu 234; runtime/journal saudáveis.
- Blueprint de ator efetivamente exercitado: `/game/primalearth/structures/tektier/floor_tek.floor_tek`. O comando de item fornecido pelo administrador usa `PrimalItemStructure_TekFloor`; não foi confundido com o caminho do ator.
- Resultado: veto controlado comprovado para essa classe nesta execução, sem reposição artificial do item. Isso não prova cobertura de mods, fiscalização contínua por cota nem completude do inventário. `complete_inventory=false`, `enforcement=false` e `placement.cap_enforcement=false` permanecem explícitos.

## Veto com retenção — fundação metálica S+

- Item selecionado pelo administrador: `PrimalItemStructure_Foundation_Metal`, de Structures Plus. Depois de armar uma nova tentativa, o administrador confirmou visualmente que bloqueou e não consumiu; a captura de tela mantém o stack visível em 10.
- A captura RCON privada `after-splus-metal-veto-status.json` confirmou `pilot_state=item_preserved`, quantidade agregada da classe `item_before=11` e `item_after=11`, `placement_callbacks_after_veto=0`, nenhuma reserva pendente e `denied=2` acumulado (Tek + S+). O método soma os registros da classe em `InventoryItemsField()`, não somente o stack destacado; não se presume a origem da diferença entre o total nativo e o stack visível.
- Blueprint de ator exercitado: `/game/mods/structuresplusmod/structures/foundations/square/metal/bp_foundation_metal.bp_foundation_metal`. A lista de evidências desta execução contém essa classe e a fundação Tek. Total observado 234, runtime/journal saudáveis.
- Resultado: segundo veto controlado comprovado, agora para essa classe do S+, sem reposição artificial. Não habilita fiscalização geral por cota nem certifica outras estruturas S+. Inventário completo e enforcement continuam falsos.

## Próxima reconciliação — 0.9.4-dev

- Solicitado `SaveWorld` no 05, obtida resposta `World Saved`. A cópia privada foi conferida por tamanho, timestamp e SHA-256 da origem antes/depois, além do hash da cópia. Save ASE v11 com 105.927 objetos; SHA-256 `0074a4590b0a3dfbff49e472a771e9a4125941d5098720a7444a01dec0a60f07`.
- Auditor fixado comparou 49.711 registros de ator: **234/234 construções correspondentes**, máximo delta XYZ zero, nenhum erro de parser, conflito de classe/identidade, faltante ou divergência de proprietário. Colapsadas 228 duplicatas idênticas; 221 atores de origem no mapa confirmados.
- Os pendentes deste checkpoint são 51: 21 `ElementWall_Horde`, 28 `ElementWall_Horde_3` e dois `BeaverDam`. São diferentes dos 110 do checkpoint anterior; snapshots não foram mesclados para fingir completude. A comparação foi globalmente reprovada por esses atores e por uma mutação de coleção na varredura capturada, embora as 234 construções correspondam.
- A implementação 0.9.4 acrescenta escopo de execução/revisão, reconciliação das identidades completas do ledger e novas evidências de proveniência. O auditor lista impedimentos sem aceitar uma captura antiga como autoridade para a execução nova. Bloqueio geral continua falso; não há novo teste básico de colocar/remover solicitado ao administrador.
- Compilação completa x64 contra o SDK presente aprovada. DLL instalada: `BBC9B7D13A25545E06B03D3ADEE0E31093DD25CD5401F457A3B860A58739D75E`. Após o administrador desconectar, RCON confirmou o 05 vazio; mundo salvo e DLL/PluginInfo/config/estado/índice anteriores copiados para backup privado. Aplicação por recarga do plugin, sem reinício dos cinco processos de jogo e com hash da configuração preservado.
- Runtime 0.9.4/journal saudáveis; 234 estruturas, grupos 230/4, revisão 234 e revisão aplicada pelo journal 234, `journal_state_revision_match=true`. Primeira varredura completa sem mutação/duplicatas e nenhum proprietário não resolvido. O `run_id` novo invalida autoridade da carga anterior, sem restaurar provas de veto automaticamente.
- A nova captura recusou uma janela com mutações na coleção. Depois, na sexta varredura, zero mutações e reconciliação consistente permitiram a cópia verificada: 69.972.415 bytes, vinculada à execução/revisão atuais. Essa recusa foi observada no ambiente real; não foi contornada alterando flags.
- As 49 paredes de horda referenciam o item vanilla de estacas de madeira, cujo CDO constrói `spikewall_wood`; `matches_item_structure=false` para essas paredes. As duas barragens não têm item consumido. Ambas as categorias continuam sem owner/instigador nativo. Esses fatos foram registrados, sem tratar uma divergência de CDO como prova suficiente para excluir automaticamente um mod.
- Auditoria da captura 0.9.4: save ASE v11, 105.951 objetos e 49.723 registros de ator, SHA-256 `f6095389de678a1ccc99a4c93b9e51005f399775e0be72ffae674b62974cdc94`. `run_scoped_checkpoint=true`, revisão 234, 234/234 correspondências, delta XYZ zero e todas as categorias de conflito/faltante/saúde vazias. Os 51 atores são o único `activation_blocker`; `checkpoint_matches=false`, `complete_inventory=false` e `enforcement=false` permanecem explícitos. Isso valida o escopo e a coerência da captura, não certifica a contabilidade dos atores pendentes.

## Atualização 28/11 — 0.9.10-dev

- Antes da atualização, o censo ativo do 05 confirmou BOT com 231 estruturas: AutoCrafter 5 e Soul Terminal 1. Soul Terminal foi vinculado ao ator residente `/game/mods/dinostorage2/misc/terminal/soulterminalstructure_ds.soulterminalstructure_ds`, corrigindo a configuração nativa e a configuração desejada do painel, sem reinício.
- Testes do núcleo passaram, incluindo a progressão exata LEG 5 / percentual 25%: recusa sem licença, permissão para 6º e 7º, recusa do 8º e expiração preservando as sete estruturas. Isso ainda não constitui homologação humana do LEE.
- DLL 0.9.10-dev compilada e instalada no 05 após SaveWorld e saída normal autorizada. SHA256 `33F0A9AC946BAA29F80E93645C936E939FB7C04E2247AB34EB70E3603CD6F56E`. Configuração preservada. Inicialização solicitada pela tarefa existente; outros quatro processos de jogo preservados.
- Pendentes nesta etapa: prontidão e certificado independente da nova execução; comprovação de retenção após atualização; teste humano de LEE 5 + 2 e controle de mensagens. Licença temporária via RCON não é licença comercial persistida.
### Prontidão confirmada — 28/11/2026 22:31 UTC

05 respondeu por RCON na versão 0.9.10-dev, execução `61420480-4928-4162-B169-69C1CB485EF8`, runtime/journal saudáveis. Auditoria independente do save desta execução conferiu 235/235 estruturas, sem erros do parser, divergências ou bloqueadores; duas barragens de castor verificadas sem proprietário não participam da cota. Certificado nativo `certified_current`, inventário completo. BOT continua com 231 estruturas: cinco AutoCrafters e um Soul Terminal.

Fiscalização do AutoCrafter preparada, ainda aguardando comprovação de retenção da nova DLL (`prepared=true`, `active=false`). Licença temporária aceita e enfileirada para SteamID 76561198171864983 até 2026-11-28 23:00:09 UTC (20:00:09 de Brasília); será aplicada ao motor após a comprovação. LEG 5 e percentual extra 25% preservados. Status confirma intervalo de avisos de dois segundos. Teste humano pendente: primeira tentativa acima de cinco comprova retenção; após dois segundos, com licença ativa, sexto e sétimo devem entrar e oitavo deve ser recusado sem consumir item. LPE e outras classes continuam pendentes de homologação.
### Teste humano LEE em andamento — 28/11/2026 23:54 UTC

Jogador confirmou e mostrou sete AutoCrafters. RCON confirma fiscalização ativa, BOT com 233 estruturas e AutoCrafter 7 (LEG 5 + LEE 2, percentual 25% sem alteração do primário). A retenção da nova DLL foi comprovada: item 16 antes/16 depois, zero callbacks de colocação após veto; duas colocações posteriores foram commitadas. Licença temporária renovada até 29/11 00:14:07 UTC. Ainda falta confirmar com o jogador o veto do oitavo sem consumo e testar retirada/expiração da licença. O chat da captura usou `/licenca`, mas o comando implementado e registrado é `/licencas`; singular permanece texto comum.
