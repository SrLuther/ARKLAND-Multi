---
description: Conferência da integração entre a DLL ChatArkland e o serviço central após implantação.
applyTo: 'plugin/ChatArkland/**,plugin/arkshop_web/chat_arkland_*.py'
---

## Learnings

### A versão pública da WebStore não comprova o contrato do chat

Hotfixes distintos podem compartilhar `/api/version = 1.12.42`; confira o hash do executável efetivamente usado pelo processo, além do arquivo implantado e da origem de sua inicialização. Para `/licencas`, valide no cache real da DLL os campos `license_listing`, `license_listing_verified=true` e `license_listing_at` recente, separados de `licenses`, usado pelas tags. Em 29/11/2026, o serviço havia retornado ao executável anterior: identidade e tags sincronizavam, mas a listagem não existia; restaurar o artefato central validado recuperou o contrato sem reiniciar mapas ou alterar direitos. Confirmação dos dados recebidos não substitui a conferência visual da resposta do comando pelo jogador.
