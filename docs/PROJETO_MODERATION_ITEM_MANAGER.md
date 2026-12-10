# ARKLAND — Gerenciamento de Itens | Plugin Moderation
**Módulo:** ItemManager
**Plugin principal:** Moderation
**Plataforma:** ARK: Survival Evolved (ASE)
**Tecnologia:** C++ / ArkServerAPI
**Versão da especificação:** 1.0
**Situação:** Planejamento e definição de requisitos

---

# 1. Objetivo do projeto
Desenvolver um sistema completo de gerenciamento das propriedades dos itens existentes nos servidores de ARK: Survival Evolved da ARKLAND, integrado ao plugin Moderation e ao painel administrativo do site oficial.

O sistema deverá permitir que a administração personalize individualmente as propriedades dos itens, utilizando seus respectivos Blueprints como identificadores técnicos, sem exigir a instalação de mods adicionais pelos jogadores.

O projeto deverá contemplar:

- Gerenciamento centralizado das propriedades dos itens.
- Configurações independentes por servidor.
- Configurações compartilhadas entre múltiplos servidores.
- Compatibilidade com itens vanilla e itens provenientes de mods.
- Catálogo próprio de itens da ARKLAND.
- Identificação automática de itens.
- Cadastro manual de Blueprints.
- Importação de configurações em massa.
- Participação da comunidade por meio de relatórios enviados diretamente pelo jogo.
- Análise, aprovação, recusa e recuperação de relatórios.
- Histórico de alterações administrativas.
- Aplicação dinâmica das configurações, quando tecnicamente possível.
- Preservação da integridade dos itens existentes.
- Possibilidade de restauração das propriedades originais.
- Expansão modular para novas funcionalidades.
O sistema deverá reduzir progressivamente a dependência de plugins externos responsáveis pela personalização dos itens.

---

# 2. Integração com o plugin Moderation
O ItemManager deverá ser desenvolvido como um módulo interno do plugin Moderation, não como um plugin independente.

A arquitetura do Moderation deverá contemplar inicialmente:

- Núcleo compartilhado.
- Módulo TribeNotifications — Notificações de Tribos.
- Módulo ItemManager — Gerenciamento de Itens.
- Estrutura preparada para futuros módulos administrativos.
O ItemManager deverá reutilizar, sempre que possível, os recursos já existentes no Moderation e na infraestrutura da ARKLAND.

Entre os recursos compartilhados estão:

- Comunicação com o banco de dados.
- Identificação dos servidores.
- Identificação dos jogadores.
- Controle de permissões.
- Comunicação com o site.
- Registro de logs.
- Auditoria administrativa.
- Gerenciamento de configurações.
- Tratamento de erros.
Os módulos deverão possuir independência funcional. Uma falha operacional no ItemManager não deverá interromper o funcionamento do sistema de Notificações de Tribos, sempre que o isolamento técnico permitir.

Não modificar desnecessariamente as funcionalidades existentes do Moderation.

---

# 3. Propriedades gerenciáveis
O ItemManager deverá ser projetado como um gerenciador completo de propriedades dos itens, permitindo a implementação gradual de novas funcionalidades.

## 3.1. Empilhamento

- Quantidade máxima por pilha.
- Comportamento de empilhamento.
- Tratamento dos multiplicadores de stack existentes no servidor.

## 3.2. Peso

- Peso por unidade.
- Peso total da pilha completa.
- Possibilidade de configurar itens sem peso.
- Cálculo automático do peso unitário.

## 3.3. Consumo e utilização

- Cooldown entre utilizações.
- Restrições de utilização.
- Outras propriedades relacionadas ao consumo.

## 3.4. Conservação

- Tempo de apodrecimento.
- Multiplicadores de conservação.
- Outras propriedades relacionadas à deterioração dos itens.

## 3.5. Fabricação

- Tempo de fabricação.
- Quantidade produzida.
- Custo de fabricação.
- Ingredientes necessários.
- Restrições de fabricação.

## 3.6. Equipamentos

- Durabilidade.
- Resistência.
- Atributos adicionais.
- Propriedades específicas de equipamentos.

## 3.7. Armas e munições

- Dano.
- Capacidade de munição.
- Cadência.
- Propriedades específicas de armas e munições.

## 3.8. Armaduras

- Proteção.
- Durabilidade.
- Isolamento térmico.
- Demais atributos disponíveis.

## 3.9. Armazenamento e transferências

- Restrições de armazenamento.
- Restrições por tipo de inventário.
- Restrições por estrutura.
- Restrições de importação e exportação.
- Restrições de transferência entre servidores.

## 3.10. Expansão
A arquitetura deverá permitir adicionar novas propriedades sem exigir a reconstrução completa do módulo, do banco de dados ou da interface administrativa.

Todas as propriedades deverão passar por validação técnica antes da implementação.

A existência de uma propriedade nesta especificação representa o escopo pretendido do projeto, não uma garantia de que ela possa ser modificada exclusivamente por meio da ArkServerAPI.

Propriedades tecnicamente indisponíveis deverão ser documentadas e não poderão ser apresentadas como funcionais.

---

# 4. Independência das propriedades
Cada propriedade deverá possuir controle individual.

A administração não deverá ser obrigada a preencher todas as propriedades de um item para realizar uma personalização.

Por exemplo, deverá ser possível alterar exclusivamente:

- O tamanho da pilha.
- O peso.
- O cooldown.
- O tempo de apodrecimento.
- O custo de fabricação.
As propriedades não personalizadas deverão preservar o comportamento efetivo definido pelo jogo, pelo mod ou pelas configurações existentes que não estejam sendo substituídas pelo ItemManager.

O sistema deverá distinguir:

- Propriedade não configurada.
- Propriedade configurada com valor zero.
- Propriedade configurada com valor personalizado.
- Propriedade não aplicável ao item.
- Propriedade tecnicamente indisponível.
Não utilizar automaticamente o valor zero para representar informações ausentes.

---

# 5. Sistema de configuração de peso
O ItemManager deverá disponibilizar três modalidades de configuração.

## 5.1. Peso unitário
A administração informa diretamente o peso de uma unidade do item.

O peso total da pilha será calculado multiplicando o peso unitário pela quantidade presente.

## 5.2. Peso da pilha completa
A administração informa o peso desejado para uma pilha contendo sua quantidade máxima.

O sistema deverá calcular automaticamente o peso unitário.

**Fórmula:**

Peso unitário = Peso da pilha completa ÷ Quantidade máxima da pilha.

Exemplo:

- Quantidade máxima: 50.000 unidades.
- Peso da pilha completa: 0,001.
- Peso unitário calculado: 0,00000002.
O sistema deverá preservar a maior precisão numérica tecnicamente possível.

A interface administrativa deverá apresentar o peso unitário resultante e o peso estimado da pilha completa antes da aprovação.

O cálculo deverá considerar o limite efetivo de empilhamento do servidor de destino.

## 5.3. Sem peso
Permitir que a administração configure peso zero, quando suportado pelo jogo.

## 5.4. Alteração posterior do stack
Quando o item estiver configurado na modalidade de peso da pilha completa e sua quantidade máxima for alterada, o peso unitário deverá ser recalculado automaticamente.

Quando estiver configurado na modalidade de peso unitário, o peso unitário deverá permanecer inalterado.

## 5.5. Precisão e limitações
Validar:

- Precisão numérica suportada pela Unreal Engine.
- Multiplicadores de peso existentes.
- Multiplicadores de stack.
- Diferenças entre peso calculado e peso efetivamente utilizado pelo jogo.
- Comportamento em inventários de jogadores, criaturas e estruturas.
Não garantir precisão absoluta quando houver limitações internas do motor do jogo.

---

# 6. Catálogo inteligente de itens
Criar um catálogo centralizado dos itens identificados nos servidores da ARKLAND.

O catálogo deverá utilizar um modelo híbrido de alimentação.

## 6.1. Identificação automática
O plugin deverá identificar automaticamente os itens disponíveis ou encontrados durante a execução do servidor, conforme os mecanismos tecnicamente disponíveis.

Sempre que possível, registrar:

- Nome original do item.
- Blueprint Path completo.
- Classe do item.
- Mod de origem.
- Categoria.
- Propriedades identificadas.
- Servidor.
- Mapa.
- Data da primeira identificação.
- Data da última identificação.
A descoberta automática deverá ocorrer de maneira controlada, evitando processamento excessivo durante a execução do servidor.

Não realizar varreduras completas e recorrentes de todos os inventários sem justificativa técnica.

A identificação automática não deverá modificar as propriedades dos itens.

## 6.2. Cadastro manual
Permitir que a administração cadastre itens informando manualmente seus Blueprints.

O sistema deverá permitir:

- Informar o Blueprint Path.
- Definir um nome administrativo.
- Selecionar os servidores relacionados.
- Solicitar a validação do Blueprint.
- Consultar as propriedades disponíveis.
- Configurar personalizações.
O cadastro manual não deverá ser considerado validado até que sua existência e compatibilidade sejam confirmadas pelo servidor correspondente.

## 6.3. Importação em massa
Permitir a importação de listas contendo múltiplos itens.

Preparar suporte para formatos como:

- JSON.
- CSV.
- Listas de Blueprint Paths.
- Configurações compatíveis do Game.ini.
- Outros formatos que possam ser implementados posteriormente.
Antes da importação definitiva, apresentar uma prévia contendo:

- Itens identificados.
- Itens já cadastrados.
- Blueprints inválidos.
- Configurações conflitantes.
- Propriedades reconhecidas.
- Propriedades não suportadas.
A importação não deverá sobrescrever configurações existentes silenciosamente.

## 6.4. Contribuição da comunidade
O catálogo também deverá ser alimentado pelos relatórios de itens encaminhados pelos jogadores diretamente pelo jogo.

A identificação de um item por meio de relatório poderá criar ou complementar seu registro no catálogo.

Entretanto, o envio de um relatório não deverá ativar automaticamente qualquer personalização.

---

# 7. Sistema de relatórios de itens pela comunidade
Criar um mecanismo que permita aos jogadores contribuir diretamente com a identificação de problemas relacionados às propriedades dos itens.

O objetivo é permitir que a comunidade informe à administração situações como:

- Peso excessivo.
- Quantidade máxima por pilha inadequada.
- Cooldown incorreto.
- Tempo de apodrecimento inadequado.
- Problemas de fabricação.
- Propriedades inconsistentes.
- Necessidade de ajustes específicos.
O jogador não precisará conhecer o Blueprint do item ou suas propriedades técnicas.

---

# 8. Comando de relatório dentro do jogo
Implementar o seguinte comando no chat:

`/item`

O comando deverá estar disponível para todos os jogadores.

## 8.1. Seleção pela barra rápida ou pelo inventário pessoal

Sem argumentos, `/item` analisa somente o slot 1 da barra rápida (primeiro espaço, índice interno 0). Quando o espaço estiver vazio ou inválido, o plugin não escolhe outro item automaticamente.

Para buscar no inventário pessoal, digite `/item` seguido de uma a quatro letras do início do nome. A busca ignora espaços: `/item set`, `/item setf` e `/item set f` encontram Set Fragments. `/item subs` encontra Substrato Absorvente inclusive quando o servidor estiver em inglês. Pilhas da mesma classe aparecem uma vez. Se houver várias opções, o plugin mostra uma lista privada e aguarda o número por até 60 segundos. Depois de identificar o item, inicia outro prazo de 60 segundos para a descrição privada. Use `/item cancelar` em qualquer etapa. A busca não consulta baús ou criaturas e não move nem consome itens.

A quantidade registrada é a da instância selecionada, sem somar outras pilhas. O limite de empilhamento é consultado no jogo: acima de 1 significa empilhável, 1 significa não empilhável e limite indisponível não gera classificação. A categoria ou a quantidade atual do item não determina se ele empilha. Itens não empilháveis também podem ser reportados quando o jogo permite colocá-los no slot.

## 8.2. Coleta inicial
Após selecionar o item, o plugin coleta imediatamente suas informações técnicas.

A coleta deverá ocorrer antes da solicitação da descrição do problema.

As informações coletadas deverão permanecer temporariamente armazenadas durante a sessão de envio.

## 8.3. Preservação do item
O procedimento deverá ser exclusivamente informativo.

O plugin não deverá:

- Consumir o item.
- Remover o item.
- Transferir o item.
- Alterar sua quantidade.
- Modificar suas propriedades.
- Alterar sua durabilidade.
- Interferir em seu funcionamento.
O jogador continuará possuindo o item normalmente.

---

# 9. Sessão interativa de descrição
Após coletar as informações técnicas, o plugin deverá solicitar que o jogador descreva o problema identificado.

Exemplo:

> [Moderation] Item identificado: Magic Fragment.
> 
> Descreva o que você considera incorreto neste item ou qual ajuste considera necessário.
> 
> Você tem até 60 segundos para enviar sua descrição.

## 9.1. Prazo
O jogador terá até 60 segundos para escrever e enviar sua descrição pelo chat.

A contagem deverá iniciar após o envio da solicitação de descrição.

## 9.2. Captura da mensagem
A próxima mensagem textual válida enviada pelo jogador durante a sessão deverá ser capturada pelo plugin e utilizada como descrição do relatório.

A mensagem deverá ser associada exclusivamente às informações coletadas na sessão daquele jogador.

O sistema deverá manter sessões independentes, permitindo que múltiplos jogadores encaminhem relatórios simultaneamente.

## 9.3. Privacidade
A mensagem utilizada como descrição do relatório não deverá ser distribuída para:

- Chat público.
- Chat global.
- Chat de tribo.
- Discord.
- Outros jogadores.
O plugin deverá integrar-se adequadamente ao sistema de Chat Global da ARKLAND, garantindo que a mensagem seja interceptada antes de qualquer encaminhamento público.

Comandos administrativos ou outros comandos de chat não deverão ser interpretados automaticamente como descrição do problema.

## 9.4. Expiração
Caso o jogador não encaminhe a descrição dentro de 60 segundos, cancelar a sessão sem gerar um relatório definitivo.

Informar:

> [Moderation] O prazo para descrever o problema expirou. Execute /item novamente para iniciar um novo relatório.
Após o encerramento da sessão, o chat deverá retornar imediatamente ao comportamento normal.

## 9.5. Cancelamento
Como mecanismo complementar, disponibilizar:

`/item cancelar`

O comando deverá encerrar a sessão atual sem registrar o relatório.

A desconexão do jogador também deverá cancelar a sessão temporária.

## 9.6. Sessões simultâneas
Não permitir que o mesmo jogador mantenha múltiplas sessões de relatório abertas simultaneamente.

Caso execute novamente o comando durante uma sessão ativa, informar que existe uma coleta em andamento.

---

# 10. Confirmação do envio
Após receber a descrição, o sistema deverá encaminhar o relatório completo ao armazenamento central.

Somente após confirmar que o relatório foi registrado com sucesso, enviar uma mensagem privada ao jogador.

Exemplo:

> [Moderation] Seu relatório sobre o item Magic Fragment foi encaminhado para verificação da administração.
> 
> Agradecemos sua contribuição para a melhoria da ARKLAND!
Caso ocorra uma falha de comunicação ou armazenamento, informar que o relatório não pôde ser encaminhado.

Não apresentar uma confirmação de sucesso quando o registro não tiver sido efetivamente realizado.

## 10.1. Limitação das notificações
Nesta versão, o jogador receberá apenas a confirmação imediata do envio.

Não implementar notificações posteriores relacionadas a:

- Aprovação.
- Recusa.
- Aplicação das configurações.
- Resgate de relatórios.
- Alterações administrativas posteriores.
Todo o processo de análise será exclusivamente administrativo.

---

# 11. Informações coletadas nos relatórios
Cada relatório deverá conter as informações disponíveis no momento da coleta.

## 11.1. Identificação do jogador

- Nome do jogador.
- ID interno do jogador.
- Steam ID.
- Identificador global da conta na ARKLAND, quando disponível.

## 11.2. Identificação da origem

- Nome do servidor.
- Identificador do servidor.
- Nome do mapa.
- Grupo do servidor, quando existente.
- Data e horário da coleta.
- Data e horário do envio.

## 11.3. Identificação do item

- Nome do item.
- Blueprint Path completo.
- Classe do item.
- Mod de origem, quando identificável.
- Categoria, quando disponível.
- Quantidade no slot selecionado.
- Uma instância/pilha selecionada, sem agregação dos demais slots.

## 11.4. Propriedades técnicas
Coletar todas as propriedades suportadas pelo ItemManager, incluindo, quando aplicável:

- Stack máximo atual.
- Peso unitário atual.
- Peso da pilha presente.
- Peso estimado da pilha completa.
- Cooldown.
- Tempo de apodrecimento.
- Tempo restante de conservação.
- Durabilidade atual.
- Durabilidade máxima.
- Propriedades de fabricação.
- Atributos de equipamentos.
- Propriedades adicionais implementadas futuramente.
Distinguir propriedades pertencentes à classe do item de propriedades específicas da instância observada.

Por exemplo, a durabilidade atual de uma arma utilizada não deverá ser confundida com sua durabilidade máxima original.

## 11.5. Origem dos valores
Sempre que tecnicamente possível, distinguir:

- Valores originais do jogo ou mod.
- Valores efetivos no servidor.
- Valores personalizados pelo ItemManager.
- Valores específicos da instância coletada.
Caso não seja possível identificar a origem de uma propriedade, registrar essa limitação.

## 11.6. Descrição do jogador
Armazenar integralmente a descrição enviada pelo jogador durante a sessão.

A descrição deverá permanecer associada ao relatório original.

## 11.7. Preservação histórica
As informações coletadas deverão permanecer preservadas mesmo que:

- O item seja alterado posteriormente.
- O jogador altere seu nome.
- O servidor seja modificado.
- O mapa seja substituído.
- O relatório seja aprovado ou negado.
- O relatório seja resgatado.
O relatório original deverá representar um registro histórico das condições identificadas no momento do envio.

---

# 12. Página administrativa — Gerenciamento de Itens
Criar no painel administrativo do site uma página denominada:

**Gerenciamento de Itens**

O acesso deverá ser restrito à administração autorizada.

A página deverá concentrar as funcionalidades do ItemManager.

## 12.1. Seções principais

- Visão geral.
- Catálogo de itens.
- Relatórios da comunidade.
- Configurações por servidor.
- Importação de itens.
- Histórico de alterações.
- Diagnóstico e sincronização.

## 12.2. Identidade visual
Utilizar a identidade visual existente da ARKLAND.

A interface deverá ser:

- Organizada.
- Responsiva.
- Objetiva.
- De fácil utilização.
- Preparada para grandes quantidades de itens.
- Compatível com a estrutura administrativa existente.

---

# 13. Seção — Catálogo de Itens
Exibir todos os itens identificados, cadastrados ou importados.

Cada item deverá possuir um registro individual baseado em seu identificador técnico.

Disponibilizar filtros por:

- Nome.
- Blueprint.
- Mod.
- Categoria.
- Servidor.
- Mapa.
- Grupo.
- Existência de personalizações.
- Existência de relatórios.
- Situação de sincronização.
Permitir consultar as propriedades identificadas em cada servidor.

Não assumir que um mesmo Blueprint possui propriedades efetivas idênticas em todos os servidores.

Permitir que a administração atribua um nome personalizado ao item para facilitar sua identificação, sem modificar necessariamente seu nome dentro do jogo.

---

# 14. Seção — Relatórios da Comunidade
Criar uma área específica para reunir os relatórios encaminhados pelos jogadores.

A página deverá possuir três categorias principais:

- Pendentes.
- Aprovados.
- Negados.
Os relatórios resgatados deverão retornar à categoria Pendentes, mantendo a identificação de que já passaram por uma análise anterior.

## 14.1. Organização dos relatórios
Cada relatório deverá apresentar, de maneira facilmente identificável:

- Nome do item.
- Nome do jogador.
- ID do jogador.
- Servidor e mapa de origem.
- Data do envio.
- Descrição do problema.
- Status atual.
A descrição do jogador deverá receber destaque visual.

As informações técnicas completas deverão estar disponíveis ao abrir os detalhes do relatório.

## 14.2. Filtros
Disponibilizar filtros por:

- Nome do item.
- Blueprint.
- Nome do jogador.
- ID do jogador.
- Servidor.
- Mapa.
- Mod.
- Status.
- Período de envio.

## 14.3. Relatórios semelhantes
Como proposta complementar, agrupar visualmente relatórios semelhantes, considerando:

- Blueprint.
- Servidor de origem.
- Propriedades efetivas coletadas.
- Contexto técnico do problema.
O agrupamento não deverá excluir os registros individuais.

A administração deverá conseguir consultar:

- Quantidade de relatórios relacionados.
- Quantidade de jogadores distintos.
- Descrição individual de cada jogador.
- Data de cada envio.
Não agrupar automaticamente situações tecnicamente diferentes apenas porque possuem o mesmo nome de item.

---

# 15. Análise administrativa dos relatórios
Ao abrir um relatório pendente, a administração deverá visualizar todas as informações coletadas.

A interface deverá permitir comparar:

- Propriedades coletadas no relatório.
- Propriedades originais conhecidas.
- Configurações atualmente administradas.
- Novos valores pretendidos.
A administração deverá poder selecionar individualmente quais propriedades deseja personalizar.

As propriedades não selecionadas deverão permanecer inalteradas.

## 15.1. Ajustes antes da aprovação
Permitir que a administração configure os valores desejados antes de aprovar o relatório.

Exemplo:

Propriedade | Valor coletado | Novo valor

Stack máximo | 100 | 50.000

Peso da pilha completa | 10 | 0,001

Cooldown | 30 segundos | 0 segundos

Apodrecimento | Não aplicável | Não alterar
Os valores acima são exclusivamente ilustrativos.

A interface deverá validar os valores informados antes de permitir a aprovação.

Quando determinada propriedade não for suportada pelo item ou pela API, impedir sua configuração e apresentar a justificativa correspondente.

---

# 16. Seleção dos servidores de destino
Ao analisar um relatório, a administração deverá possuir a opção de incluir a configuração do item no arquivo de configuração do servidor de origem.

O servidor de origem deverá aparecer inicialmente selecionado.

Também deverá ser possível selecionar outros servidores.

Disponibilizar:

- Seleção individual de servidores.
- Seleção de múltiplos servidores.
- Seleção por grupo.
- Seleção de todos os servidores compatíveis.
A seleção deverá utilizar os identificadores únicos dos servidores, e não apenas os nomes dos mapas.

Isso evitará ambiguidades quando existirem servidores com o mesmo mapa e diferentes conjuntos de mods.

Antes da aplicação, validar a existência e compatibilidade do Blueprint em cada servidor de destino.

Não aplicar configurações incompatíveis silenciosamente.

---

# 17. Aprovação de relatórios
Disponibilizar uma ação denominada:

**Aprovar**

A aprovação deverá ocorrer após a administração definir as propriedades que deseja ajustar e selecionar os servidores de destino.

Após a aprovação:

- Registrar a decisão administrativa.
- Registrar o administrador responsável.
- Registrar a data e o horário.
- Preservar o relatório original.
- Registrar os valores anteriores.
- Registrar os novos valores.
- Registrar os servidores selecionados.
- Criar ou atualizar a configuração correspondente ao Blueprint.
- Mover o relatório para a categoria Aprovados.
Caso o item ainda não possua configuração personalizada, criar seu registro.

Caso já exista uma configuração, atualizar somente as propriedades selecionadas.

Não criar registros duplicados para o mesmo Blueprint dentro do mesmo escopo de configuração.

A aprovação administrativa não deverá ser confundida com a confirmação de aplicação pelo servidor.

---

# 18. Recusa de relatórios
Disponibilizar uma ação denominada:

**Negar**

Ao negar um relatório:

- Não aplicar alterações ao item.
- Mover o relatório para a categoria Negados.
- Preservar todas as informações coletadas.
- Preservar a descrição do jogador.
- Registrar o administrador responsável.
- Registrar a data e o horário da decisão.
- Permitir o registro de considerações administrativas.
A recusa não deverá excluir o relatório.

Não encaminhar notificações ao jogador informando a recusa nesta versão.

---

# 19. Resgate de relatórios negados
Na categoria Negados, disponibilizar uma ação denominada:

**Resgatar relatório**

O objetivo é permitir que a administração reavalie uma solicitação anteriormente recusada.

Após o resgate:

- Retornar o relatório à categoria Pendentes.
- Preservar todas as informações originais.
- Preservar o histórico da recusa.
- Registrar o administrador responsável pelo resgate.
- Registrar a data e o horário.
- Permitir uma nova análise.
- Permitir novos ajustes.
- Permitir aprovação ou nova recusa.
Não criar um novo relatório ao resgatar um registro existente.

O sistema deverá preservar todo o histórico de decisões administrativas.

---

# 20. Configurações por servidor
Cada servidor deverá possuir sua própria configuração efetiva do ItemManager.

O banco de dados central deverá armazenar as configurações administrativas, enquanto o plugin deverá manter uma representação local válida para utilização durante sua execução.

A configuração local deverá contemplar:

- Blueprint.
- Propriedades personalizadas.
- Modalidade de configuração de peso.
- Valores definidos.
- Versão da configuração.
- Identificação do servidor.
- Informações necessárias para validação.
Exemplo conceitual de configuração:

```
{
  "Version": 1,
  "Items": [
    {
      "Blueprint": "Blueprint'/Game/PrimalEarth/CoreBlueprints/Resources/PrimalItemResource_Metal.PrimalItemResource_Metal'",
      "Overrides": {
        "MaxQuantity": 50000,
        "Weight": {
          "Mode": "FullStack",
          "Value": 0.001
        }
      }
    }
  ]
}
```
A estrutura definitiva deverá ser estabelecida após análise da arquitetura existente.

O arquivo deverá permitir expansão para novas propriedades sem exigir a reformulação completa do formato.

---

# 21. Hierarquia de configurações
Como proposta de organização, disponibilizar configurações em diferentes níveis.

## 21.1. Configuração global
Aplicável aos servidores compatíveis da ARKLAND.

## 21.2. Configuração por grupo
Aplicável a grupos específicos de servidores, como servidores Omega ou Primal Fear.

## 21.3. Configuração por servidor
Aplicável exclusivamente ao servidor selecionado.

## 21.4. Prioridade
Considerar inicialmente a seguinte ordem:

1. Configuração específica do servidor.
2. Configuração do grupo.
3. Configuração global.
4. Comportamento original ou efetivo não personalizado.
A prioridade deverá ser avaliada individualmente por propriedade.

Um item poderá, por exemplo, utilizar o stack definido globalmente, o peso definido pelo grupo e um cooldown específico de determinado servidor.

Caso existam múltiplos grupos conflitantes, estabelecer uma regra determinística antes da implementação.

---

# 22. Sincronização entre site e servidores
O ItemManager deverá utilizar a infraestrutura de comunicação existente na ARKLAND.

O sistema deverá permitir:

- Disponibilizar configurações aos servidores.
- Identificar novas versões.
- Validar os dados recebidos.
- Atualizar a configuração local.
- Aplicar as alterações suportadas.
- Confirmar o resultado ao sistema central.
- Registrar falhas.
- Identificar divergências.
Cada servidor deverá confirmar individualmente a versão recebida e aplicada.

Caso o banco de dados ou o site esteja indisponível, o plugin deverá continuar utilizando a última configuração local válida.

Não substituir uma configuração funcional por um arquivo incompleto, corrompido ou inválido.

Utilizar mecanismos seguros de atualização e substituição dos arquivos locais.

---

# 23. Status de aplicação das configurações
O sistema deverá distinguir o status administrativo do relatório do status técnico da configuração.

Os status técnicos poderão incluir:

- Aguardando sincronização.
- Recebido pelo servidor.
- Em validação.
- Aplicado.
- Aplicado parcialmente.
- Reinicialização necessária.
- Erro de aplicação.
- Blueprint indisponível.
- Propriedade não suportada.
A interface deverá apresentar o resultado individualmente por servidor.

Uma configuração enviada a cinco servidores poderá, por exemplo, ser aplicada em quatro e apresentar erro no quinto.

Não declarar a aplicação concluída apenas porque a configuração foi salva no banco de dados.

---

# 24. Aplicação dinâmica das configurações
O ItemManager deverá ser projetado para suportar atualizações sem reinicialização do servidor, sempre que tecnicamente possível.

Disponibilizar mecanismos de recarregamento por:

- Integração com o painel administrativo.
- Console administrativo.
- RCON.
- Outros mecanismos internos existentes na ARKLAND.
Como comando administrativo preliminar, considerar:

`ItemManager.Reload`

O nome definitivo deverá respeitar os padrões adotados pelo Moderation.

A implementação deverá distinguir propriedades que:

- Podem ser alteradas imediatamente.
- Exigem atualização das instâncias existentes.
- Exigem recriação do item.
- Exigem reinicialização do servidor.
- Não podem ser modificadas com segurança.
A aprovação e a publicação das configurações deverão ser tratadas como operações tecnicamente distintas, permitindo definir posteriormente se a publicação será automática ou manual.

---

# 25. Arquitetura de aplicação das propriedades
Avaliar a utilização combinada de mecanismos de personalização em nível de classe e em nível de instância.

## 25.1. Nível de classe
Avaliar a alteração dos Class Default Objects — CDOs — das classes de itens.

O objetivo é garantir que novos itens sejam criados com as propriedades personalizadas.

## 25.2. Nível de instância
Avaliar mecanismos que permitam atualizar itens existentes em:

- Inventários de jogadores.
- Inventários de criaturas.
- Inventários de estruturas.
- Itens carregados a partir do SaveGame.
- Itens recebidos por transferências.
O hook UPrimalItem::InitDefaults deverá ser investigado como uma possibilidade, sem assumir que ele seja suficiente para atualizar todas as instâncias existentes.

## 25.3. Validação técnica
Antes de implementar qualquer hook:

- Confirmar a existência da função.
- Confirmar sua assinatura.
- Confirmar seu momento de execução.
- Confirmar seu comportamento durante o carregamento do SaveGame.
- Confirmar sua compatibilidade com os mods.
- Confirmar sua segurança durante atualizações dinâmicas.
Não utilizar funções ou propriedades inexistentes na versão real da ArkServerAPI.

---

# 26. Preservação dos itens existentes
A integridade dos itens deverá ser uma prioridade absoluta do ItemManager.

Nenhuma personalização deverá provocar perda ou duplicação de itens.

As regras abaixo representam a proposta inicial de tratamento das instâncias existentes e deverão ser validadas antes da implantação.

## 26.1. Aumento do stack
Permitir que os itens sejam agrupados até o novo limite configurado.

## 26.2. Redução do stack
Preservar as pilhas existentes que estejam acima do novo limite.

Impedir que recebam novas unidades enquanto permanecerem acima do limite, quando tecnicamente possível.

Não excluir automaticamente as unidades excedentes.

Não dividir automaticamente uma pilha caso não exista espaço suficiente no inventário.

## 26.3. Alteração de peso
Atualizar o peso dos itens novos e existentes, quando suportado.

Validar a atualização dos cálculos de peso e sua replicação para os clientes.

## 26.4. Alteração de cooldown
Aplicar o novo intervalo sem modificar desnecessariamente outras propriedades.

Avaliar o comportamento dos cooldowns que já estejam em andamento.

## 26.5. Alteração de apodrecimento
Avaliar a preservação proporcional do tempo restante de conservação.

Evitar que uma alteração administrativa renove indevidamente a validade dos itens.

## 26.6. Transferências
Validar o comportamento dos itens transferidos entre servidores com configurações diferentes.

O servidor de destino deverá respeitar suas próprias configurações, preservando a quantidade e a integridade dos itens recebidos.

---

# 27. Restauração das propriedades originais
O ItemManager deverá permitir remover personalizações anteriormente aplicadas.

A remoção de uma personalização deverá restaurar o comportamento que seria utilizado na ausência daquela configuração.

Sempre que possível, registrar os valores originais antes da primeira alteração.

Não sobrescrever os registros originais a cada recarregamento.

Distinguir:

- Valor original do jogo ou mod.
- Valor efetivo anterior à intervenção do ItemManager.
- Valor personalizado atualmente aplicado.
- Valor herdado de outro nível de configuração.
Considerar atualizações dos mods e alterações externas nas configurações do servidor.

Não restaurar automaticamente valores antigos de uma versão desatualizada do mod sem validação.

---

# 28. Histórico e auditoria
Todas as alterações administrativas deverão possuir registro histórico.

Registrar:

- Blueprint.
- Propriedade alterada.
- Valor anterior.
- Novo valor.
- Administrador responsável.
- Data e horário.
- Servidores envolvidos.
- Origem da alteração.
- Relatório relacionado, quando existente.
- Versão da configuração.
- Resultado da aplicação.
Permitir consultar versões anteriores e restaurar configurações, mediante confirmação administrativa.

A restauração deverá gerar um novo registro de alteração, preservando o histórico existente.

Não apagar decisões anteriores ao realizar novas personalizações.

---

# 29. Segurança e prevenção de abuso
Implementar mecanismos de proteção relacionados ao comando público /item.

Considerar:

- Intervalo configurável entre relatórios.
- Limitação de sessões simultâneas por jogador.
- Validação do conteúdo do inventário.
- Validação das mensagens recebidas.
- Limitação configurável do tamanho da descrição.
- Proteção contra mensagens maliciosas.
- Prevenção de registros duplicados por falhas de comunicação.
- Validação de todas as informações diretamente no servidor.
Como valor inicial sugerido, considerar um intervalo de 60 segundos entre relatórios concluídos pelo mesmo jogador.

O intervalo definitivo deverá ser configurável.

Nenhum relatório encaminhado pela comunidade deverá alterar automaticamente as configurações dos servidores.

Todas as personalizações dependerão de autorização administrativa.

Os IDs internos, Steam IDs e demais informações técnicas deverão permanecer restritos ao ambiente administrativo.

Não criar uma página pública de relatórios de itens nesta versão.

---

# 30. Banco de dados
Utilizar a infraestrutura de banco de dados existente na ARKLAND.

Estruturar os registros necessários para armazenar:

- Catálogo de itens.
- Identificação dos Blueprints.
- Propriedades identificadas.
- Propriedades originais conhecidas.
- Propriedades efetivas por servidor.
- Relatórios da comunidade.
- Identificação dos jogadores.
- Descrições dos problemas.
- Decisões administrativas.
- Histórico de recusas.
- Histórico de resgates.
- Configurações personalizadas.
- Grupos de servidores.
- Versões de configuração.
- Status de sincronização.
- Resultados de aplicação.
- Histórico de alterações.
- Logs administrativos.
Utilizar consultas parametrizadas, operações transacionais e mecanismos de controle de concorrência.

Evitar que dois administradores sobrescrevam silenciosamente as alterações um do outro.

As datas deverão seguir o padrão já estabelecido pelo Moderation, com apresentação no horário oficial de Brasília, utilizando America/Sao_Paulo.

---

# 31. Performance
O ItemManager deverá possuir baixo impacto sobre o desempenho dos servidores.

Avaliar:

- Resolução antecipada dos Blueprints.
- Cache de classes.
- Tabelas hash para localização das configurações.
- Cache das propriedades administradas.
- Processamento em lotes.
- Atualizações controladas.
- Operações de comunicação não bloqueantes.
- Limitação de varreduras de inventários.
Sempre que tecnicamente adequado, utilizar estruturas de acesso médio O(1), como std::unordered_map, para localizar configurações por classe ou identificador.

As referências de objetos e classes deverão respeitar o ciclo de vida da Unreal Engine.

Operações que dependam da thread principal do jogo deverão ser executadas no contexto correto.

Evitar:

- Pesquisas repetitivas por strings durante a criação de itens.
- Consultas ao banco de dados a cada operação de inventário.
- Bloqueios desnecessários na thread principal.
- Varreduras indiscriminadas de todos os itens do servidor.
- Recarregamentos completos sem necessidade.

---

# 32. Compatibilidade com mods e plugins
O ItemManager deverá ser preparado para trabalhar com:

- Itens vanilla.
- ARK Omega.
- Primal Fear.
- Outros mods instalados na ARKLAND.
A compatibilidade deverá ser avaliada individualmente.

Identificar possíveis conflitos com:

- ArkCustomizer.
- Plugins de stack.
- Plugins de peso.
- Configurações do Game.ini.
- Multiplicadores globais.
- Mecânicas internas dos mods.
- Outros plugins que modifiquem propriedades dos itens.
Não remover automaticamente arquivos ou configurações de outros plugins.

A eventual substituição de soluções existentes deverá ocorrer mediante migração controlada e testes.

---

# 33. Etapas de desenvolvimento

## Etapa 1 — Infraestrutura

- Integração do ItemManager ao Moderation.
- Estrutura modular.
- Banco de dados.
- Comunicação com o site.
- Catálogo de itens.
- Cadastro manual.
- Importação em massa.
- Identificação automática.

## Etapa 2 — Participação da comunidade

- Comando /item.
- Validação do inventário.
- Coleta das propriedades.
- Sessão interativa de 60 segundos.
- Captura privada da descrição.
- Confirmação de envio.
- Página administrativa de relatórios.
- Aprovação.
- Recusa.
- Resgate.

## Etapa 3 — Stack e peso

- Gerenciamento de stack.
- Peso unitário.
- Peso da pilha completa.
- Peso zero.
- Validação de precisão.
- Preservação dos itens existentes.

## Etapa 4 — Consumo e conservação

- Cooldown.
- Apodrecimento.
- Restrições de utilização.
- Propriedades adicionais compatíveis.

## Etapa 5 — Fabricação

- Tempo de fabricação.
- Quantidade produzida.
- Receitas.
- Ingredientes.
- Custos.

## Etapa 6 — Equipamentos

- Durabilidade.
- Armas.
- Munições.
- Armaduras.
- Atributos adicionais.

## Etapa 7 — Restrições

- Armazenamento.
- Transferências.
- Importação.
- Exportação.
- Restrições por inventário e estrutura.
A sequência poderá ser ajustada conforme as dependências técnicas identificadas.

Cada etapa deverá ser validada antes do avanço para a seguinte.

---

# 34. Testes obrigatórios

## 34.1. Relatórios da comunidade
Validar:

1. Execução do comando /item por jogadores comuns.
2. Slot inicial vazio com outros itens no inventário: orientar sem selecionar outro item.
3. Item no slot inicial com tipos diferentes nos demais slots: analisar apenas o slot inicial.
4. Pilhas adicionais do mesmo item: não somar quantidades; distinguir limites acima de 1, igual a 1 e indisponível.
5. Identificação correta do Blueprint.
6. Coleta das propriedades efetivas.
7. Preservação do item.
8. Solicitação da descrição.
9. Expiração após 60 segundos.
10. Captura correta da descrição.
11. Privacidade da mensagem.
12. Compatibilidade com o Chat Global.
13. Ausência de encaminhamento da descrição ao Discord.
14. Sessões simultâneas de diferentes jogadores.
15. Cancelamento da sessão.
16. Desconexão durante a coleta.
17. Confirmação após armazenamento.
18. Tratamento de falhas de comunicação.
19. Retorno do chat ao comportamento normal.

## 34.2. Painel administrativo
Validar:

1. Exibição dos relatórios.
2. Identificação dos jogadores.
3. Exibição das informações técnicas.
4. Exibição da descrição.
5. Ajuste individual das propriedades.
6. Seleção do servidor de origem.
7. Seleção de múltiplos servidores.
8. Aprovação.
9. Recusa.
10. Resgate de relatórios negados.
11. Preservação dos dados originais.
12. Preservação do histórico.
13. Controle de permissões.
14. Agrupamento de relatórios semelhantes, caso implementado.

## 34.3. Personalização dos itens
Validar:

1. Alteração do stack máximo.
2. Alteração do peso unitário.
3. Alteração do peso da pilha completa.
4. Configuração de peso zero.
5. Precisão dos cálculos.
6. Alteração de propriedades isoladas.
7. Criação de novos itens.
8. Carregamento de itens existentes.
9. Inventários de jogadores.
10. Inventários de criaturas.
11. Inventários de estruturas.
12. Aumento do stack.
13. Redução do stack.
14. Transferências entre servidores.
15. Ausência de perda de itens.
16. Ausência de duplicação.
17. Restauração das propriedades.
18. Compatibilidade com mods.
19. Replicação das informações aos clientes.
20. Comportamento após reinicialização.

## 34.4. Sincronização
Validar:

1. Comunicação entre site e plugin.
2. Atualização da configuração local.
3. Aplicação individual por servidor.
4. Identificação de versões.
5. Tratamento de configurações inválidas.
6. Funcionamento sem comunicação com o site.
7. Recuperação após falhas.
8. Aplicação parcial.
9. Identificação de reinicialização necessária.
10. Confirmação efetiva dos resultados.

---

# 35. Diretrizes finais de implementação
Antes de iniciar o desenvolvimento, analisar:

- Arquitetura atual da ARKLAND.
- Código existente do Moderation.
- Sistema de Chat Global.
- Banco de dados.
- Backend.
- Painel administrativo.
- Comunicação entre servidores.
- Plugins instalados.
- Versão real da ArkServerAPI.
- Recursos efetivamente disponíveis no SDK.
Reutilizar os mecanismos existentes sempre que possível.

Não desenvolver apenas um protótipo visual.

A implementação deverá contemplar:

- Módulo ItemManager.
- Integração com o Moderation.
- Banco de dados.
- Migrações.
- Backend.
- APIs.
- Interface administrativa.
- Catálogo de itens.
- Sistema de relatórios.
- Gerenciamento de configurações.
- Sincronização.
- Auditoria.
- Segurança.
- Testes.
- Documentação técnica.
- Procedimentos de instalação e implantação.
Não inventar funções, hooks, métodos ou propriedades incompatíveis com a ArkServerAPI.

Não declarar uma funcionalidade concluída sem que tenha sido implementada e validada.

Ao concluir cada etapa, apresentar um relatório contendo:

- Arquivos criados.
- Arquivos modificados.
- Alterações no banco de dados.
- Funcionalidades implementadas.
- Testes realizados.
- Resultados obtidos.
- Limitações identificadas.
- Procedimentos necessários para implantação.

---

# 36. Decisões pendentes de consolidação
Os seguintes pontos deverão ser definidos pela administração antes da implementação definitiva das respectivas funcionalidades:

- Aplicação automática das configurações imediatamente após aprovação ou publicação manual posterior.
- Tratamento definitivo das pilhas existentes acima de um novo limite.
- Comportamento dos cooldowns já iniciados.
- Tratamento do tempo restante de apodrecimento.
- Hierarquia definitiva das configurações globais, por grupo e por servidor.
- Regras definitivas de agrupamento de relatórios semelhantes.
- Intervalo entre relatórios encaminhados pelos jogadores.
- Limite de caracteres da descrição.
- Política de retenção dos relatórios e históricos.
- Propriedades efetivamente suportadas pela ArkServerAPI.
Esses pontos não deverão ser decididos silenciosamente durante o desenvolvimento.

---

**ARKLAND — Domine, Construa e Sobreviva.**
