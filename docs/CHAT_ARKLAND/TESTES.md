# Chat Arkland — matriz de validação

## Validações locais/simuladas

- Compilação x64 do plugin e testes nativos do núcleo.
- Contratos Flask/SQLAlchemy com SQLite temporário, incluindo validação de
  mensagens, deduplicação, transações, vínculo de Discord verificado e
  isolamento da configuração.
- Validação sintática do JavaScript com `node --check`.
- Verificação do pacote ZIP e dos hashes do manifesto.
- Instalação/atualização do plugin em árvore temporária: manifesto, DLL e
  configuração personalizada são verificados sem tocar em servidores reais.

Essas verificações não simulam integralmente as APIs internas do ArkServerAPI,
o Gateway Discord hospedado ou o comportamento do cliente dentro do jogo.

## Homologação pendente

Em ambiente isolado, após aprovação do responsável pelo banco e preparação de
um servidor ARK de teste:

1. Aplicar somente a migração revisada e aprovada, após backup e plano de
   rollback.
2. Confirmar conexão TLS/API autenticada entre plugin e serviço central.
3. Testar mensagem jogo→site→Discord e Discord→site→jogo, incluindo eco,
   deduplicação, reconexão, rate limit e Gateway indisponível.
4. Testar mensagens privadas, identidade Discord vinculada/não vinculada,
   controles administrativos e preservação do chat nativo quando o serviço
   falhar.
5. Confirmar que `config.json` e dados existentes sobrevivem a atualização e
   rollback.

Os servidores 01–04 estão em reinstalação. Portanto, os testes reais dentro do
jogo e contra o Gateway/servidores online não foram executados e continuam
pendentes; não declarar a integração operacional antes de concluir essa
homologação.
