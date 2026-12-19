# Relatório — reconciliação do código e correção do flood do Lumo

Data: 18/12/2026
Para: o operador do ARKLAND (visão geral, impactos e decisões). Os detalhes técnicos estão em seções separadas, no fim.

---

## 1. Resumo em um minuto

- **O problema que você viu:** o Lumo repetia o anúncio da BetLand no chat principal a cada 3–4 horas, mesmo sem ninguém conversando.
- **A causa:** o código tem **duas linhas de desenvolvimento** que se separaram em novembro e nunca foram juntadas. A correção para esse problema estava na linha antiga (v1.12.52). Os releases 1.12.53 a 1.12.58 saíram da outra linha (`main`), que **não tinha essa correção**. Foi uma regressão.
- **O que foi feito:** criei um branch separado em que as duas linhas foram juntadas, revisando conflito por conflito (66 arquivos). A regra "no mínimo 6 horas entre anúncios e só falar quando alguém conversou por último" voltou ao Lumo.
- **O que NÃO mudou ainda:** nada está em produção. O `main`, os servidores e a loja no ar continuam exatamente como estavam. Falta a sua autorização para juntar ao `main`, gerar um release e trocar a loja.
- **Enquanto isso:** deixe o anúncio automático da BetLand **desligado** no painel do Lumo. Esse é o único jeito de parar o flood hoje.
- **Decisões que dependem de você:** seção 9.

---

## 2. O que aconteceu, em linguagem simples

Imagine duas cópias do mesmo projeto:

| | Linha A: `release/v1.12.52-urgent` | Linha B: `main` |
|---|---|---|
| Origem | Saiu da v1.12.25 | Saiu da mesma v1.12.25 |
| O que recebeu | 60 commits de trabalho real (v1.12.26 → v1.12.52): Lumo, Chat Arkland, StructureLimits, Moderation, central de status | 9 commits, sendo 7 releases e 2 correções pontuais |
| Última versão | v1.12.52 | v1.12.58 |

As duas linhas mexeram nos mesmos arquivos sem nunca se encontrar. Quando os releases 1.12.53 em diante saíram do `main`, tudo o que existia só na linha A ficou para trás. Parte do que estava na linha A foi copiada à mão para o `main` em releases grandes (de 5 a 6 mil linhas cada), mas de forma incompleta.

**Consequência concreta:** a regra do Lumo "no mínimo 6 horas entre anúncios automáticos; nunca anunciar se a última mensagem do canal foi do próprio Lumo ou de outro bot" (commit `74a27a31`, v1.12.42) não existia no `main`. O `main` tinha a regra antiga: sorteio de 3 a 4 horas, sem olhar o canal. É exatamente o padrão do seu print: 02:08, 05:08 e 09:06, só o Lumo falando.

**Outras correções antigas podem ter voltado a falhar do mesmo jeito.** A junção traz de volta tudo o que a linha A tinha.

---

## 3. O que está em produção hoje

| Item | Estado em produção | Observação |
|---|---|---|
| Loja (WebStore) | Build local rotulado 1.12.58, feito em 15/12 a partir do `main` **com alterações ainda não commitadas** (Lumo e ChatArkland em andamento) | Tem a regra antiga do Lumo (flood). Não é gerenciada pelo ServerManager. |
| Moderation | 0.1.2, instalado em 17/12 nos 5 mapas por recarga a quente, sem reiniciar | Corrige stack, peso e remove o cooldown do `/item`. O código-fonte estava só na sua pasta, sem commit. Agora está preservado e commitado no branch. |
| StructureLimits | Instalado em 15/12 nos 5 mapas. Mapas 01–04 em modo observacional; o 05 manteve a configuração antiga | Detalhes na seção 7. |
| ItemManager (site) | Lista da comunidade vale para todos os mapas, remoção de itens Primal Fear, seleção para excluir | Funcionando. Se a lista aparecer vazia, é cache do navegador/Cloudflare: Ctrl+F5. |

Ponto importante: **parte do que está em produção só existia na sua pasta, sem commit.** Isso foi o que mais precisava de proteção, e foi feito.

---

## 4. O que foi feito, por data

**15/12**
- Instalação do StructureLimits e da mudança do ItemManager nos 5 mapas, com backup antes. Config criada em modo observacional nos mapas 01–04.
- Um crash do ArkEventHunt ocorreu na primeira subida do mapa 05. Reiniciei o processo que eu mesmo tinha iniciado, e o mapa subiu.

**17/12**
- Moderation 0.1.2 (stack, peso e cooldown): compilado, instalado nos 5 mapas por recarga a quente, com backups. Você testou em jogo: stack ×100000 e peso real 100 (e 50 ao dividir). O peso na tooltip/slot continua mostrando o do mod, porque o cliente não recebe esse valor do servidor.
- Botão "♻ Sem reiniciar" no gerenciador, para atualizar plugins sem reiniciar o servidor.
- Diagnóstico do flood do Lumo (print das 02:08, 05:08 e 09:06), com a causa descrita na seção 2.

**17–18/12: reconciliação**
1. Trabalho não commitado salvo no branch `wip/2026-12-17`. Ficaram de fora binários de build, a pasta aninhada `.local/` e os `config.json` com credenciais reais.
2. Pasta de trabalho separada criada, para o `main` e a sua pasta principal ficarem intocados.
3. As duas linhas foram juntadas: **66 conflitos** resolvidos por 5 agentes em áreas diferentes, com revisão minha.
4. O trabalho de hoje foi reaplicado por cima em um commit separado, para poder ser revertido em parte.
5. Testes e compilações rodados.

---

## 5. Estado do repositório

| Branch / commit | O que é |
|---|---|
| `main` (`28c0db95`, v1.12.58) | Intocado |
| `wip/2026-12-17` (`06110082`) | Cópia de segurança do trabalho não commitado, na base do `main` |
| `reconcile/v1.12.52-into-main` | **Branch de trabalho, pronto para revisão** |
| ↳ `131f1018` | Junção das duas linhas |
| ↳ `c084be42` | Trabalho de hoje reaplicado por cima |

Nada foi enviado ao remoto (sem push). O branch está na pasta `arkland-multi-reconcile`, ao lado da principal.

Também confirmei que **nenhum outro branch local tem commits perdidos**: tudo o que existe está em uma das duas linhas.

---

## 6. Como cada área foi resolvida e o impacto

### A. Gerenciador e release
- **Histórico de versões:** a junção automática duplicou tudo. Reconstruí a lista com 619 entradas, sem perder nenhuma, e a versão atual continua 1.12.58.
- **Build:** o `build.bat` agora compila todos os plugins, inclusive o StructureLimits, pelo script com trava e log exigido pelo AGENTS.md. A linha antiga compilava dois plugins duas vezes e ignorava a trava.
- **Instaladores no gerenciador:** reuni as melhorias dos dois lados. **Mudança de comportamento:** instalar ChatArkland ou Moderation agora **recusa** se o servidor selecionado estiver ligado, e nunca sobrescreve um `config.json` existente.
- **Aba de plugins:** removi os cards duplicados de Moderation, ChatArkland e StructureLimits.
- **Impacto:** o operador do gerenciador vê um aviso em vez de instalar por cima de um servidor ligado.

### B. ChatArkland
- O `main` já tinha o código reforçado. Mantive o dele e recoloquei um ajuste da linha A (a captura do chat poder limpar a tribo de um jogador).
- **Banco de dados:** a migração 001 só ganha linhas iniciais que **não fazem nada quando já existem**. Nenhuma estrutura mudou, e nenhuma migração nova é necessária. Seguro tanto para o banco que já roda a linha B quanto para um banco da linha A.
- **Impacto:** nenhum visível para jogadores. A versão continua 0.1.4 e o C++ é idêntico ao do `main`.

### C. Lumo, loja e central de status
- **Lumo:** a versão da linha A venceu. Ela contém o agendador de 6 horas, a espera por conversa humana e os anúncios da comunidade. O agendador antigo (sorteio de 3–4 horas) foi removido.
- **Loja (`app.py`):** havia rotas de ChatArkland registradas duas vezes e uma referência a funções que não existem. Corrigi e registrei cada módulo uma única vez.
- **Página principal (`index.html`):** a junção duplicou containers inteiros de páginas. Removi as cópias. Mantive o botão de ajuda só com o plaquinho de texto, como você pediu.
- **Impacto direto:** é aqui que o flood do Lumo acaba.

### D. Moderation
- O código do `main` não compilava sozinho: faltavam dois arquivos de cabeçalho que nunca foram commitados. Eles entraram.
- **Removido:** um atalho fixo do mapa 05 (identificador do servidor e variável de ambiente `MODERATION_PILOT05_ROOT`). A linha antiga já tinha removido de propósito. **Risco:** se alguma máquina de produção ainda dependesse dessa variável, as regras do mapa 05 deixariam de ser encontradas. Por isso peço uma verificação só de leitura antes do deploy (decisão 3).
- **README:** tirei caminhos de mapas, hash da DLL e comando de túnel SSH, que o AGENTS.md proíbe publicar.

### E. StructureLimits
- O `main` já era um superconjunto da linha A: nada da linha A estava faltando nele, e ele traz mais proteções. Mantive o do `main`.
- Aceita `LPG=0` apenas no modo observacional, porque o próprio gerenciador cria a config inicial assim. O modo com limites ativos continua exigindo limites configurados.
- A versão continua 0.9.20-dev.

---

## 7. Impactos de levar isso à produção

**Para os jogadores**
- Fim do flood do Lumo. Anúncios no máximo a cada 6 horas e só depois de conversa.
- Nenhuma mudança em stack, peso ou cooldown. Isso já está no ar desde 17/12.

**Para você e os administradores**
- Painel do Lumo: nova aba "Chat do Jogo" e opção de anúncios da comunidade, que a linha A já tinha.
- Gerenciador: instaladores mais rígidos (seção 6A) e o botão "Sem reiniciar".
- Se algo aparecer diferente ou faltando, é provável que seja funcionalidade da linha A que estava ausente.

**Para a operação**
- A loja precisa ser regerada (`.python-full`) e reiniciada. Ela fica fora do ar por alguns segundos.
- Os plugins instalados **não precisam ser reinstalados**: StructureLimits e ChatArkland são idênticos ao `main`. O Moderation 0.1.2 já está nos mapas.
- O comparador de versões passou a seguir SemVer: `0.9.20-dev` conta como mais antigo que `0.9.20`. Isso só importa quando um 0.9.20 final existir.

**Riscos que continuam abertos**
- Os 3 plugins foram compilados de novo. Os binários **não são reproduzíveis**, ou seja, hashes diferentes dos de produção mesmo com o mesmo código. O tamanho do StructureLimits (1.311.744 bytes) bate com o de produção.
- Testes em jogo do Moderation com cooldown e itens já existentes em dinos e caixas ainda não foram feitos.
- Nenhum build foi feito a partir do release final. Isso só acontece depois da sua autorização.

---

## 8. Verificação

| Verificação | Resultado |
|---|---|
| Testes do gerenciador (`tests/`) | 1010 passaram, 1 pulado, 1 falha antiga de ambiente (alias SSH) |
| Testes da loja (`plugin/arkshop_web/tests`) | 1723 passaram, 4 pulados, 1 falha esperada e documentada, 1 falha |
| Falha restante da loja | `test_map_members` (nome de jogador trocado). O agente da Área C viu o mesmo erro na v1.12.52 pura. Não testei no `main`, então não sei se vem da junção. |
| Build StructureLimits 0.9.20-dev | OK, exit 0 |
| Build Moderation 0.1.2 | OK, exit 0 |
| Build ChatArkland 0.1.4 | OK, exit 0 |
| Testes C++ nativos | StructureLimits e Moderation passaram |
| Marcadores de conflito restantes | Nenhum |

Observações:
- Os scripts de teste C++ chamam o executável sem caminho, e o cmd não o resolve neste ambiente. Rodei os executáveis diretamente.
- O build do StructureLimits e do ChatArkland exige as variáveis `OWNER_INDEXER_PYTHON` e `CHAT_PYTHON`.
- Não foi possível rodar Ruff, Mypy ou Pyright (não estão instalados no Python do projeto).
- Um agente compilou o CustomShop na pasta de trabalho, contra a instrução. Restaurei os binários ao estado do commit.
- Um agente rodou uma importação de teste do app fora do pytest. Conferi: a pasta de dados real da loja não recebeu nenhum arquivo novo.
- Dois agentes pararam pelo limite de uso antes de entregar relatório. Revisei o trabalho deles e corrigi o que faltou (testes do botão de ajuda e do Lumo, JavaScript morto do boneco).

---

## 9. Decisões que dependem de você

1. **Código de outra sessão.** O trabalho reaplicado inclui mudanças não commitadas de outra sessão que alteram como os servidores iniciam: proteção do formato de save do mundo, detecção de "mundo carregado" e monitor unificado de saúde. Estão no commit `c084be42`, que pode ser revertido sozinho.
   - **Recomendação:** deixar fora deste release e revisar à parte. Código que decide se um servidor pode ou não iniciar não deveria ir ao ar sem homologação própria.
2. **Captura do chat do jogo.** Hoje a captura continua ligada mesmo com o "chat do jogo do Lumo" desligado. Um teste cobra o contrário e foi marcado como falha esperada. Decida qual é o comportamento certo.
3. **Atalho do mapa 05 no Moderation.** Posso confirmar, só lendo, que a loja em produção não depende dele?
4. **Autorização do release.** Juntar o branch ao `main`, gerar a v1.12.59 e trocar a loja são três passos separados. Cada um precisa da sua autorização, e a troca da loja derruba o serviço por alguns segundos.

---

## 10. Outras pendências, fora desta reconciliação

- **Mapa 05, StructureLimits:** manteve uma configuração antiga com aplicação de limites ligada. O reinício de 15/12 a suspendeu ("sem snapshot completo anterior"). Precisa de recertificação.
- **Crash do ArkEventHunt na subida:** aconteceu no mapa 05 em 15/12 e no 04 em 17/12 (04:16), no mesmo ponto. Vale investigar.
- **Cache do navegador:** o arquivo `moderation.js` está em `?v=7`. Aumentar para `?v=8` evita lista vazia para quem não usa Ctrl+F5.
- **Teste em jogo do Moderation:** cooldown e itens que já existiam em dinos e caixas.
- **O que resta do antigo `main`:** o histórico de releases ficou intercalado. Quando o branch for ao `main`, a v1.12.59 passa a conter as duas linhas.

---

## 11. Segurança e limites respeitados

- Nenhum servidor, banco, serviço ou configuração em produção foi alterado nesta etapa.
- Nenhum `push`. Nenhum commit no `main`.
- Os `config.json` com credenciais reais ficaram fora de qualquer commit.
- Um único trecho sinalizado na varredura de segredos era um valor de teste fictício.
- As builds usaram o script com trava e log, em série.
- O README do Moderation não expõe mais caminhos, hash ou túnel.

---

## 12. Próximos passos recomendados

1. Você decide as decisões 1 e 2 (seção 9).
2. Faço a verificação só de leitura da decisão 3.
3. Junto o branch ao `main` e gero a v1.12.59, **sem instalar nada**.
4. Com a sua autorização expressa, regero a loja e a reinicio, com backup antes e conferência depois.
5. Você religa o anúncio automático da BetLand e acompanha as próximas 12 horas.
6. A partir daí, qualquer correção nova sai de um único `main`, e os branches antigos viram histórico. Isso evita repetir o problema.

---

## Anexo: referência técnica

- Pontos de divergência: base `7f2ab271` (v1.12.25). Linha A termina em `c00e1092` (tag v1.12.52). Linha B termina em `28c0db95` (v1.12.58).
- Commit da regra do Lumo recuperada: `74a27a31`.
- Relatório de continuidade com hashes e logs de build: `docs/ARKLAND_CONTINUITY_2026-12-17.md`.
- Logs de build: `.local/build-logs` na pasta de reconciliação.
