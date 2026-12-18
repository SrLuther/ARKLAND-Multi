# Chat Arkland — instalação e migração

## Limites desta release

O Chat Arkland permanece experimental até a homologação dentro do ARK e a
confirmação da comunicação com o Gateway Discord real. A publicação no
gerenciador não instala o plugin em servidores ativos. Não aplicar os arquivos
SQL nem iniciar o plugin em produção sem aprovação específica e plano de
rollback. Nenhuma migração ou alteração estrutural do banco foi executada nesta
atualização.

## Instalação pelo gerenciador

1. Selecione o servidor no gerenciador e abra **Plugins**.
2. Confira a versão/estado do ChatArkland e use a ação de instalação ou
   atualização.
3. A instalação coloca `ChatArkland.dll`, `PluginInfo.json` e `config.json` em
   `ShooterGame/Binaries/Win64/ArkApi/Plugins/ChatArkland`.
4. Atualizações substituem o binário e o manifesto, preservando o
   `config.json` já existente. Revise qualquer erro exibido antes de iniciar o
   servidor.
5. Faça backup dos arquivos e valide primeiro em uma instalação descartável.

O `config.json` empacotado não contém chave de API, identifica uma instância
vazia e mantém `ObserveOnly` habilitado. A chave interna é distribuída pelo
procedimento administrativo protegido; não a copie para repositórios, logs ou
configurações públicas.

## Banco central

O serviço precisa das tabelas descritas em `plugin/ChatArkland/migrations/`.
Esses arquivos são referências versionadas para revisão; não são executados
pelo gerenciador. O runtime valida o schema por metadados e leitura; não cria
tabelas, índices ou registros padrão durante inicialização ou requisições.
Preserve os dados e faça backup verificável antes de qualquer futura migração
aprovada.

O banco existente e os dados do site não foram alterados na preparação desta
release. Até a migração aprovada e a validação do backend, considere a ponte
indisponível; não interprete a presença da opção no gerenciador como prova de
conexão operacional.

## Bootstrap do runtime (release 1.12.54)

O backend passou a validar schema e registros obrigatórios somente por leitura. Ele não executa DDL nem insere valores padrão. O provisionamento deve ocorrer por migração revisada, manual e autorizada; esta release não executa nenhuma migração. Até o provisionamento e a validação do Gateway/Jogo, o chat permanece indisponível com resposta 503 explícita, sem afetar o chat nativo.

## Histórico da homologação (1.12.33–1.12.52)

> Registro preservado da linha de desenvolvimento 1.12.33–1.12.52. A partir da
> 1.12.54 o runtime **não** cria tabelas nem registros padrão: onde o texto abaixo
> menciona criação idempotente pela aplicação, vale a regra da seção **Banco
> central** acima (provisionamento somente por migração revisada e autorizada).
> As versões citadas (0.1.0, 1.12.33 etc.) referem-se àquela etapa; a versão
> atual do plugin está em `plugin/ChatArkland/plugin_version.txt`.

### Situação desta entrega

O desenvolvimento começou na branch `feature/chat-arkland`, a partir da 1.12.32, preservando o checkout original que possuía alterações locais. A Web Store 1.12.33 foi publicada e o plugin 0.1.0 foi instalado somente no piloto 05. O pacote do plugin continua experimental, aguardando os testes funcionais dentro do jogo. Veja o [registro da implantação](IMPLANTACAO_2026-11-26.md).

A investigação inicial encontrou KalsCrossChat no 05. Na implantação autorizada, o Ciano já havia parado o mapa e retirado o legado; a DLL nova foi copiada com o processo parado. Somente o 05 foi habilitado na configuração central. Instalar a DLL contra uma Web Store sem os endpoints novos não ativa o transporte.

### Pré-requisitos do piloto

1. Integrar a branch ao código atual revisado da Web Store, preservando as alterações locais. Atualizar o empacotamento pelos quatro módulos Chat Arkland já adicionados ao spec e pelos assets estáticos. Não publicar o checkout antigo do gerenciador sobre a versão mais recente.
2. Fazer backup consistente do banco central, configurações, executável e assets da Web Store. Preservar também o cadastro de servidores e as configurações do chat legado. Backups com credenciais devem permanecer privados.
3. Subir o backend atualizado em homologação, autenticado e com HTTPS. As tabelas do Chat Arkland são criadas de forma idempotente pela aplicação. As migrações SQL são alternativas para administração controlada, não comandos de limpeza automática; não executá-las em duplicidade nem aplicar `down` como tentativa de corrigir rede.
4. Conferir Administração → Chat Arkland: revisão, guild/canal do Lumo, token apenas como indicador de presença, mapas pela chave permanente e candidatos reais de licença. O sistema não substitui automaticamente um canal já configurado.
5. Escolher dois mapas de homologação para a validação cruzada. O 05 é o piloto anteriormente indicado pelo Ciano; nenhum outro mapa deve ser reiniciado sem autorização específica. Dois jogadores ou duas contas controladas são necessários para verificar privacidade, identificação e respostas entre mapas.

### Instalação observacional

1. Obter a config protegida do mapa no painel. Confirmar a ServerKey com o cadastro, ApiUrl do backend atualizado e ObserveOnly=true. Nunca copiar a ServerKey de outro mapa.
2. Verificar jogadores conectados e a janela de reinício autorizada. Salvar o mundo pelos procedimentos operacionais existentes antes de parar apenas o piloto; confirmar saída completa do processo. Não substituir DLL em uso.
3. Criar `ShooterGame/Binaries/Win64/ArkApi/Plugins/ChatArkland` e colocar apenas `ChatArkland.dll`, `PluginInfo.json` e `config.json`. Todas as dependências próprias do runtime ficam nessa pasta. Não copiar testes, objetos de compilação ou bibliotecas MySQL para Win64.
4. Iniciar somente o piloto e acompanhar o log do ArkApi. Confirmar `Chat Arkland 0.1.0 carregado`, ausência de erros de carregamento e `ChatArkland.Status`. A mensagem de Kals carregado significa observação forçada; não é defeito nem comprovação de relay.
5. No painel, confirmar contato recente, versão e revisão aplicada. O modo observacional não intercepta o chat e não substitui o mecanismo atual. Concluir a etapa de carga/desligamento seguro antes de avançar.

### Ativação isolada e homologação

1. Só depois de validar a observação e ter a janela autorizada, parar o piloto e arquivar externamente a pasta/configuração do chat legado para reversão. Não excluir permanentemente arquivos, não mexer em mapas de produção restantes e não deixar os dois encaminhamentos ativos no mesmo mapa.
2. Conferir que o chat próprio antigo do CustomShop continua desativado. Conferir outros plugins que registrem `/online`, `/pm`, `/r` ou `/joinleave`: o SDK executa comandos registrados antes dos callbacks. Conflitos devem ser isolados ou os comandos novos renomeados no painel. O Chat Arkland não remove registros de outros plugins.
3. Aprovar a participação do piloto no painel. Definir ObserveOnly=false no arquivo local do piloto parado e iniciar. Aprovar tags somente após revisar grupos, validade das licenças e hierarquia. Não inferir permissão pelo nome.
4. Executar o roteiro completo de [testes](TESTES.md), registrar horários, IDs e resultados. Não usar conversas privadas reais como conteúdo de log.
5. Validar um segundo mapa autorizado separadamente. Só considerar a substituição em produção depois de confirmar tráfego cruzado, Discord, Lumo, PM/ACK, transferência, reinício e falhas de rede sem duplicidade.

### Atualização

Preservar o `config.json` atual inteiro, banco e registro permanente de IDs. Comparar SchemaVersion e notas da versão; trocar somente a DLL/PluginInfo com processo parado. Nunca substituir o arquivo configurado pelo modelo de chave vazia incluído no ZIP. Publicações compartilhadas passam pelo painel e geram revisão nova. A atualização da DLL não deve reiniciar outros mapas.

### Reversão

- Configuração ruim: restaurar uma revisão pelo painel, que publica outra revisão. Não apagar a tabela de revisões ou IDs.
- Problema na DLL: salvar/parar apenas o piloto na janela autorizada, preservar sua config/cache, mover a pasta ChatArkland para arquivo externo, restaurar exatamente a configuração/versão do legado e iniciar o piloto. Confirmar que só um relay está ativo.
- Problema no backend: voltar ao executável/assets anteriores de forma controlada; manter tabelas e dados novos para análise. A DLL com rede indisponível preserva o chat nativo, mas isso não recupera automaticamente o relay antigo.
- Não executar `001_down.sql` rotineiramente. Ele destrói somente dados transitórios/configuração do próprio chat e preserva `chat_arkland_players`; exige backup e aprovação. Nunca misturar cópias incompatíveis do contador e associações SteamID→ID.

### Diagnóstico

- `ChatArkland.Status` no console: rede, observação, revisão e tamanhos de fila. Não executa comandos recebidos do Discord.
- Debug no painel produz contadores e estado a cada 30 segundos, sem texto das conversas, chaves ou tokens.
- Sem comunicação recente: conferir endpoint, autenticação, TLS, DNS e se o backend atualizado está publicado. Não apagar saves nem trocar portas do jogo como solução para o chat.
- Observação permanente: conferir Local.ObserveOnly, participação do mapa e KalsCrossChat.dll carregada. Alterar o arquivo de um plugin carregado não descarrega sua DLL.
- Revisão pendente: comparar revisão publicada/aplicada, esperar cache central e PollRate; checar validação e capacidade de gravar o cache local.
- Discord incerto: o envio pode ter chegado ao Discord apesar da falta de confirmação. Não reprocessar às cegas; consultar o evento no canal antes de qualquer decisão manual.
- IDs públicos: preservar banco e contador; nunca "corrigir" divergência zerando IDs. Conferir bootstrap ServerKey e identidade do cadastro antes de qualquer migração.
