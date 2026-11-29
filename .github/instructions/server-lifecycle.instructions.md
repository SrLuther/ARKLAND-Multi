---
description: Reconciliação de processos, status público e manutenção dos serviços do gerenciador.
applyTo: 'src/app_tek.py,src/asm_engine/asm_server_manager.py,src/discord_status_board.py,src/shop_integration.py,src/pages/customshop_panel.py'
---

## Learnings

### Início externo exige reconciliação antes da publicação do status

O 05 continuou PARADO no site e no Discord depois de iniciar por tarefa externa, embora RCON e a lista pública de jogadores confirmassem atividade. Reconcilie os processos pelo caminho/identidade da instância antes de publicar o estado do gerenciador; atualize o acompanhamento sem usar Start nem regravar INIs apenas para atualizar o indicador. Varreduras periódicas devem omitir avisos repetidos para instâncias realmente paradas/desativadas, preservando os diagnósticos do scan explícito de inicialização.

### Reabrir o gerenciador pode afetar os serviços centrais

O fluxo `_do_quit` chama `shutdown_shop_services`, que pode encerrar WebStore e MariaDB portátil. Não trate fechar/reabrir o app como um refresh sem impacto: preserve alterações abertas e planeje a manutenção central, mantendo separados os processos de jogo, os serviços centrais e o reload de configuração de um plugin.

### Instalação de plugins deve conferir o processo real

O indicador do gerenciador pode estar desatualizado; antes de substituir DLLs, confira também o processo sob o diretório do mapa selecionado. Preserve configurações/chaves e arquivos de runtime, mantenha backups fora de ArkApi/Plugins e empacote modelos sem credenciais. Instalações novas de ChatArkland começam em observação e StructureLimits desativado; atualizar plugins já instalados não autoriza instalar esses plugins novos silenciosamente em todos os mapas.
