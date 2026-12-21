# Changelog — Moderation

## [0.1.3] - 2026-12-21

- PLG-13: coleta de estrutura valida `RootComponentField()` nulo antes de chamar `IsValidLowLevelFast` (evita desreferência de ponteiro nulo). Scripts de teste `build_tests.bat` corrigidos (PLG-12).

## [0.1.2] - 2026-12-17

- `/item` não tem mais intervalo de 60 segundos entre relatórios; o jogador pode
  enviar um novo relatório assim que concluir o anterior.
- ItemAttributes: peso e pilha passam a valer para itens que já existiam antes
  da regra em qualquer inventário do servidor (jogador, dinos, baús). O plugin
  corrige a instância em `UPrimalItem.GetItemWeight` e recalcula o peso
  carregado dos jogadores online. Antes, só a classe mudava e itens carregados do
  save mantinham o peso original.
- Limite conhecido: a dica do item no jogo do jogador continua mostrando o peso
  original do mod, porque o cliente calcula esse texto com os próprios arquivos
  do mod; o peso efetivo (carga, sobrecarga e total exibido) é o do servidor.

## [0.1.1] - 2026-12-14

- HTTP sem TLS foi restringido a `localhost`, `127.0.0.1` ou `::1` com a
  opção de teste local habilitada; a chave também rejeita caracteres de controle
  e limites excessivos antes de iniciar o transporte.
- A coleta `/tribo` agora rejeita cache nativo de tribos inconsistente e ponteiro
  ausente antes de percorrer o array refletido.
- Falhas ao confirmar avisos preservam e deduplicam recibos que chegaram enquanto
  a requisição estava em andamento, evitando perder confirmações pendentes.
- Relatórios `/tribo` agora calculam latitude/longitude e XYZ a partir da
  transformação mundial do componente raiz, preservando coordenadas corretas
  para estruturas anexadas a plataformas, jangadas e outros pais.
- Build x64 serial concluído pelo runner com exit code 0 (701.952 bytes,
  SHA-256 `9B73D562C0873292EEBC4FECFC35E65E91A1EF2963157079D59218A4AF1F1F4A`);
  saída e configuração de teste ficaram em `%TEMP%`. Homologação em jogo e
  instalação continuam pendentes.
- Teste isolado `build_tests.bat` aprovado para conversão da translação mundial
  de FTransform em XYZ e para a política de HTTP loopback/chave segura.

## [0.1.0] - 2026-12-08

- Primeira versão distribuída pelo gerenciador ARKLAND Multi.
- Suporte à instalação e atualização com preservação da configuração existente.
- Primeiro pacote de homologação do plugin opcional de notificações de tribo e
  relatórios de itens, com o ItemManager e as regras de atributos por mapa
  desativados por padrão.
- Inclui as limitações e os passos de validação documentados em `README.md`;
  não representa certificação para habilitação geral em produção.
