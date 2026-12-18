# Moderation

## Ajustes de atributos — homologação

O módulo opcional `EnableItemAttributes` lê `item_attributes.json` na pasta do
plugin. Ele configura limites individuais por classe de item; não substitui o
multiplicador global `ItemStackSizeMultiplier` do `GameUserSettings.ini` nem os
overrides `ConfigOverrideItemMaxQuantity` do `Game.ini`. O arquivo é um array de regras por `class_path`, com campos opcionais
`stack`, `stack_weight` (peso da pilha cheia) e `cooldown_seconds`. O painel
exporta uma regra a partir do rascunho, sem dados do jogador. Nenhum save de
outro mod é lido.

O módulo altera os valores padrão da classe de item na thread do jogo, após
o mundo ficar pronto. Compara o limite efetivo com o solicitado e rejeita a
regra se o Game.ini ou um multiplicador resultar em outro limite. Não grava
Game.ini, não altera as quantidades das pilhas existentes e não confirma
efeitos em instâncias já criadas ou em cooldowns próprios de mods.
O botão administrativo «Salvar regra neste mapa» grava o arquivo persistente;
rascunhos e alterações feitas somente em memória não sobrevivem ao reinício.
No próximo carregamento, o plugin reaplica o arquivo se
`EnableItemAttributes` estiver ativo naquele mapa. O módulo permanece
desligado por padrão. Reinicie o servidor para retirar ajustes de classe após
desativá-lo.

No painel, «Itens deste mapa» consulta esse arquivo e lista cada ajuste salvo;
relatórios antigos não cadastrados não viram opções extras no seletor de
servidores.
Ao resolver um servidor por `plugin_config_path`, a raiz é a pasta anterior a
`ShooterGame`; o próprio caminho do plugin é montado a partir dela. Os campos
`root`, `game_root`, `shooter_game_root` ou `install_dir` do catálogo de
servidores, quando presentes, têm precedência sobre `plugin_config_path`.

O gerenciador instala `Moderation.dll`, `PluginInfo.json` e a configuração
padrão. Atualizações preservam o `config.json` existente; pare o servidor
selecionado antes de substituir os arquivos do plugin.

Plugin único ASE/ArkServerAPI com **TribeNotifications** e **ItemManager**. Build de homologação: não representa a implementação integral das duas especificações.

Relatórios `/tribo` usam a transformação mundial da estrutura selecionada para
registrar coordenadas. Em estruturas anexadas a plataformas, a posição relativa
ao pai não deve ser interpretada como coordenada do mapa.

## Instalação confirmada — servidor 05, 05/12/2026

- DLL compilada MSVC x64 com o SDK existente e instalada em `E:/Mapas/05/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation` na máquina remota.
- SHA-256 conferido local/remoto: `6B862008E2E2A4F94BC9A480A131BD5020DD7ADBE5A229EF96C6BE77055E7A09`.
- `plugins.load Moderation` retornou `Successfully loaded plugin`.
- Log ArkApi confirmou `ItemManager reports enabled (/item)` e `Moderation 0.1.0-test ready`.
- Processo ARK 05 permaneceu ativo e respondendo; não houve reinício ou alteração de outros mapas.
- Nenhum jogador estava conectado na verificação anterior à carga. Comandos com jogador e privacidade contra todos os relays **ainda exigem homologação em jogo**.

## Teste no jogo

1. **`/tribo`:** administrador com cheat/admin ativo e Steam ID autorizado, olhando para uma estrutura próxima. Cria um rascunho, nunca publica. O Steam ID também precisa estar autorizado pelo backend.
2. **`/item`:** coloque o item no primeiro espaço da barra rápida (índice interno 0). Os demais itens são ignorados. O comando informa se a instância é empilhável com base no limite do jogo. Nenhum item é removido ou alterado.
3. Envie a descrição textual em até 60 segundos. A sessão intercepta o envio nativo antes dos callbacks comuns; comandos iniciados por `/` ou `!` não são descrições.
4. **`/item cancelar`:** cancela a sessão. Desconexão/mudança de controller e expiração também encerram a sessão.
5. Aguarde a confirmação privada de registro do backend. Falha HTTP não é sucesso; não existe retry automático nesta versão. Espere 60 segundos entre relatórios submetidos.
6. Consulte o console, confira conteúdo, histórico e ações. Relatórios de itens permitem **Negar** e **Resgatar**; aprovação e aplicação de personalizações ainda não estão habilitadas.

Não publicar descrições com dados reais sensíveis antes de testar o isolamento com duas contas em canais global/tribo e com o ChatArkland/Discord ativos. A interceptação foi validada por leitura do SDK e compilação, não por observação de um jogador nesta execução.

## Console de homologação

O servidor 05 utiliza temporariamente o **Moderation-Console.exe**, restrito a `127.0.0.1:27205`, com acesso ao banco MySQL central existente e chave específica para o plugin. As tabelas aditivas são `moderation_notifications`, `moderation_history` e `moderation_item_reports`. Não há dados de demonstração criados pelo console remoto.

O navegador desta máquina acessa o console remoto através de túnel SSH em **http://127.0.0.1:27205**. Não abrir essa porta no firewall nem publicar por proxy: o console local concede acesso administrativo por pressupor acesso à máquina/túnel autorizado.

O console foi iniciado em primeiro plano numa sessão SSH supervisionada, sem persistência automática. Se a conexão/processo encerrar ou a máquina reiniciar, iniciar novamente, no servidor:

```powershell
& E:/Mapas/05/ModerationConsole/Moderation-Console.exe --data-dir E:/Mapas/05/ModerationConsole/data --plugin-config E:/Mapas/05/ShooterGame/Binaries/Win64/ArkApi/Plugins/Moderation/config.json --shop-config E:/Mapas/05/ShooterGame/Binaries/Win64/ArkApi/Plugins/CustomShop/config.json
```

O plugin informa falha caso o console esteja indisponível; não conserva fila após reinício nem afirma entrega nessas condições. Não executar outra instância simultânea na mesma porta.

As páginas administrativa, pública e ItemManager também foram integradas ao [código da SPA](../arkshop_web/static/index.html). **O executável da loja de produção não foi substituído**: a publicação definitiva em arkland.com.br permanece pendente. A consulta pública no console serve para homologar o DTO e os cartões, não torna a página pública na internet.

Uma demonstração separada, com SQLite e exemplos fictícios, está em http://127.0.0.1:27206 nesta máquina. Ela não contém os registros reais do servidor.

## Configuração e build

Usar [configs/config.json](configs/config.json) como modelo, sem versionar credenciais reais. `WebUrl` deve ser HTTPS; HTTP só é aceito para `localhost`, `127.0.0.1` ou `::1` com `AllowInsecureLocalTest=true`. A chave é rejeitada se contiver caracteres de controle ou exceder o limite. `ServerId` identifica o servidor, não apenas o mapa. `AdminSteamIds` controla `/tribo` junto com o estado admin nativo. `/item` é público.

Compilar com [build_cl.bat](build_cl.bat). Binários em [bin/](bin/). O console é compilado pelo [spec dedicado](../../Moderation-Console.spec), sem catálogo privado incorporado.

O teste unitário da extração XYZ de transformações pode ser executado por
[build_tests.bat](build_tests.bat); ele compila e roda em `%TEMP%`, sem iniciar
o jogo ou escrever em `bin/`.

Instalações futuras: copiar DLL, PluginInfo e configuração para a pasta Moderation; carregar por RCON `plugins.load Moderation`. Para rollback, `plugins.unload Moderation` antes de retirar arquivos. Não sobrescrever DLL carregada.

## Resultado dos testes

- Compilação C++/link x64: sucesso, incluindo ItemManager.
- Backend: 16 testes passaram, incluindo ciclo de notificações, privacidade, conflito de versões, relatórios/recusa/resgate e restrição do console ao loopback.
- Flake8 E306/E128/E203 no arquivo informado: corrigidos e verificados.
- JavaScript: `node --check` sem erros.
- Navegador: edição de rascunho, confirmação/publicação, cartão público sem dados privados e abertura do ItemManager no console remoto verificadas.
- Comunicação console remoto/MySQL: HTTP 200 e consulta administrativa real sem erros.
- Ainda não testados com jogador: mira/tribo offline, IDs Steam offline, localização de estruturas anexadas a plataformas, inventário equipado, ambiguidades de instâncias e interceptação contra todos os plugins de chat.

## Limites desta primeira versão

Ainda pendentes: upload/limpeza de mídia, avisos individuais 15min/3h, deduplicação distribuída e entrega persistente; catálogo completo, importações, aprovação/configurações por destino e mutações de propriedades ItemManager. Stack e peso são configurados por valores da classe e atualização periódica do inventário do jogador, sem hook dedicado; não há integração de crafting/equipamentos ou suporte a inventários de dinos/estruturas. Cooldown usa hook de uso do item. Nenhum arquivo de outro plugin foi removido e nenhuma personalização/punição foi aplicada.

As sessões usam limites preliminares de homologação (60 segundos e 2000 bytes); não consolidam as decisões pendentes da especificação. A coleta de tribos lê o cache nativo com tamanho refletido: falha explicitamente se os dados não estiverem carregados. Steam ID não resolvido é vazio, nunca inventado. Coordenadas atuais vêm do componente raiz; estruturas anexadas exigem validação antes de uso administrativo definitivo.

Especificações: [TribeNotifications](../../docs/PROJETO_MODERATION_NOTIFICACOES_TRIBOS.md), [ItemManager](../../docs/PROJETO_MODERATION_ITEM_MANAGER.md). Detalhes HTTP/banco: [MODERATION.md](../arkshop_web/MODERATION.md).
