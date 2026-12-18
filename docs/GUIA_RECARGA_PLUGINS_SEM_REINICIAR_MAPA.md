# Como atualizar plugins sem reiniciar o mapa

Este guia mostra como atualizar o Chat Arkland com o servidor ARK ligado, usando RCON e uma breve janela sem jogadores. Também explica a recarga de configuração do StructureLimits, os backups e a recuperação de uma DLL anterior.

## O que significa janela sem jogadores

É um período em que o mapa continua executando, mas `ListPlayers` confirma que não há jogadores conectados. Você faz a manutenção e libera a entrada depois da conferência. O processo `ShooterGameServer.exe` continua ligado; não precisa carregar o mapa novamente.

Na troca de uma DLL, o ArkApi remove os callbacks e descarrega o código antigo antes de carregar o novo. A janela vazia reduz a chance de a troca coincidir com mensagens, entradas de jogadores ou operações do plugin. É o procedimento operacional adotado na ARKLAND, e não uma exigência de desligar o mapa.

Alterar um arquivo de configuração e executar um comando de recarga é outra operação: o plugin continua carregado. O `StructureLimits.Reload` foi implementado para funcionar com jogadores conectados.

## Escolher o procedimento

- **Mudou apenas limites, percentual extra ou nomes no config do StructureLimits:** salve o arquivo e execute `StructureLimits.Reload`. Pode haver jogadores conectados.
- **Mudou a configuração do CustomShop:** use o comando de recarga correspondente, normalmente `Shop.Reload`, e confira a resposta.
- **Recebeu uma DLL nova, como o Chat Arkland com fonte maior:** faça backup, descarregue o plugin, substitua os arquivos e carregue novamente, na janela sem jogadores.
- **Instalação pelo botão do gerenciador:** o instalador trabalha com o mapa selecionado parado. O procedimento manual por RCON abaixo permite trocar um plugin enquanto o processo do mapa continua ligado.

## Antes de começar

1. Separe a DLL e o `PluginInfo.json` da mesma versão, recebidos de uma compilação confiável.
2. Confirme qual mapa será alterado. Os exemplos deste guia usam **05 The Island Hybrido**.
3. Abra o console **RCON desse mapa** no gerenciador ou em seu cliente RCON.
4. Confira o caminho da instância: `E:\Mapas\05`.
5. Combine o período sem jogadores e desconecte seu personagem também.

Os comandos abaixo são enviados pelo RCON. Não acrescente `cheat` ou `admincheat`. A senha RCON é a senha administrativa configurada no servidor; não a publique em capturas, documentos ou conversas.

## Atualizar o Chat Arkland

### 1 Conferir jogadores e salvar o mundo

Envie:

```text
ListPlayers
```

Continue quando a resposta confirmar que não há jogadores, normalmente `No Players Connected`. Uma resposta vazia, um erro ou um timeout não confirmam servidor vazio.

Depois envie:

```text
SaveWorld
```

Aguarde a confirmação de mundo salvo. Se alguém entrar durante a manutenção, interrompa a troca até a janela ficar vazia novamente.

### 2 Fazer backup

No Explorador de Arquivos do servidor, abra:

```text
E:\Mapas\05\ShooterGame\Binaries\Win64\ArkApi\Plugins\ChatArkland
```

Copie estes arquivos para uma pasta nova, identificada com data e hora:

```text
ChatArkland.dll
PluginInfo.json
config.json
```

Exemplo de destino:

```text
E:\ARKLAND_Backups\ChatArkland\backup-05-20261128-213000
```

Mantenha backups fora de `ArkApi\Plugins`. Subpastas imediatas desse diretório podem ser interpretadas pelo ArkApi como plugins.

### 3 Descarregar somente o plugin do chat

Confira `ListPlayers` novamente e envie:

```text
plugins.unload ChatArkland
```

Confira a resposta e o log do ArkApi para confirmar o encerramento do Chat Arkland. O mundo continua ligado. Não use `DoExit`, `RestartLevel` ou o botão de parar o mapa neste procedimento.

Se o descarregamento falhar, não substitua uma DLL que ainda esteja carregada. Confira o erro antes de continuar.

### 4 Substituir os arquivos

Copie para a pasta do Chat Arkland:

```text
ChatArkland.dll
PluginInfo.json
```

**Preserve o `config.json` existente.** Ele contém a identificação do mapa, a chave de acesso e o estado local do transporte. Não copie uma configuração de outro mapa e não substitua pelo exemplo vazio incluído no projeto.

Se o Windows disser que a DLL está em uso, confira se o unload foi confirmado e se você está na pasta do mapa correto. Não force a troca nem finalize os outros servidores.

### 5 Carregar a versão nova

Envie:

```text
plugins.load ChatArkland
```

Confira o log do ArkApi. Deve aparecer a versão carregada e não deve haver erro de inicialização.

### 6 Conferir antes de encerrar a manutenção

1. Confirme que o mesmo processo do mapa permanece executando.
2. Confira o `VersionLabel` no `PluginInfo.json`. Esse campo informa a versão do arquivo; sozinho, não comprova que o plugin está carregado.
3. Confira o log de carregamento e, na administração do site, a comunicação recente da instância do Chat Arkland.
4. Conecte um jogador e teste `/licencas`.
5. Observe a resposta **na tela do jogo**: ela é uma notificação no HUD. A listagem não precisa aparecer no histórico do chat.

Na versão **0.1.3**, a escala da listagem é **0,65**, 30% maior que a escala anterior de 0,50, com 15 segundos de duração. Essa versão só estará em uso no mapa depois de trocar e carregar a DLL correspondente.

`ChatArkland.Status` está registrado como comando de console do jogo, não como handler RCON nesta versão. Para a conferência remota, use os logs e o heartbeat da instância no site.

## Se o Chat Arkland não voltar

Mantenha a janela sem jogadores e recupere os arquivos anteriores:

1. Se a versão nova chegou a carregar, execute `plugins.unload ChatArkland` e confira o encerramento.
2. Copie do backup a DLL e o `PluginInfo.json` anteriores.
3. Preserve o `config.json` atual se você não o alterou durante a manutenção.
4. Execute `plugins.load ChatArkland`.
5. Confira os logs e a comunicação com o serviço central antes de liberar a manutenção.

Se não for possível confirmar o unload ou o plugin continuar com erro, use uma parada normal apenas desse mapa, com salvamento confirmado, para fazer a recuperação. Não fique repetindo load/unload sem identificar o estado atual.

## Recarregar a configuração do StructureLimits

Para mudar uma configuração já suportada pelo plugin:

1. Faça backup do `config.json` do StructureLimits.
2. Edite ou salve pelo painel administrativo a configuração do servidor correto.
3. Quando editar pelo painel, confirme que a configuração foi gravada também no arquivo do plugin; salvar somente a configuração desejada do site não altera o arquivo nativo.
4. Envie pelo RCON:

```text
StructureLimits.Reload
```

5. Consulte:

```text
StructureLimits.Status
```

Confira o resultado da recarga e os valores efetivamente aplicados. Um pedido aceito ainda pode estar pendente; só considere concluído quando o estado indicar aplicação. O comando `/limites` permite conferir os nomes e as cotas no jogo.

Essa recarga preserva contagens e licenças em memória e não exige servidor vazio. Ela não substitui uma DLL antiga por uma nova e não ativa automaticamente a fiscalização de classes que ainda não foram validadas.

### Se trocar a DLL do StructureLimits

O unload/load elimina o estado em memória: a licença temporária de teste e a autoridade de fiscalização não devem ser presumidas após a troca. É necessário conferir o censo da nova execução, a certificação e a retenção antes de declarar o bloqueio ativo.

Consulte a [documentação atual do StructureLimits](../plugin/StructureLimits/README.md), que detalha a captura, auditoria e envio do certificado, e o [registro de homologação](../plugin/StructureLimits/HOMOLOGACAO_2026-11-27.md). Não reutilize um certificado de outra execução apenas porque a quantidade de estruturas coincide.

## Licença temporária para teste do extra

Com o escopo de fiscalização configurado ativo ou preparado, um administrador pode enviar no RCON:

```text
StructureLimits.License grant SEU_STEAMID64 30
```

Substitua `SEU_STEAMID64` pelo número de 17 dígitos do jogador. A duração aceita é de 1 a 60 minutos; o padrão é 30. Para retirar essa licença temporária:

```text
StructureLimits.License expire SEU_STEAMID64
```

Esses comandos não exigem reiniciar o mapa e não fazem compra, cobrança ou concessão comercial permanente. Em um escopo apenas preparado, a licença fica aguardando a ativação após a comprovação de retenção.

Com LEG 5 e extra de 25%, o extra é arredondado para cima: 2 vagas, capacidade total 7. O 8º posicionamento deve ser recusado. A expiração preserva estruturas existentes; novas colocações acima da capacidade primária voltam a ser recusadas.

## Site ou Discord mostram o mapa parado

Um mapa iniciado por uma tarefa externa pode continuar fora do estado acompanhado pelo gerenciador antigo. Isso pode fazer o painel mostrar parado mesmo com RCON respondendo e jogadores conectados.

1. Confira o mapa diretamente por `ListPlayers` e pela conexão no jogo.
2. Confira se o gerenciador reconhece o processo da instância correta.
3. Salve as alterações abertas antes de fechar ou atualizar o gerenciador.
4. A partir da versão 1.12.43, o gerenciador inclui reconciliação periódica de processos iniciados externamente; a correção depende de executar o aplicativo atualizado.

Ao sair pelo gerenciador atual, ele também pode encerrar a Web Store e o MariaDB portátil que administra. Portanto, reabrir o aplicativo não deve ser tratado como um simples botão de atualizar o painel: salve o trabalho aberto e reserve uma manutenção dos serviços centrais se for necessário atualizar o aplicativo. Os processos dos mapas são separados, mas as integrações da loja e do chat dependem desses serviços.

Não desligue um mapa saudável apenas para tentar corrigir o indicador de status. Também não considere uma janela oculta como sinal de servidor parado: o processo permanece no Gerenciador de Tarefas.

## Botões novos do gerenciador

O código foi ampliado com instalação de **Chat Arkland** e **StructureLimits**, seleção do mapa e indicação de versões. A atualização geral por servidor inclui esses plugins quando já estão instalados; instalar um deles pela primeira vez exige a escolha explícita do administrador.

Instalações novas do Chat Arkland começam em observação; é necessário conferir o cadastro e a ativação no painel do Chat Arkland do site. O StructureLimits começa desativado. Configurações existentes são preservadas e os backups ficam fora da pasta de plugins. Esses controles estão disponíveis a partir da versão 1.12.43 do gerenciador; versões anteriores precisam ser atualizadas.

Para ativar um Chat Arkland novo, confira `Local.ServerKey`, `Local.ApiUrl` e `Local.ApiKey` no arquivo desse mapa. Só depois da configuração e da retirada de eventual plugin de chat conflitante, ajuste `Local.ObserveOnly` e a ativação desse mapa no painel central. Preservar a configuração existente durante uma atualização evita refazer essa identificação.
