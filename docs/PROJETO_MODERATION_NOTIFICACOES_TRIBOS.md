# ARKLAND — Plugin Moderation | Notificações de Tribos e Gerenciamento de Itens

## Escopo consolidado do plugin

O **Moderation** é um único plugin modular C++/ArkServerAPI para ARK: Survival Evolved, com núcleo compartilhado e, inicialmente, dois módulos internos:

- **TribeNotifications:** notificações administrativas de tribos, especificadas neste documento.
- **ItemManager:** catálogo, relatórios da comunidade e gerenciamento administrativo de propriedades de itens, conforme a [especificação integral do ItemManager](PROJETO_MODERATION_ITEM_MANAGER.md).

O ItemManager integra o mesmo plugin Moderation; **não deverá ser distribuído como plugin independente**. A especificação vinculada faz parte do escopo deste projeto, preservando seus requisitos, etapas, testes e decisões pendentes. Sua inclusão no escopo não representa funcionalidade já implementada.

## 1. Objetivo do projeto
Desenvolver um sistema integrado de notificações administrativas de tribos para a ARKLAND, conectando os servidores de ARK: Survival Evolved ao site oficial por meio de um novo plugin chamado **Moderation**.

O plugin deverá ser desenvolvido de maneira modular, reunindo os módulos TribeNotifications e ItemManager e permitindo outros recursos administrativos no futuro. O sistema de notificações de tribos será a primeira funcionalidade disponibilizada para testes, sem excluir o ItemManager do planejamento e da arquitetura inicial.

O objetivo é permitir que a administração identifique tribos responsáveis por irregularidades, registre ocorrências, estabeleça prazos para regularização e comunique diretamente os jogadores envolvidos, inclusive aqueles que não utilizam o Discord.

Antes de iniciar, analise a arquitetura atual do projeto, os plugins existentes, o banco de dados, os mecanismos de comunicação entre servidores e o site. Reutilize os recursos existentes sempre que possível, mantendo a identidade visual e os padrões técnicos da ARKLAND.

## 2. Plugin Moderation
Criar um novo plugin denominado `Moderation`, preparado para receber funcionalidades administrativas adicionais futuramente.

### 2.1. Comando administrativo
Implementar o seguinte comando no chat do jogo:

`/tribo`

O comando deverá ser restrito a administradores autorizados.

Ao executar o comando enquanto estiver olhando diretamente para uma estrutura pertencente a uma tribo, o plugin deverá identificar a estrutura e coletar automaticamente as informações relacionadas à tribo proprietária.

### 2.2. Informações coletadas
O plugin deverá coletar:

- ID da tribo.
- Nome da tribo.
- Nome do proprietário da tribo.
- ID interno do jogador proprietário.
- Steam ID do proprietário.
- Lista completa dos integrantes da tribo.
- Nome de cada integrante.
- ID interno de cada integrante.
- Steam ID de cada integrante.
- Coordenadas geográficas do ponto identificado no jogo, incluindo latitude e longitude.
- Coordenadas internas do mundo, quando disponíveis.
- Nome do mapa em execução.
- Nome e identificador do servidor.
- Data e horário da coleta.
- Identificação do administrador responsável pela coleta.
A coleta deverá funcionar independentemente do tipo de estrutura selecionada, desde que seja possível identificar a tribo proprietária.

Os dados deverão ser encaminhados ao banco de dados utilizado pelo sistema, ficando imediatamente disponíveis no painel administrativo do site.

A execução do comando não deverá publicar automaticamente uma notificação. Deverá apenas criar um registro preliminar para que a administração possa complementar as informações.

O administrador deverá receber uma confirmação privada no jogo informando se a coleta foi realizada com sucesso ou se ocorreu algum problema.

## 3. Página administrativa — Notificações de Tribos
Criar no painel administrativo do site uma página denominada:

**Notificações de Tribos**

O acesso deverá ser restrito à administração autorizada.

A página deverá apresentar os registros coletados pelo plugin e permitir a criação, edição, publicação e gerenciamento das notificações.

### 3.1. Informações automáticas
Exibir todas as informações coletadas pelo plugin, incluindo os identificadores internos e Steam IDs.

Essas informações deverão permanecer disponíveis exclusivamente no ambiente administrativo.

### 3.2. Campos de preenchimento administrativo
Disponibilizar os seguintes campos:

**Tema da notificação**

Campo de texto livre destinado ao título ou assunto principal da ocorrência.

Exemplos:

- Construção em ponto de nascimento.
- Bloqueio de recursos.
- Construção irregular.
- Obstrução de passagem.
- Descumprimento do regulamento.
Os exemplos não deverão limitar as possibilidades de preenchimento.

**Observações**

Campo de texto livre destinado à descrição da ocorrência, explicando o problema identificado e o motivo da notificação.

**Considerações**

Campo de texto livre destinado às orientações da administração, incluindo recomendações, medidas necessárias para regularização e demais considerações relacionadas à ocorrência.

**Data-limite**

Campo obrigatório para estabelecer o prazo de regularização da ocorrência.

Essa data deverá ser utilizada tanto na página pública quanto nas mensagens automáticas enviadas dentro do jogo.

**Anexos de mídia**

Permitir o upload opcional de imagens, especialmente capturas de tela realizadas dentro do jogo, para demonstrar visualmente a irregularidade identificada.

Permitir a visualização e remoção dos anexos antes da publicação.

### 3.3. Publicação
Disponibilizar uma ação para publicar a notificação após o preenchimento das informações necessárias.

Somente notificações efetivamente publicadas deverão aparecer na página pública e iniciar o sistema de avisos automáticos dentro do jogo.

Registros preliminares não deverão gerar avisos.

## 4. Status das notificações
O sistema deverá trabalhar com os seguintes status:

- **Rascunho:** registro coletado, mas ainda não publicado.
- **Pendente:** notificação publicada e dentro do prazo.
- **Prorrogada:** notificação cujo prazo foi alterado pela administração.
- **Vencida:** notificação que ultrapassou a data-limite sem resolução ou cancelamento.
- **Resolvida:** ocorrência encerrada pela administração.
- **Cancelada:** notificação cancelada pela administração.
Os status deverão ser sincronizados entre o painel administrativo, a página pública e o sistema de comunicação do plugin.

O vencimento deverá ser identificado automaticamente pelo sistema.

## 5. Ações administrativas
Cada notificação publicada e ainda ativa deverá disponibilizar três ações administrativas principais.

### 5.1. Resolvido
Ao clicar no botão **Resolvido**, abrir uma janela de confirmação contendo um campo de texto denominado:

**Providências administrativas**

Esse campo deverá estar sempre disponível, independentemente de a notificação estar dentro ou fora do prazo.

Aplicar as seguintes regras:

- Se a notificação estiver dentro do prazo, o preenchimento será opcional.
- Se a notificação estiver vencida, o preenchimento será obrigatório.
- Não permitir a conclusão de uma notificação vencida sem a descrição das providências administrativas adotadas.
Esse campo será utilizado para informar o que foi realizado para solucionar a ocorrência.

Exemplos:

- A tribo realizou a mudança voluntária da base.
- As estruturas irregulares foram removidas pela administração.
- A administração realizou a fiscalização e constatou a regularização.
- Foram adotadas medidas administrativas conforme o regulamento.
Após a confirmação:

- Alterar o status para Resolvida.
- Registrar a data e o horário da resolução.
- Registrar o administrador responsável.
- Encerrar imediatamente os avisos automáticos relacionados à notificação.
- Atualizar a página pública.
- Exibir publicamente as providências administrativas, quando preenchidas.
- Iniciar a contagem de 15 dias para exclusão automática dos anexos de mídia.

### 5.2. Prorrogar
Ao clicar no botão **Prorrogar**, permitir que a administração estabeleça uma nova data-limite.

A nova data deverá substituir o prazo vigente, sem apagar o histórico anterior.

Registrar:

- Data-limite anterior.
- Nova data-limite.
- Data e horário da alteração.
- Administrador responsável pela prorrogação.
Alterar o status para Prorrogada e atualizar automaticamente a página pública e as mensagens enviadas dentro do jogo.

Caso a notificação ultrapasse novamente o prazo, deverá retornar automaticamente ao status Vencida.

Permitir múltiplas prorrogações, preservando todo o histórico.

### 5.3. Cancelar
Ao clicar no botão **Cancelar**, solicitar confirmação da ação.

Após a confirmação:

- Alterar o status para Cancelada.
- Registrar a data e o horário do cancelamento.
- Registrar o administrador responsável.
- Encerrar imediatamente os avisos automáticos.
- Atualizar a página pública.
- Preservar o registro e seu histórico.

## 6. Período de fiscalização administrativa
O vencimento de uma notificação não representa seu encerramento.

Quando a data-limite for ultrapassada sem resolução, a notificação deverá entrar automaticamente no período de fiscalização administrativa, assumindo o status Vencida.

Durante esse período:

- A notificação continuará ativa.
- Os avisos automáticos continuarão sendo enviados.
- Os jogadores serão informados de que o prazo expirou.
- A administração poderá realizar fiscalizações dentro do jogo.
- A administração poderá adotar as medidas cabíveis conforme o regulamento da ARKLAND.
- A administração poderá prorrogar, cancelar ou resolver a notificação.
Quando necessário, as providências poderão incluir a remoção de estruturas irregulares, realizada manualmente pela administração.

**O plugin não deverá aplicar punições, destruir estruturas ou executar qualquer medida punitiva automaticamente em decorrência do vencimento.**

Todas as intervenções deverão depender de decisão administrativa.

## 7. Página pública — Notificações Públicas de Tribos
Criar uma página pública no site denominada:

**Notificações Públicas de Tribos**

A página deverá ser acessível a todos, inclusive visitantes que não possuem conta vinculada ao Discord.

### 7.1. Organização visual
Cada notificação deverá possuir seu próprio card, individual e independente.

Os três elementos de maior destaque visual deverão ser:

1. Nome da tribo.
2. Tema da notificação.
3. Data-limite de regularização.
O status também deverá ser facilmente identificável.

Utilizar a identidade visual atual da ARKLAND, mantendo uma interface organizada, responsiva e de fácil compreensão.

### 7.2. Informações públicas
Cada card deverá apresentar:

- Nome da tribo.
- Tema da notificação.
- Status atual.
- Nome do proprietário da tribo.
- Nome dos integrantes da tribo.
- Servidor.
- Mapa.
- Latitude e longitude.
- Data da coleta.
- Data da publicação.
- Data-limite de regularização.
- Observações.
- Considerações.
- Imagens anexadas, quando disponíveis.
- Informações sobre prorrogações, quando aplicável.
- Data da resolução, quando aplicável.
- Providências administrativas, quando preenchidas.

### 7.3. Privacidade
Não disponibilizar publicamente:

- Steam IDs.
- IDs internos dos jogadores.
- IDs internos das tribos.
- Identificadores técnicos privados.
- Dados administrativos sensíveis.
A proteção deverá ocorrer também no backend e nas respostas das APIs públicas, e não apenas pela ocultação visual dos campos.

### 7.4. Organização e filtros
Disponibilizar filtros por:

- Nome da tribo.
- Servidor.
- Mapa.
- Status da notificação.
Priorizar visualmente as notificações vencidas e as notificações ainda ativas.

As notificações resolvidas e canceladas deverão permanecer disponíveis para consulta histórica.

## 8. Armazenamento e expiração de mídias
As imagens e demais conteúdos de mídia anexados deverão permanecer disponíveis durante todo o período em que a notificação estiver ativa, inclusive durante o período de fiscalização após o vencimento.

Quando a notificação for marcada como Resolvida, iniciar uma contagem de 15 dias corridos.

Após esse período:

- Excluir automaticamente os arquivos de mídia do armazenamento.
- Remover as referências de mídia que não estiverem mais disponíveis.
- Preservar integralmente as informações textuais.
- Preservar as providências administrativas.
- Preservar o histórico da notificação.
A exclusão deverá ser efetiva, evitando o acúmulo desnecessário de arquivos no servidor.

Exibir na página pública e no painel administrativo o seguinte esclarecimento:

“As imagens e demais conteúdos de mídia vinculados a esta notificação permanecerão disponíveis durante seu período de vigência e por até 15 dias após sua resolução. Após esse período, serão removidos automaticamente, permanecendo disponível o histórico textual da notificação.”

A rotina de limpeza deverá funcionar mesmo após reinicializações do site ou dos servidores.

Não aplicar automaticamente essa política às notificações canceladas sem uma regra específica aprovada pela administração.

## 9. Sistema de avisos automáticos dentro do jogo
O plugin Moderation deverá possuir um sistema de comunicação individual com os integrantes das tribos notificadas.

O objetivo é garantir que os jogadores tenham conhecimento das notificações administrativas mesmo quando não utilizam o Discord ou não acessam regularmente o site.

### 9.1. Identificação dos destinatários
Utilizar o Steam ID como identificador principal dos destinatários.

O plugin deverá identificar quando qualquer integrante de uma tribo notificada se conectar a qualquer servidor da ARKLAND.

O jogador deverá receber os avisos independentemente:

- Do servidor em que estiver conectado.
- Do mapa em que estiver jogando.
- Do personagem utilizado.
- De estar ou não conectado ao servidor onde ocorreu a irregularidade.
A associação deverá ser feita com os integrantes da tribo registrada na notificação.

### 9.2. Primeiro aviso
O primeiro aviso deverá ser enviado 15 minutos após a conexão do jogador ao servidor.

Não enviar a mensagem imediatamente após o login.

Caso o jogador se desconecte antes do envio, não considerar a mensagem como entregue.

Para jogadores que já estiverem conectados no momento da publicação, considerar a publicação como início da espera de 15 minutos para o primeiro aviso.

### 9.3. Avisos recorrentes
Após o primeiro aviso efetivamente enviado, o jogador deverá receber novos avisos a cada três horas enquanto possuir notificações ativas.

O controle deverá ser individual, por jogador e por notificação.

O fato de um integrante da tribo ter recebido um aviso não deverá interferir nos avisos destinados aos demais integrantes.

O intervalo deverá ser compartilhado entre todos os servidores da ARKLAND.

Persistir no banco de dados o horário do último aviso efetivamente enviado, evitando que reinicializações, reconexões ou trocas de mapa provoquem mensagens duplicadas ou reiniciem indevidamente o intervalo.

Na implementação, o Moderation com `EnableTribeNotices` consulta o backend a cada 15 segundos. O WebStore reserva o aviso por notificação e Steam ID antes de retorná-lo. O plugin confirma o despacho após chamar o chat privado, somente se o destinatário ainda estiver na mesma sessão. A confirmação não indica leitura pelo jogador. Sem confirmação, a reserva expira e o aviso volta a ser elegível. Na primeira carga do plugin, a espera dos jogadores já conectados começa a partir dessa carga.

Não enviar avisos enquanto o jogador estiver desconectado.

Caso o intervalo tenha expirado durante sua ausência, enviar o próximo aviso após 15 minutos da nova conexão, respeitando o controle individual.

### 9.4. Privacidade das mensagens
Os avisos deverão ser enviados exclusivamente aos jogadores pertencentes à tribo notificada.

Não divulgar as mensagens:

- No chat global.
- No chat público do servidor.
- Nos canais públicos do Discord.
- Para jogadores de outras tribos.
Utilizar um mecanismo de mensagem privada ou individual disponibilizado pela API do jogo.

Caso existam várias notificações ativas para um mesmo jogador, organizar os avisos de maneira a evitar excesso de mensagens, sem omitir nenhuma ocorrência.

### 9.5. Exemplo de aviso dentro do prazo
[Moderation] Sua tribo recebeu uma notificação administrativa.

Tribo: {nome_tribo}

Tema: {tema_notificacao}

Mapa: {nome_mapa}

Prazo para regularização: {data_limite}

Acesse arkland.com.br e consulte a página Notificações Públicas de Tribos para verificar os detalhes e as orientações da administração.

### 9.6. Exemplo de aviso após o vencimento
[Moderation] ATENÇÃO: sua tribo possui uma notificação administrativa vencida.

Tribo: {nome_tribo}

Tema: {tema_notificacao}

Mapa: {nome_mapa}

Prazo expirado em: {data_limite}

A ocorrência encontra-se em período de fiscalização administrativa e está sujeita às medidas cabíveis conforme o regulamento da ARKLAND.

Consulte a página Notificações Públicas de Tribos em arkland.com.br.

### 9.7. Encerramento dos avisos
Os avisos deverão continuar sendo enviados enquanto a notificação estiver com um dos seguintes status:

- Pendente.
- Prorrogada.
- Vencida.
Os avisos deverão ser interrompidos imediatamente quando a notificação for marcada como:

- Resolvida.
- Cancelada.
Antes de cada envio, verificar novamente o status atual da notificação para evitar o envio de mensagens referentes a ocorrências encerradas.

## 10. Banco de dados e integração
Utilizar a infraestrutura de banco de dados existente na ARKLAND.

Estruturar adequadamente os registros relacionados a:

- Notificações.
- Tribos identificadas.
- Integrantes das tribos notificadas.
- Anexos de mídia.
- Histórico de alterações.
- Histórico de prorrogações.
- Providências administrativas.
- Controle individual de envio de avisos.
- Identificação dos administradores responsáveis.
O sistema deverá preservar os dados coletados originalmente, mesmo que posteriormente ocorram alterações no nome da tribo ou de seus integrantes.

Garantir que todos os servidores consultem uma fonte centralizada de informações, evitando divergências de status e duplicidade de mensagens.

Utilizar operações seguras, consultas parametrizadas e mecanismos de controle de concorrência.

As datas deverão ser armazenadas de maneira consistente e apresentadas no horário oficial de Brasília, utilizando o fuso America/Sao_Paulo.

Considerar a data-limite válida até o final do dia informado pela administração, salvo se houver um horário específico configurado.

## 11. Segurança e auditoria
Implementar:

- Controle de permissões administrativas.
- Validação de dados no backend.
- Validação de arquivos enviados.
- Proteção contra uploads maliciosos.
- Proteção contra acesso indevido aos dados privados.
- Registro das ações administrativas.
- Tratamento de falhas de comunicação com o banco de dados.
- Controle de concorrência entre servidores.
- Prevenção de avisos duplicados.
- Persistência dos dados após reinicializações.
As operações administrativas deverão possuir registros suficientes para identificar quem realizou cada ação e quando ela ocorreu.

Não permitir que jogadores comuns executem o comando `/tribo` ou acessem informações administrativas.

## 12. Arquitetura e expansão futura
O plugin Moderation deverá ser desenvolvido de maneira modular.

### 12.1. Núcleo e módulos obrigatórios

Separar o núcleo compartilhado dos módulos TribeNotifications e ItemManager. O núcleo centralizará identidade de servidor/jogador, permissões, transporte autenticado, configurações, logs, agendamento e auditoria. Cada módulo deverá registrar seus próprios comandos, serviços, rotas e persistência, com isolamento de falhas e opções independentes de ativação. Não misturar o ciclo de notificações de tribos com o ciclo de relatórios e configurações de itens.

O ItemManager deverá contemplar, por etapas:

- Catálogo híbrido por Blueprint, descoberta controlada, cadastro manual e importação com prévia.
- Comando público `/item`, coleta somente informativa do inventário e sessão privada de descrição de até 60 segundos; `/item cancelar` e desconexão encerram a sessão.
- Interceptação da descrição antes do Chat Global e de qualquer encaminhamento a Discord, tribo ou outros jogadores. Comandos não são descrições. Esta integração é requisito para liberar o comando.
- Painel **administrativo** de catálogo, relatórios pendentes/aprovados/negados, resgate e histórico preservado; não haverá página pública de relatórios de itens nesta versão.
- Personalização independente de propriedades: stack, peso unitário/pilha completa/zero e, conforme validação técnica, consumo, conservação, fabricação, equipamentos e restrições.
- Configuração por servidor/grupo/global, revisão versionada, validação de Blueprint em cada destino, última configuração local válida e confirmação de recebimento/aplicação por servidor.
- Separação entre aprovação administrativa, publicação de configuração e confirmação técnica de aplicação. Salvar no banco não significa aplicar no jogo.
- Preservação dos itens e de suas quantidades; relatórios não alteram itens e nenhuma propriedade é declarada suportada antes de validação no SDK e no jogo.

Os detalhes e testes obrigatórios estão na [especificação do ItemManager](PROJETO_MODERATION_ITEM_MANAGER.md). Não decidir silenciosamente os pontos pendentes da seção 36, incluindo publicação automática/manual, conflitos de grupos, tratamento de pilhas/cooldowns/apodrecimento, limites de descrição e retenção de relatórios.

### 12.2. Separação técnica e configurações

Separar, sempre que possível:

- Comandos administrativos.
- Coleta de informações.
- Comunicação com o banco de dados.
- Gerenciamento de notificações.
- Identificação de jogadores.
- Agendamento de avisos.
- Controle de permissões.
- Configurações.
- Logs e tratamento de erros.
Evitar concentrar todas as funcionalidades em um único arquivo ou componente.

Disponibilizar configurações centralizadas para os parâmetros do sistema, utilizando inicialmente:

- Primeiro aviso: 15 minutos.
- Intervalo entre avisos: 3 horas.
- Retenção de mídia após resolução: 15 dias.
Preservar a compatibilidade com os plugins e sistemas existentes da ARKLAND.

## 13. Testes obrigatórios
Antes de considerar o desenvolvimento concluído, validar:

1. Execução do comando `/tribo` por um administrador.
2. Bloqueio do comando para jogadores não autorizados.
3. Execução do comando sem uma estrutura válida selecionada.
4. Identificação correta da tribo e seus integrantes.
5. Coleta correta das coordenadas, mapa e servidor.
6. Comunicação entre plugin, banco de dados e site.
7. Criação de registros preliminares.
8. Publicação de notificações.
9. Exibição individual dos cards públicos.
10. Proteção dos IDs nas páginas e APIs públicas.
11. Upload e visualização de imagens.
12. Primeiro aviso após 15 minutos.
13. Repetição dos avisos a cada três horas.
14. Independência dos intervalos entre jogadores.
15. Envio exclusivamente aos destinatários autorizados.
16. Funcionamento em diferentes servidores e mapas.
17. Reconexões e transferências entre servidores.
18. Reinicializações do plugin e do site.
19. Prevenção de avisos duplicados.
20. Alteração automática para o status Vencida.
21. Continuidade dos avisos após o vencimento.
22. Prorrogação e preservação do histórico.
23. Resolução dentro do prazo com providências opcionais.
24. Resolução após o vencimento com providências obrigatórias.
25. Interrupção dos avisos após resolução ou cancelamento.
26. Exclusão automática das mídias após 15 dias da resolução.
27. Preservação do histórico textual após a exclusão das mídias.
28. Ausência de punições ou destruições automáticas.

## 14. Diretrizes finais de execução
Não desenvolver apenas um protótipo visual ou uma demonstração.

Implementar o sistema completo e funcional, incluindo:

- Plugin Moderation.
- Módulos internos TribeNotifications e ItemManager, respeitando as etapas de cada especificação.
- Comando administrativo.
- Integração com o banco de dados.
- Migrações necessárias.
- Backend.
- APIs.
- Página administrativa.
- Página pública.
- Gerenciamento de mídias.
- Sistema de avisos individuais.
- Controle de prazos.
- Histórico administrativo.
- Segurança.
- Testes.
- Documentação técnica.
- Instruções de instalação, configuração e implantação.
Analise previamente os recursos e APIs realmente disponíveis no ambiente de ARK: Survival Evolved e nos plugins existentes. Não invente funções, métodos ou integrações incompatíveis com a infraestrutura atual.

Não substitua ou modifique desnecessariamente funcionalidades existentes.

Execute o desenvolvimento por etapas, valide cada etapa e corrija os problemas identificados antes de avançar.

Ao concluir, apresente um relatório contendo os arquivos criados e modificados, as alterações no banco de dados, os testes realizados, os resultados obtidos e os procedimentos necessários para implantação.

Caso exista alguma limitação técnica, documente-a explicitamente. Não declare uma funcionalidade concluída sem que tenha sido implementada e validada.

### ItemManager: regras separadas por mapa

Em **ItemManager → Relatórios**, selecione um servidor/mapa. Um ajuste é primeiro salvo como rascunho do relatório; **Salvar regra neste mapa** grava os atributos definidos no arquivo do mapa de origem. Campos em branco não sobrescrevem atributos já gravados. Cooldown igual a zero é um valor válido.

Em **Regras por mapa**, marque os itens e os destinos e use **Sincronizar seleção**. Para as classes selecionadas, a configuração de origem substitui a configuração de destino; as outras classes não são alteradas. A cópia não recarrega os servidores. **Recarregar este mapa** e **Recarregar Moderation em todos os mapas** mostram confirmação ou falha por destino; não reiniciam o mapa.

O WebStore recebe uma lista de mapas habilitados pela variável `MODERATION_ITEM_MAPS` (objeto JSON indexado pelo identificador enviado no relatório, com `name`, `root` e `port` por mapa). Cada mapa precisa de sua própria instalação compatível do Moderation, com `EnableItemAttributes` ativo e RCON local. No piloto, `MODERATION_PILOT05_ROOT` habilita só o mapa 05.

A recarga confirma a aplicação pelo log do plugin. Pilhas ainda podem depender das regras e multiplicadores de `Game.ini`; o painel não reescreve esse arquivo. Se a pilha efetiva divergir da solicitada, o plugin rejeita a regra e o painel não indica sucesso.

**ARKLAND — Domine, Construa e Sobreviva.**
