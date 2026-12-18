---
description: Identidade e prontidão do piloto StructureLimits após reinicializações do ARK.
applyTo: 'plugin/StructureLimits/**'
---

## Learnings

### LEG salvo não representa fiscalização ativa

Configurar/recarregar um LEG não ativa o gate de colocação. Antes de informar bloqueio ativo, confira certificado da execução atual, comprovação de retenção da classe e `placement.scoped_enforcement.active`; `prepared=true` ainda aguarda a primeira tentativa real. A fiscalização contínua por classe deve valer para todos os jogadores, manter a contagem de colocações de outras classes e sobreviver à desconexão do participante da comprovação.

### Catálogo de tipos residente é evidência de classificação

O save pode preservar criaturas sem representante vivo no momento do censo; a passagem incremental pelos objetos/CDOs já residentes fornece seus fatos SDK sem carregar assets nem adicioná-los à contagem. Colisões de nomes curtos de classes ausentes tanto do save quanto do ledger devem permanecer nos diagnósticos, mas não invalidar estruturas sem relação com elas; colisões de classes efetivamente usadas continuam bloqueantes. No 05, isso permitiu conferir 243/243 estruturas e manteve oito colisões de assets sazonais não usados explicitamente registradas.

### Recarga de configuração é distinta da troca de DLL

O usuário exige `StructureLimits.Reload` equivalente a `Shop.Reload`, disponível com jogadores conectados: nunca implemente esse botão por `plugins.unload/load`, exigência de servidor vazio ou reinicialização. Leia/valide o arquivo num worker e aplique os limites no tick, preservando inventário, identidade de execução, licenças e certificado; confirme o request_id aplicado em vez de tratar o aceite RCON como sucesso. A instalação de uma DLL nova continua sendo uma operação distinta da recarga de configuração.

### SteamID deve resolver a tribo antes de filtrar estruturas

Estruturas tribais podem ter SteamID vazio mesmo com propriedade válida. Na busca administrativa, resolva SteamID → jogador → tribo do mesmo servidor, usando o jogador conectado ou um perfil ASE estável confirmado pela lista de membros do arquivo da tribo; mostre nome/ID da tribo e todas as estruturas dela. Filiação não comprova autoria individual, e vínculos históricos do banco devem ser identificados como último vínculo sincronizado.

### StructureID é identidade de execução, não presumir persistência entre partidas

Na reinicialização do 05 de 27/11/2026, as 231 construções corresponderam integralmente por blueprint, nome de ator, TargetingTeam, OwningPlayerID, tribo e XYZ, mas todos os StructureIDs foram renumerados (462 diferenças entre os dois conjuntos de IDs). Uma recarga de DLL no mesmo processo pode preservar esses IDs; uma reinicialização completa exige nova reconciliação e não deve ser reportada como perda/ganho de construções só pela diferença numérica. Para persistência e ingestão futuras, delimite IDs pela época de execução e mantenha snapshots anteriores como candidatos não validados; não restaure autoridade por ID isolado.

### Totais estáveis e snapshots coalescidos não certificam uma revisão

Na comparação seguinte, as 234 construções corresponderam ao save, mas a varredura capturada tinha uma mutação de coleção; o antigo contador de estabilidade ainda aumentava porque comparava apenas ID/classe/time/jogador. Compare identidade física e atribuição completas, invalide estabilidade quando a coleção mudar e mantenha a ausência de um ator em scan parcial sem interpretá-la como remoção. Como o worker coalesce metadados e deltas separadamente, publique a revisão aplicada aos registros e recuse auditoria se ela divergir da revisão do estado; vincule o manifesto da cópia ao `run_id` e à revisão conferidos antes/depois, sem transformar uma coincidência de contagens em autoridade para bloquear.

### Prontidão precisa de fonte ativa

O arquivo atual ShooterGame.log permaneceu vazio nessa partida, mesmo com A2S público respondendo TheIsland e RCON informando runtime/journal saudáveis, 231 estruturas e varreduras estáveis. Não dependa exclusivamente de um marcador nesse arquivo para declarar prontidão: confira a instância/processo correto, resposta ativa de A2S e RCON, versão do plugin e varredura concluída.

### Certificado completo e envelope RCON têm formatos distintos

No piloto 05, enviar o certificado JSON completo encerrou a conexão RCON; o envelope posicional menor chegou ao handler, que o recusou explicitamente antes de receber suporte a esse formato. Preserve o certificado completo e use `plugin/StructureLimits/tools/rcon_admin.ps1` para enviar os mesmos 15 campos numa ordem fixa, com orçamento conservador de 480 bytes por comando; não remova hashes, escopo ou validações para encurtar a mensagem. Confirme a resposta de aceitação e `inventory_certificate_state=certified_current`: conexão estabelecida, comando enviado ou contagem estável não provam certificação.

### Orçamentos de varredura e admissão são separados

A varredura incremental conserva 2 ms/512 entradas por tick; a validação integral de admissão tem limite de 5 ms, incluindo a atualização de proprietários, e publica `elapsed_us` também em falhas. Ao alterar o relógio, confira o contexto das duas rotinas: trocar a ocorrência errada de `deadline` pode aumentar o custo de todos os ticks sem corrigir o veto de cota. Exceder o orçamento deve suspender o piloto, nunca certificar uma conferência parcial.

### Validação de implantação no Windows PowerShell 5.1

Scripts UTF-8 sem BOM executados por `powershell.exe -File` podem interpretar incorretamente literais acentuados. Use identificadores ASCII e hashes para conferir HTML/artefatos, ou grave o script explicitamente com BOM antes de comparar texto em português. Após parar a tarefa da WebStore, aguarde a liberação do executável; prepare o arquivo no mesmo volume e troque-o atomicamente, preservando a cópia anterior e religando a tarefa mesmo quando a substituição não chegou a ocorrer.
