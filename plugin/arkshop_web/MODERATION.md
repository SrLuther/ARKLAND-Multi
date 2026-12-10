# Moderation — etapa 1: persistência e APIs

> Atualização 05/12/2026: o plugin com coleta de tribos e relatórios ItemManager foi compilado e carregado no servidor 05. Consulte [estado de instalação, testes e limites](../Moderation/README.md). Este documento descreve a base inicial das APIs; as pendências abaixo não são funcionalidades concluídas.

Implementação iniciada a partir de [PROJETO_MODERATION_NOTIFICACOES_TRIBOS.md](../../docs/PROJETO_MODERATION_NOTIFICACOES_TRIBOS.md).
**Não é uma entrega completa do projeto e não está liberada para uso em produção.**

## Arquitetura e integração

- Backend existente: Flask, SQLAlchemy, sessões Steam e `admin_required`.
- Plugins existentes comunicam-se com o backend por HTTP autenticado com `api_key_required`; esta etapa reutiliza esse mecanismo.
- Referências de arquitetura: [tribe_routes.py](tribe_routes.py), [tribe_service.py](tribe_service.py) e [ShopTribeSync.cpp](../CustomShop/src/ShopTribeSync.cpp).
- Novos módulos: [moderation_service.py](moderation_service.py) e [moderation_routes.py](moderation_routes.py).
- Registro das rotas e migração aditiva no fluxo existente de [app.py](app.py).

## Banco

A inicialização existente executa `ensure_moderation_schema(engine)` com a mesma engine configurada para o site. Não há banco separado nem alteração de tabelas existentes.

- `moderation_notifications`: coleta original imutável em JSON, textos administrativos, datas UTC, status persistido e versão otimista.
- `moderation_history`: ações, administrador, data UTC e alterações dos campos/prazos.

A migração via SQLAlchemy `create_all` é idempotente e utiliza tipos portáveis para SQLite/MySQL. Nesta etapa, a execução real em MySQL ainda deve ser validada. Faça backup e aplique primeiro em homologação.

O status vencido é uma projeção calculada a cada leitura/transição. O status-base continua pendente/prorrogado no armazenamento; não existe tarefa de atualização física de status nesta etapa. Nenhum futuro consumidor deve ler apenas a coluna de status para decidir avisos.

## Endpoints

- `POST /api/plugin/moderation/collections`: chave de API existente e administrador da coleta na lista administrativa do site; cria exclusivamente rascunho.
- `GET /api/admin/moderation/notifications`: sessão administrativa; inclui snapshot e versão.
- `GET /api/admin/moderation/notifications/<id>/history`: histórico privado.
- `POST /api/admin/moderation/notifications/<id>/<action>`: ações `edit`, `publish`, `extend`, `resolve`, `cancel`.
- `GET /api/public/moderation/notifications`: sem login; somente publicadas; DTO por allowlist sem identificadores de jogadores, tribos ou servidor técnico.

Consultas aceitam `tribe_name`, `server_name`, `map_name`, `status`, `limit` (1–100) e `offset`. Status técnicos: `draft`, `pending`, `extended`, `expired`, `resolved`, `cancelled`.

### Relatórios de itens

`GET /api/admin/moderation/item-reports` alimenta os cartões do ItemManager, agrupados por Blueprint. O resumo de cada item mostra a captura mais recente: quantidade e pilhas, limite máximo, pesos unitário base/efetivo e cooldown (`minimum_use_interval`) em segundos. Esses valores vêm do relatório `/item` do jogo; não são inferidos do `.arkprofile`. A coleta atual é por item, não um snapshot em lote do inventário.

### Contrato da coleta

Objeto JSON com strings `tribe_id`, `tribe_name`, `server_id`, `server_name`, `map_name`, `admin_steam_id`; `owner` e lista `members` com `name`, `player_id`, `steam_id` (string, sem converter para float); coordenadas numéricas `latitude`, `longitude` e opcionais `world_x`, `world_y`, `world_z`. Identificadores Steam ausentes podem ser string vazia: não são inventados nem inferidos.

O horário de coleta é o recebimento UTC do backend nesta etapa. Coleta offline, instante original no servidor e idempotência por identificador de coleta ainda não estão implementados; não repetir automaticamente um POST após resposta ambígua.

### Edição e ciclo de vida

Toda ação exige `version` inteiro obtido na consulta administrativa. Conflito retorna HTTP 409 e exige recarga. `edit` aceita `theme`, `observations`, `considerations`, `deadline`, somente em rascunho. `publish` exige tema e prazo futuro. `extend` exige prazo futuro superior ao vigente e preserva ambos os prazos no histórico. `resolve` aceita `administrative_measures`, obrigatório após o vencimento; `cancel` encerra uma ocorrência ativa. Registros encerrados não podem ser reabertos.

Data sem horário (`YYYY-MM-DD`) vale até 23:59:59.999999 de America/Sao_Paulo. Data/hora sem offset é interpretada no mesmo fuso. Respostas devolvem UTC com offset; as futuras telas devem formatar explicitamente em America/Sao_Paulo. A dependência `tzdata` foi adicionada a [requirements.txt](requirements.txt) para disponibilizar dados IANA também no Windows; instale os requisitos antes de iniciar o backend.

## Testes locais

[tests/test_moderation.py](tests/test_moderation.py) cobre migração repetida, rascunhos privados, publicação inválida, DTO público, fim de dia em Brasília, resolução vencida, encerramento, prorrogações, versões obsoletas, validação de coleta, filtros e integração HTTP com autenticadores injetados. Os testes não acessam banco de produção nem servidor ARK.

Com o ambiente Python do projeto e dependências existentes:

```powershell
$env:PYTHONPATH='plugin/arkshop_web'
& .venv/Scripts/python.exe -m pytest plugin/arkshop_web/tests/test_moderation.py -q
```

## Próximas etapas obrigatórias

1. Plugin separado `Moderation`: conferir símbolos do SDK real, `/tribo`, permissão local, estrutura sob mira, integrantes offline/Steam IDs, coordenadas por mapa, confirmação privada e transporte resiliente.
2. Painel administrativo e página pública na SPA existente, navegação, cartões, confirmações e histórico público de prorrogações sem dados sensíveis.
3. Mídias: upload validado, autorização de rascunhos, remoção e rotina persistente de retenção 15 dias após resolução (sem aplicar aos cancelamentos).
4. Avisos individuais em jogo: presença, espera inicial de 15 minutos, recorrência compartilhada de 3 horas, claim concorrente e confirmação somente após envio, rechecagem de encerramento e proteção contra duplicidade.
5. Colunas indexadas e paginação SQL para filtros: a primeira etapa filtra snapshots em memória; não é adequada para grandes volumes.
6. Testes de disputa entre sessões/servidores em MySQL, autenticação real do aplicativo e integração ponta a ponta dos 28 cenários do projeto.

Não há nesta etapa destruição de estruturas, punições automáticas, envio de mensagens, publicação do site ou instalação em servidores. Não instalar um plugin incompleto nem considerar os avisos habilitados com estas APIs.
