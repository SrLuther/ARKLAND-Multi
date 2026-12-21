<!--
Registro do prompt da Fase 1.1, recebido do operador em 2026-12-21.
O conteudo abaixo e a copia integral do prompt, sem alteracoes. Este comentario e a unica adicao.
Registrado apenas como documentacao: a execucao da Fase 1.1 depende de ordem do operador.
-->

# ARKLAND — PLANO DE RECUPERAÇÃO E INTEGRIDADE

## FASE 1.1 — CONSOLIDAÇÃO, HOMOLOGAÇÃO E FORTALECIMENTO DAS PROTEÇÕES

## 1. Contextualização

A Fase 1 do Plano de Recuperação e Integridade do ARKLAND foi executada e declarada concluída com ressalvas.

Após análise do relatório entregue, foi concedida aprovação parcial dos trabalhos realizados. Entretanto, ainda existem limitações técnicas, evidências não reproduzidas, proteções incompletas e riscos que impedem a autorização imediata da Fase 2.

A presente etapa tem como objetivo consolidar, fortalecer e homologar os mecanismos de proteção implementados anteriormente.

Não se trata de reiniciar a Fase 1, substituir indiscriminadamente suas implementações ou antecipar correções funcionais.

O trabalho existente deverá ser preservado, revisado, complementado e validado.

### Documentos obrigatórios de referência

Leia integralmente, antes de iniciar:

- `docs/audits/ARKLAND_RECOVERY_PHASE_01.md`
- `docs/audits/ARKLAND_AUDITORIA_INTEGRIDADE_E_REGRESSOES.md`
- `docs/PROMPTS/FASE_01_PLANO_DE_RECUPERACAO_E_INTEGRIDADE.md`
- `docs/audits/RELEASE_GATES.md`
- `docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md`
- `docs/AGENT_COORDINATION.md`
- `docs/RECOVERY_CHANGELOG.md`
- `AGENTS.md`
- Documentação de proteção de credenciais.
- Registros e evidências dos backups.
- Evidências produzidas pelos subagentes na Fase 1.

Caso algum documento esteja indisponível, registre a ausência e avalie seu impacto antes de prosseguir.

Não presuma o conteúdo de documentos indisponíveis.

---

## 2. Estado conhecido do projeto

Considere os seguintes dados como referência histórica da conclusão da Fase 1, e não como confirmação automática do estado atual:

| Elemento | Estado registrado |
|---|---|
| Versão oficial | 1.12.58 |
| Main | `28c0db95` |
| Branch reconciliada | `reconcile/v1.12.52-into-main` |
| HEAD reconciliado | `c084be42` |
| Branch de recuperação | `recovery/phase-01-development-integrity` |
| Worktree de recuperação | `D:\DOC\arkland-recovery-phase01` |
| Worktrees inventariadas | 38 |
| Worktrees com alterações pendentes | 27 |
| Branches | 48 |
| Tags | 545 |
| Stashes | 10 |
| Referências restauradas | 1.696 |
| Testes de isolamento aprovados | 104 |
| Ruff | 166 diagnósticos |
| Mypy | 492 diagnósticos |
| Pyright | 3.508 diagnósticos |
| Achados do scanner de segredos | 82 |
| Alertas adicionais | 12 |
| Release oficial | Bloqueado |

Verifique o estado atual antes de qualquer intervenção.

Caso existam alterações posteriores à Fase 1, preserve-as e identifique sua origem, sem presumir que sejam descartáveis.

---

## 3. Autorização concedida

Autorizo exclusivamente:

1. Preservação complementar de trabalhos existentes.
2. Correção das permissões dos backups sensíveis.
3. Auditoria local de segredos e credenciais, sem exposição de valores.
4. Homologação independente dos mecanismos de proteção.
5. Fortalecimento da integridade dos validadores.
6. Implementação de um executor oficial e isolado de testes.
7. Padronização da baseline de análise estática.
8. Resolução dos conflitos de governança no `AGENTS.md`.
9. Inventário e classificação das worktrees existentes.
10. Correções estritamente relacionadas aos mecanismos de proteção.
11. Testes controlados dos mecanismos de proteção.
12. Documentação, evidências e commits locais em ambiente exclusivo da Fase 1.1.

A autorização não abrange correções funcionais do ecossistema ARKLAND.

---

## 4. Proibições absolutas

Permanecem proibidos:

- Merge na `main`.
- Push para qualquer referência remota.
- Force-push.
- Publicação de releases.
- Alteração da versão oficial.
- Criação de tags oficiais.
- Publicação de instaladores.
- Deploy.
- Atualização de plugins em produção.
- Reinicialização de servidores ou serviços.
- Acesso SSH à infraestrutura.
- Acesso a bancos de dados reais.
- Alteração de configurações operacionais.
- Acesso ao Discord real para testes.
- Chamadas reais às APIs NVIDIA ou OpenAI.
- Reinserção ou rotação de credenciais.
- Exclusão de branches, stashes ou worktrees.
- Exclusão de trabalhos de outras sessões.
- Reescrita destrutiva do histórico Git.
- Limpeza generalizada de arquivos.
- Correções funcionais.
- Correções generalizadas de lint, tipagem ou compilação.
- Alterações nas regras de negócio dos plugins.
- Desativação de mecanismos de segurança para facilitar testes.
- Manipulação de testes para produzir resultados artificialmente positivos.
- Alteração silenciosa de contratos funcionais.
- Configuração remota do GitHub.
- Instalação global de dependências.
- Instalação de hooks nos ambientes compartilhados sem autorização específica.

Não execute operações como:

- `git reset --hard`
- `git clean`
- `git gc`
- `git prune`
- `git push`
- `git push --force`
- `git stash drop`
- `git worktree remove`

Não execute operações equivalentes que produzam os mesmos efeitos.

### Restrições de rede

Esta etapa deverá ser executada offline.

Não execute `git fetch`, `git pull`, `git ls-remote`, comandos do GitHub CLI, instalações provenientes de índices públicos ou qualquer operação que estabeleça comunicação externa.

Utilize dependências locais disponíveis, caches existentes e ambientes descartáveis.

Caso uma validação dependa obrigatoriamente de acesso externo, registre-a como pendente e solicite autorização específica.

Não repita os desvios de rede registrados na Fase 1.

---

## 5. Ambiente exclusivo da Fase 1.1

Antes de iniciar:

1. Identifique o HEAD atual da branch de recuperação.
2. Verifique alterações rastreadas e não rastreadas.
3. Identifique sessões concorrentes.
4. Preserve os trabalhos pendentes.
5. Registre o estado inicial.

Crie uma branch local exclusiva, preferencialmente:

`recovery/phase-01-1-protection-homologation`

Utilize como base o estado validado da Fase 1.

Crie uma worktree exclusiva, preferencialmente:

`D:\DOC\arkland-recovery-phase01-1`

Caso já exista uma branch ou worktree correspondente, investigue seu conteúdo e preserve o trabalho existente antes de decidir como proceder.

Não trabalhe diretamente na pasta principal, na `main`, na branch reconciliada ou na worktree original da Fase 1.

A branch original da Fase 1 deverá permanecer intacta.

Registre:

- Branch de origem.
- Commit de origem.
- Branch de destino.
- Caminho da worktree.
- Estado inicial.
- Identificação da sessão.
- Escopo autorizado.
- Trabalhos preexistentes.
- Sessões concorrentes.
- Referências de preservação.

---

## 6. Preservação complementar da worktree 02

A Fase 1 identificou que o conteúdo dos arquivos não rastreados da worktree 02, relacionada ao sandbox `release-1.12.7`, não foi preservado.

Somente o patch dos arquivos rastreados e a lista dos arquivos não rastreados foram armazenados.

### Objetivos

- Verificar se a worktree ainda existe.
- Verificar se os arquivos não rastreados continuam disponíveis.
- Preservar seu conteúdo integral, quando possível.
- Identificar a relevância técnica dos arquivos.
- Comprovar a capacidade de recuperação.

Não repita indiscriminadamente a operação de `git add` que anteriormente ficou travada.

Utilize métodos não destrutivos, como cópias verificadas, arquivos compactados, snapshots independentes ou outros mecanismos adequados.

### Requisitos

Para cada arquivo recuperado, registre:

- Caminho relativo.
- Tamanho.
- SHA-256.
- Categoria.
- Método de preservação.
- Resultado da validação.
- Presença de informações sensíveis, sem exposição de valores.

Separe arquivos sensíveis dos backups destinados ao versionamento.

Valide a recuperação em ambiente temporário isolado.

Caso algum arquivo não exista mais:

- Não invente seu conteúdo.
- Não declare recuperação bem-sucedida.
- Registre sua ausência.
- Investigue referências alternativas disponíveis localmente.
- Classifique o possível impacto da perda.
- Apresente as limitações restantes.

Não exclua a worktree original.

---

## 7. Segurança do backup B5

A Fase 1 registrou falha na aplicação das permissões explícitas do backup B5, que contém configurações sensíveis.

O backup encontra-se na estrutura:

`C:\Users\Ciano\ARKLAND-recovery-backups\BK-20261221-0130\`

### Objetivos

- Identificar a localização efetiva do B5.
- Inspecionar as permissões atuais.
- Identificar permissões herdadas e explícitas.
- Restringir acessos desnecessários.
- Preservar a capacidade de recuperação pelo operador.

### Procedimento

Antes de alterar permissões:

1. Registre as ACLs existentes.
2. Identifique o proprietário.
3. Identifique as contas autorizadas.
4. Prepare um procedimento de rollback.
5. Valide a sintaxe dos comandos em ambiente descartável.

Aplique o princípio do menor privilégio.

Não bloqueie o acesso legítimo do operador nem de contas essenciais do sistema.

Não altere permissões da pasta de usuário inteira, do volume, do repositório principal ou de outros backups.

Restrinja a intervenção ao B5 e aos arquivos sensíveis diretamente abrangidos pela autorização.

### Validação obrigatória

Comprove:

- Que as permissões pretendidas foram efetivamente aplicadas.
- Que o operador mantém acesso.
- Que acessos desnecessários foram removidos.
- Que os arquivos não foram alterados.
- Que os hashes permanecem íntegros.
- Que a recuperação continua possível.

Não imprima o conteúdo dos arquivos sensíveis.

Caso a alteração não possa ser realizada com segurança, preserve o estado existente e solicite autorização adicional.

---

## 8. Auditoria dos segredos e credenciais

A Fase 1 registrou:

- 82 achados do scanner.
- 12 alertas adicionais.
- 12 arquivos rastreados que também correspondem ao `.gitignore`.
- Possíveis valores sensíveis em configurações versionadas.
- Ausência de auditoria suficiente do histórico Git.

### Escopo prioritário

Investigue especialmente:

- `plugin/CustomShop/bin/config.json`
- `docs/config.json`
- `plugin/Moderation/bin/config.json`
- `cloud_credentials.json`
- Arquivos `.env`.
- Configurações dos demais plugins.
- Chaves SSH.
- Tokens Discord.
- WebApiKeys.
- Credenciais MySQL.
- Chaves NVIDIA e OpenAI.
- Backups de configurações.
- Logs.
- Fixtures de testes.
- Histórico Git local.
- Referências históricas preservadas.
- Stashes e snapshots, quando tecnicamente aplicável.

### Classificação obrigatória

Cada achado deverá receber uma classificação:

- Segredo real confirmado.
- Possível segredo real.
- Credencial fictícia de teste.
- Placeholder.
- Exemplo documental.
- Falso positivo.
- Configuração sensível sem credencial.
- Indeterminado.

Não classifique um valor como falso positivo apenas porque não foi possível confirmar sua validade.

Não teste credenciais contra serviços reais.

### Proteção das informações

É proibido incluir valores sensíveis em:

- Relatórios.
- Logs.
- Commits.
- Prompts de subagentes.
- Mensagens de terminal capturadas.
- Evidências públicas.
- Arquivos temporários desprotegidos.

Utilize identificadores opacos e referências de localização.

Não publique hashes simples de credenciais de baixa entropia que possam facilitar sua descoberta.

### Histórico Git

Realize auditoria local, somente leitura, para determinar se possíveis segredos estão presentes em commits anteriores.

Não reescreva o histórico.

Não remova arquivos do índice.

Não altere configurações operacionais.

Não rotacione credenciais.

### Relatório de segurança

Para cada achado, informe:

- Identificador.
- Arquivo ou referência histórica.
- Categoria.
- Nível de confiança.
- Possível impacto.
- Presença no histórico.
- Situação atual.
- Remediação recomendada.
- Necessidade de autorização adicional.

Diferencie claramente:

- Evidência de armazenamento indevido.
- Evidência de exposição.
- Evidência de utilização indevida.
- Ausência de evidência.
- Impossibilidade de verificação.

A ausência de evidência de vazamento não deverá ser apresentada como comprovação de inexistência de vazamento.

A eventual necessidade de rotação deverá ser recomendada ao operador, nunca executada automaticamente.

---

## 9. Homologação independente dos mecanismos de proteção

A Fase 1 apresentou 15 cenários obrigatórios, mas parte das validações permaneceu apenas como resultado relatado pelos subagentes.

Nesta etapa, todos deverão ser reproduzidos independentemente.

### Cenários obrigatórios

| ID | Cenário | Resultado esperado |
|---|---|---|
| H01 | Branch local desatualizada | Bloqueio |
| H02 | Histórico divergente | Bloqueio |
| H03 | Versão duplicada | Bloqueio |
| H04 | Tag inconsistente | Bloqueio |
| H05 | Changelog sem evidência | Bloqueio |
| H06 | Binário incompatível com manifesto | Bloqueio |
| H07 | Árvore inadequada para publicação | Bloqueio |
| H08 | Teste tentando escrever fora do ambiente autorizado | Bloqueio |
| H09 | Credencial fictícia indevida em commit | Bloqueio |
| H10 | Teste desabilitado sem justificativa | Bloqueio |
| H11 | Novo diagnóstico estático | Bloqueio |
| H12 | Falha de validação antes de release | Bloqueio |
| H13 | Sessão interrompida com alterações pendentes | Preservação e bloqueio de sobreposição |
| H14 | Recuperação de backup | Recuperação comprovada |
| H15 | Informação obrigatória indisponível | Bloqueio fail-closed |

### Requisitos adicionais

Não utilize o repositório real como ambiente experimental.

Crie repositórios locais descartáveis e remotos simulados em diretórios locais.

Para validações que dependam de frescor remoto, utilize referências locais controladas e cenários simulados.

Não consulte o GitHub real.

Reproduza também, em clone descartável e offline, os vereditos de continuidade contra as referências históricas relevantes preservadas.

### Independência

O agente principal deverá reproduzir pessoalmente os 15 cenários.

Não aceite exclusivamente:

- Afirmações de subagentes.
- Resumos anteriores.
- Capturas de tela sem contexto.
- Existência de arquivos de teste.
- Quantidade de testes aprovados.
- Resultados de execução sem identificação do código avaliado.

Para cada cenário, registre:

- Identificador.
- Commit avaliado.
- Ambiente.
- Comando executado.
- Condição simulada.
- Resultado esperado.
- Resultado obtido.
- Código de saída.
- Evidência.
- Responsável pela execução.
- Resultado da reprodução independente.
- Limitações.
- Parecer final.

Inclua também cenários positivos para comprovar que operações legítimas não são bloqueadas indiscriminadamente.

---

## 10. Integridade dos validadores e gates

A auditoria identificou que os mecanismos de validação podem ser modificados de forma a produzir resultados artificialmente positivos.

Exemplo: substituir um script de validação por uma implementação que sempre retorna sucesso.

### Objetivo

Fortalecer a cadeia de confiança dos mecanismos de proteção.

Investigue:

- `scripts/check_release_gates.py`
- `scripts/check_release_continuity.py`
- `scripts/check_secrets.py`
- `scripts/check_test_integrity.py`
- `scripts/check_changelog_evidence.py`
- `scripts/static_analysis_baseline.py`
- `scripts/release_manifest.py`
- `scripts/agent_task_registry.py`
- `_release.ps1`
- `.githooks/`
- `ark_test_isolation/`
- `pytest.ini`
- Configurações de CI.
- Configurações de análise estática.
- Manifestos de evidências.
- Arquivos que definem os critérios de aprovação.

### Implementações esperadas

Implemente, quando tecnicamente adequado:

1. Inventário dos arquivos críticos de validação.
2. Manifesto de integridade com hashes verificáveis.
3. Identificação da versão dos validadores utilizados.
4. Detecção de alterações não autorizadas.
5. Registro obrigatório de alterações nos mecanismos de proteção.
6. Exigência de revisão independente para alterações críticas.
7. Vinculação das evidências ao commit e à árvore de código avaliados.
8. Invalidação de evidências quando o código ou os validadores forem modificados.
9. Bloqueio quando evidências obrigatórias estiverem ausentes, inválidas ou desatualizadas.
10. Proteção contra substituição de resultados de execução.
11. Detecção de alterações relevantes nas configurações de validação.
12. Validação da estrutura e coerência dos relatórios de execução.

### Cadeia de confiança

Não considere suficiente um manifesto que possa ser alterado silenciosamente pelo mesmo agente que modifica o validador.

Investigue mecanismos de referência confiável independente do código avaliado.

Utilize referências históricas preservadas, manifestos externos protegidos ou mecanismos equivalentes, dentro do escopo local autorizado.

Documente a raiz de confiança adotada.

Reconheça expressamente que proteções exclusivamente locais não são invioláveis diante de um agente com permissões suficientes para alterar todos os seus componentes.

A proteção remota do GitHub permanece pendente de autorização.

### Testes adversariais

Simule, em ambiente descartável:

- Validador substituído por `exit 0`.
- Validador removido.
- Validador alterado após execução dos testes.
- Manifesto adulterado.
- Evidência reutilizada de outro commit.
- Evidência incompleta.
- Evidência incompatível com o código avaliado.
- Configuração de análise estática reduzida artificialmente.
- Alteração não revisada em arquivo crítico.
- Desativação de gate obrigatório.
- Tentativa de aprovar release com resultados fabricados.

Todos os cenários inválidos deverão resultar em bloqueio ou em limitação explicitamente identificada.

Não declare inviolabilidade quando ela não puder ser comprovada.

---

## 11. Fortalecimento da proteção contra manipulação de testes

A Fase 1 reconheceu que alterações como substituir uma asserção legítima por `assert True` não são necessariamente detectadas.

Complemente os mecanismos existentes.

Investigue a possibilidade de detectar:

- Asserções constantes.
- Asserções tautológicas.
- Redução de verificações relevantes.
- Remoção de casos de teste.
- Substituição indevida de valores esperados.
- Introdução de mocks que eliminem o comportamento avaliado.
- Exceções ignoradas indevidamente.
- `skip`, `xfail` e `importorskip` injustificados.
- Alteração artificial de tolerâncias.
- Redução de cobertura.
- Exclusão de suítes.
- Alteração de fixtures que mascare falhas.
- Supressão de diagnósticos.
- Alteração do próprio mecanismo de detecção.

Não modifique testes funcionais nesta etapa, exceto quando estritamente necessário para proteger ou homologar os mecanismos de isolamento autorizados.

Não presuma que análise estática consegue comprovar equivalência semântica de testes.

Alterações relevantes deverão exigir justificativa, evidência e revisão independente.

---

## 12. Executor oficial e obrigatório de testes

A Fase 1 implementou uma guarda de isolamento, mas determinados argumentos do pytest ainda permitem desativá-la.

### Objetivo

Criar um ponto de entrada oficial para execução dos testes do ARKLAND, operando em modo fail-closed.

Utilize nomenclatura compatível com a estrutura existente, preferencialmente:

`scripts/run_tests_isolated.py`

Antes de criar um novo executor, investigue se já existe mecanismo equivalente que possa ser fortalecido.

### Requisitos

O executor deverá:

1. Criar ambiente temporário exclusivo.
2. Estabelecer o isolamento antes das importações críticas.
3. Confirmar que a guarda está ativa.
4. Executar autotestes da proteção.
5. Redirecionar caminhos sensíveis.
6. Utilizar credenciais fictícias.
7. Bloquear acesso indevido a dados reais.
8. Bloquear comunicação externa não autorizada.
9. Aplicar proteção aos subprocessos.
10. Impedir parâmetros que desativem mecanismos obrigatórios.
11. Registrar ferramentas e versões utilizadas.
12. Registrar o commit e a árvore avaliados.
13. Registrar resultados e códigos de saída.
14. Invalidar evidências em caso de violação do isolamento.
15. Encerrar subprocessos próprios de maneira controlada.
16. Bloquear a execução quando não houver garantias suficientes.

### Integrações

Revise os pontos de entrada existentes:

- Scripts de testes.
- Tarefas do VS Code.
- Configurações de CI.
- Gates de release.
- Documentação.
- Instruções do `AGENTS.md`.

Quando estiver dentro do escopo local autorizado, direcione-os ao executor oficial.

Não altere configurações remotas.

### Testes obrigatórios

Simule:

- Guarda ausente.
- Guarda desativada.
- Configuração de isolamento inválida.
- Tentativa de execução com `--noconftest`.
- Tentativa de sobrescrever `addopts`.
- Subprocesso sem isolamento.
- Escrita fora do ambiente autorizado.
- Leitura de credencial real simulada.
- Acesso externo não autorizado.
- Falha durante a inicialização.
- Evidência gerada sem isolamento.
- Execução legítima com isolamento ativo.

A execução oficial deverá ser recusada quando a proteção não estiver comprovadamente ativa.

Não utilize arquivos reais do operador para testar o bloqueio.

Utilize sentinelas e ambientes descartáveis.

### Limitações

Diferencie:

- Proteção contra acidentes.
- Proteção contra configuração inadequada.
- Proteção contra manipulação deliberada.
- Sandbox efetiva do sistema operacional.

Não declare que o executor impede qualquer execução arbitrária de Python ou código nativo no computador.

---

## 13. Padronização da baseline de análise estática

A Fase 1 estabeleceu a seguinte baseline:

| Ferramenta | Versão registrada | Diagnósticos |
|---|---|---:|
| Ruff | 0.17.8 | 166 |
| Mypy | 2.5.0 | 492 |
| Pyright | 1.1.414 | 3.508 |

Total registrado: 4.166 diagnósticos.

Esses valores não são diretamente comparáveis aos números da auditoria original, pois os escopos e configurações diferem.

### Objetivos

- Garantir reprodutibilidade.
- Preservar a baseline histórica.
- Padronizar o ambiente.
- Detectar novos diagnósticos individualmente.
- Evitar que a redução de um erro masque a introdução de outro.

### Requisitos

Registre:

- Versão do Python.
- Versões das ferramentas.
- Dependências relevantes.
- Configurações utilizadas.
- Variáveis de ambiente relevantes.
- Diretórios avaliados.
- Arquivos incluídos e excluídos.
- Comandos executados.
- Commit e árvore avaliados.
- Hash das configurações.
- Identificação do ambiente.

Preserve os registros anteriores.

Não sobrescreva silenciosamente baselines históricas.

### Comparação individual

Não utilize somente a quantidade total de diagnósticos.

Compare, quando possível:

- Ferramenta.
- Código da regra.
- Arquivo.
- Símbolo ou contexto.
- Mensagem normalizada.
- Identidade do diagnóstico.

Considere deslocamentos legítimos de linhas.

Classifique:

- Diagnóstico preexistente.
- Diagnóstico resolvido.
- Diagnóstico novo.
- Diagnóstico alterado.
- Diagnóstico indeterminado.

Uma redução no total não autoriza a introdução de novos erros.

### Proibições

Não reduza artificialmente o escopo.

Não suprima regras legítimas.

Não adicione exclusões destinadas a esconder problemas.

Não altere tipagens apenas para silenciar ferramentas.

Não inicie a correção generalizada dos diagnósticos existentes.

### Critérios

A Fase 1.1 deverá introduzir zero novos diagnósticos legítimos.

A política definitiva permanece zero erros legítimos antes de release.

Caso as ferramentas ou dependências necessárias não estejam disponíveis localmente, registre o bloqueio e solicite autorização específica.

Não instale dependências pela rede.

---

## 14. Governança e resolução dos conflitos do AGENTS.md

Autorizo a resolução dos conflitos identificados na Fase 1 conforme as decisões abaixo.

### 14.1. Política temporária de commits de recuperação

Durante o plano de recuperação, commits locais poderão ser realizados mesmo quando existirem diagnósticos ou falhas preexistentes, desde que:

- Não introduzam novos erros legítimos.
- Não introduzam novas falhas funcionais conhecidas.
- Não reduzam a eficácia dos testes.
- Não comprometam o isolamento.
- Não ocultem problemas existentes.
- Possuam escopo delimitado.
- Possuam evidências.
- Sejam identificados como trabalho de recuperação não publicado.

Essa exceção é temporária.

Não constitui aprovação dos erros existentes.

### 14.2. Política definitiva de release

Permanece obrigatório:

- Zero erros legítimos de análise estática.
- Zero erros de compilação.
- Suítes obrigatórias aprovadas.
- Testes ignorados devidamente justificados.
- Manifesto válido.
- Continuidade Git comprovada.
- Changelog consistente.
- Evidências vinculadas ao código avaliado.
- Revisão independente.
- Autorização expressa do operador.

Não flexibilize os gates de release para acomodar o estado atual do projeto.

### 14.3. Cobertura de testes

Mantenha a meta mínima de 80%.

Investigue e implemente mecanismos de medição reproduzível, quando tecnicamente possível com os recursos locais disponíveis.

Não invente percentuais.

Não exclua componentes artificialmente para aumentar a cobertura.

Documente o escopo e as limitações da medição.

Não transforme a ausência de uma medição confiável em aprovação automática.

### 14.4. Execução de testes

Toda execução oficial deverá utilizar o executor isolado.

Atualize instruções relacionadas a `Run All Tests` e comandos equivalentes.

### 14.5. Coordenação de agentes

Mantenha:

- Limite de três subagentes simultâneos.
- Escopos disjuntos.
- Registro de atividades.
- Preservação de trabalhos interrompidos.
- Proibição de descarte de alterações de terceiros.
- Revisão independente.
- Responsabilidade final do agente principal.

### 14.6. Organização documental

Corrija a numeração duplicada do `AGENTS.md`.

Preserve as regras anteriores compatíveis.

Não substitua indiscriminadamente o documento.

Caso existam outros conflitos não abrangidos pelas decisões acima, apresente-os ao operador.

### 14.7. Aplicação efetiva

Toda regra tecnicamente automatizável deverá possuir mecanismo correspondente de aplicação ou bloqueio.

Diferencie regras:

- Documentadas.
- Implementadas.
- Testadas.
- Efetivamente ativas.
- Dependentes de autorização.
- Dependentes de revisão humana.

A documentação isoladamente não será considerada comprovação de proteção.

---

## 15. Inventário e classificação das worktrees

A Fase 1 identificou 38 worktrees, das quais 27 possuíam alterações pendentes.

Realize novo inventário completo.

Não presuma que a quantidade atual permaneça igual.

### Informações obrigatórias

Para cada worktree, registre:

- Identificador.
- Caminho.
- Branch.
- HEAD.
- Data ou período de atividade identificável.
- Estado Git.
- Quantidade de arquivos alterados.
- Quantidade de arquivos não rastreados.
- Commits exclusivos.
- Existência de stash relacionado.
- Referência de preservação.
- Backup correspondente.
- Situação da recuperação.
- Possível finalidade.
- Componentes envolvidos.
- Dependência de outras branches.
- Existência de sessão ativa.
- Risco de perda.
- Recomendação futura.

### Classificações sugeridas

- Desenvolvimento ativo.
- Recuperação.
- Release histórico.
- Homologação.
- Testes.
- Build.
- Sandbox temporário.
- Trabalho funcional pendente.
- Trabalho interrompido.
- Possível duplicação.
- Possível abandono.
- Finalidade indeterminada.

A classificação como duplicada, abandonada ou temporária não autoriza exclusão.

### Trabalhos exclusivos

Identifique alterações que aparentemente não estejam presentes na linha reconciliada ou na recuperação.

Não realize merge, cherry-pick, rebase ou integração funcional nesta etapa.

A existência de arquivos com nomes semelhantes não comprova equivalência de conteúdo ou comportamento.

Preserve especialmente o trabalho do ItemManager de 21/12.

Não implemente nesta fase:

- Portabilidade do ItemManager para outra branch.
- Alteração de `moderation.js`.
- Correções de cooldown.
- Remoção de regras funcionais.
- Investigação operacional do Ancient Essence.

Esses trabalhos permanecem reservados para autorização posterior.

### Resultado esperado

Produza um mapa de trabalhos existentes, permitindo que futuras etapas decidam conscientemente o que integrar, revisar, preservar ou eventualmente descartar.

Nenhuma worktree deverá ser removida.

---

## 16. Proteções locais e remotas

A Fase 1 implementou hooks locais, mas não os instalou nos ambientes reais.

Nesta etapa:

- Homologue os hooks em repositórios descartáveis.
- Verifique sua integração com os validadores.
- Teste mecanismos de detecção de ausência ou desativação.
- Documente o procedimento de instalação.
- Documente o procedimento de rollback.
- Identifique os efeitos sobre worktrees compartilhadas.
- Investigue possíveis impactos de `core.hooksPath`.

Não altere a configuração compartilhada dos repositórios reais sem autorização específica.

Não execute `gh`.

Não configure rulesets ou branch protection no GitHub.

Revise localmente a proposta existente de proteção remota e complemente-a quando necessário.

A proposta deverá contemplar:

- Bloqueio de force-push.
- Bloqueio de exclusão da `main`.
- Revisões obrigatórias.
- Status checks obrigatórios.
- Proteção de tags.
- Controle de bypass.
- Proteção de arquivos críticos.
- Revisão independente dos validadores.
- Controle de alterações nos workflows.
- Rastreabilidade das publicações.

Identifique expressamente o que permanece pendente de aplicação remota.

Não declare o processo de desenvolvimento integralmente protegido enquanto essas dependências permanecerem abertas.

---

## 17. Utilização de subagentes

Autorizo até três subagentes simultâneos.

### Subagente 1 — Preservação e segurança

Responsável por:

- Worktree 02.
- Preservação complementar.
- Segurança do backup B5.
- Auditoria dos segredos.
- Inventário das worktrees.

### Subagente 2 — Isolamento e integridade

Responsável por:

- Executor oficial de testes.
- Fortalecimento do isolamento.
- Proteção contra manipulação de testes.
- Testes adversariais dos mecanismos de proteção.

### Subagente 3 — Continuidade, gates e governança

Responsável por:

- Integridade dos validadores.
- Continuidade Git.
- Homologação dos gates.
- Padronização da baseline.
- Governança e documentação.

### Responsabilidade do agente principal

O agente principal deverá:

- Definir escopos disjuntos.
- Evitar alterações concorrentes nos mesmos arquivos.
- Coordenar dependências entre tarefas.
- Revisar todas as alterações.
- Reproduzir pessoalmente os 15 cenários obrigatórios.
- Reproduzir as validações críticas adicionais.
- Conferir as evidências.
- Realizar os commits locais.
- Consolidar o relatório.
- Assumir responsabilidade pela entrega final.

Os subagentes deverão receber explicitamente todas as restrições aplicáveis.

Nenhum subagente poderá ampliar a autorização concedida pelo operador.

Caso um subagente seja interrompido, preserve seu trabalho e registre o estado.

Não considere uma tarefa concluída apenas porque o subagente declarou sucesso.

---

## 18. Validação das alterações da Fase 1.1

Execute as validações estritamente necessárias para homologar os mecanismos autorizados.

Não execute suítes integrais sem isolamento comprovado.

Não corrija nesta fase as falhas funcionais preexistentes.

Caso uma suíte integral seja executada, diferencie:

- Falhas preexistentes comprovadas.
- Falhas relacionadas ao ambiente.
- Violações do isolamento.
- Falhas introduzidas pela Fase 1.1.
- Falhas de origem indeterminada.

Quando necessário, reproduza a falha na árvore de referência em ambiente igualmente isolado.

Não declare uma falha como preexistente apenas porque consta em relatório anterior.

### Critérios de qualidade

- Zero novos diagnósticos legítimos.
- Zero novas falhas conhecidas.
- Zero alterações funcionais não autorizadas.
- Zero modificações em produção.
- Zero acessos externos não autorizados.
- Zero perda de trabalhos identificada como consequência desta etapa.
- Todos os mecanismos novos devidamente testados.
- Evidências reproduzíveis.
- Limitações explicitamente registradas.

Não altere testes para forçar aprovação.

---

## 19. Registro de desvios e interrupções

Qualquer desvio deverá ser registrado imediatamente.

Inclua:

- Operação realizada.
- Horário.
- Responsável.
- Autorização aplicável.
- Motivo.
- Efeito observado.
- Risco.
- Medida de contenção.
- Evidência.
- Necessidade de autorização adicional.

Caso ocorra acesso externo não autorizado, alteração de dado real, exposição de credencial, operação destrutiva ou violação crítica:

1. Interrompa imediatamente a atividade afetada.
2. Preserve as evidências.
3. Não tente ocultar ou corrigir silenciosamente o incidente.
4. Informe o operador.
5. Aguarde orientação quando a continuidade puder ampliar o risco.

Não apresente afirmações incompatíveis com os registros de execução.

---

## 20. Versionamento e rastreabilidade

A versão oficial permanece `1.12.58`.

Não crie nova versão oficial.

Não crie release.

Não crie tags oficiais.

Registre esta etapa como:

`Fase 1.1 — Recuperação não publicada`

Utilize commits locais pequenos, temáticos e identificáveis.

Atualize o registro específico de recuperação:

`docs/RECOVERY_CHANGELOG.md`

Preserve o changelog oficial.

Cada alteração deverá possuir:

- Identificação.
- Problema tratado.
- Justificativa.
- Arquivos envolvidos.
- Evidência.
- Resultado.
- Limitações.
- Procedimento de rollback.

Registre também este prompt na documentação do projeto, preservando integralmente seu conteúdo.

---

## 21. Documentos obrigatórios de entrega

Gere, preferencialmente:

### Relatório principal

`docs/audits/ARKLAND_RECOVERY_PHASE_01_1.md`

### Inventário de worktrees

`docs/audits/ARKLAND_WORKTREE_INVENTORY.md`

### Auditoria de segredos sanitizada

`docs/audits/ARKLAND_SECRETS_AUDIT.md`

### Homologação dos mecanismos de proteção

`docs/audits/ARKLAND_PROTECTION_HOMOLOGATION.md`

### Evidências

`docs/audits/phase01_1_evidence/`

Caso existam documentos equivalentes, preserve-os e utilize uma organização compatível, sem sobrescrever evidências históricas.

Informações sensíveis, inventários contendo dados privados e backups operacionais deverão permanecer em local protegido, fora do versionamento quando necessário.

---

## 22. Estrutura obrigatória do relatório principal

O relatório deverá conter:

1. Novo status do caso e andamento geral.
2. Resumo executivo.
3. Estado inicial.
4. Escopo autorizado.
5. Branch e worktree utilizadas.
6. Trabalhos preexistentes identificados.
7. Preservação complementar da worktree 02.
8. Situação das permissões do backup B5.
9. Resultado da auditoria dos segredos.
10. Situação das credenciais.
11. Resultado dos 15 cenários obrigatórios.
12. Validações adversariais adicionais.
13. Integridade dos validadores.
14. Proteção contra manipulação de testes.
15. Executor oficial de testes.
16. Baseline de análise estática.
17. Comparação individual dos diagnósticos.
18. Alterações no `AGENTS.md`.
19. Resolução dos conflitos de governança.
20. Inventário das worktrees.
21. Trabalhos exclusivos identificados.
22. Coordenação dos subagentes.
23. Arquivos modificados.
24. Commits locais criados.
25. Resultados das validações.
26. Falhas encontradas.
27. Desvios de autorização.
28. Limitações técnicas.
29. Proteções efetivamente ativas.
30. Proteções ainda não ativadas.
31. Proteções dependentes de autorização remota.
32. Riscos remanescentes.
33. Plano de rollback.
34. Proposta atualizada para a Fase 2.
35. Autorizações adicionais necessárias.
36. Parecer técnico final.

### Classificação das evidências

Utilize obrigatoriamente:

- **COMPROVADO:** executado e observado pelo agente principal.
- **REPRODUZIDO:** resultado independente compatível com evidência anterior.
- **RELATADO:** informado por outro agente, sem reprodução independente.
- **NÃO VERIFICADO:** não executado ou sem evidência suficiente.
- **BLOQUEADO:** execução impedida por restrição técnica ou de autorização.
- **PENDENTE:** atividade ainda necessária.

Não apresente resultados relatados como comprovados.

Para cada mecanismo, informe:

- Qual problema resolve.
- Como funciona.
- Onde está implementado.
- Como foi testado.
- Qual evidência comprova seu funcionamento.
- Se está efetivamente ativo.
- Quais limitações permanecem.
- Como pode ser revertido.

---

## 23. Critérios de homologação da Fase 1.1

A fase somente poderá ser recomendada para aprovação quando:

1. Os arquivos não rastreados da worktree 02 tiverem sido recuperados ou sua indisponibilidade estiver comprovada e documentada.
2. As permissões do B5 estiverem corrigidas e verificadas, ou existir bloqueio explicitamente submetido ao operador.
3. Os 82 achados e 12 alertas históricos estiverem individualmente classificados, incluindo novos achados identificados.
4. Os 15 cenários obrigatórios tiverem sido reproduzidos independentemente.
5. Os validadores possuírem mecanismos adicionais de integridade.
6. As limitações da cadeia de confiança estiverem documentadas.
7. O executor oficial estiver implementado e testado.
8. Execuções oficiais sem isolamento forem recusadas.
9. A baseline estiver padronizada e reproduzível.
10. Não houver novos diagnósticos legítimos.
11. Os conflitos autorizados do `AGENTS.md` estiverem resolvidos.
12. Todas as worktrees existentes estiverem inventariadas e classificadas.
13. Nenhum trabalho tiver sido descartado.
14. A branch original da Fase 1 permanecer intacta.
15. A branch reconciliada permanecer intacta.
16. A `main` permanecer intacta.
17. A produção não tiver sido acessada ou modificada.
18. A versão oficial permanecer 1.12.58.
19. Os mecanismos de release continuarem operando em modo fail-closed.
20. Todas as evidências estiverem disponíveis.
21. Todos os desvios e limitações estiverem registrados.
22. O relatório completo estiver disponível.

Caso algum critério não possa ser comprovado, não declare homologação integral.

Classifique o resultado final como:

- Recomendado para aprovação.
- Recomendado para aprovação com ressalvas.
- Não recomendado para aprovação.
- Bloqueado por dependências ou autorizações.

A aprovação definitiva pertence exclusivamente ao operador.

---

## 24. Proposta atualizada para a Fase 2

Ao finalizar a Fase 1.1, apresente uma proposta atualizada para as próximas etapas.

Considere, sem executar:

### Fase 2A — Segurança e ambiente de testes

- Remediação autorizada dos achados de segurança.
- Separação entre configurações operacionais e templates.
- Correção dos testes que violam o isolamento.
- Regularização das dependências.
- Homologação das suítes.

### Fase 2B — Recuperação e integração funcional

- Avaliação dos trabalhos exclusivos das worktrees.
- Integração controlada do ItemManager.
- Correções funcionais do Lumo.
- Captura independente do chat.
- Correções do `lumo_gateway`.
- Bloqueio da recarga a quente insegura do CustomShop.
- Homologação da inicialização dos servidores.
- StructureLimits.
- ArkEventHunt.
- Demais achados da auditoria.

### Fase 2C — Qualidade estrutural

- Correção dos diagnósticos estáticos por componente.
- Compilação.
- Tipagem.
- Lint.
- Cobertura.
- Testes de regressão.

### Fase 3 — Homologação integral

- Validação da linha única de desenvolvimento.
- Builds reproduzíveis.
- Testes completos.
- Auditoria independente.
- Validação dos plugins.
- Proteções remotas autorizadas.

### Fase 4 — Release e deploy controlados

- Definição autorizada da próxima versão.
- Manifesto.
- Changelog.
- Publicação controlada.
- Deploy autorizado.
- Monitoramento.
- Rollback.

Apresente dependências, riscos, ordem recomendada e autorizações necessárias.

Não execute nenhuma dessas fases automaticamente.

---

## 25. Parada obrigatória

Ao concluir a Fase 1.1:

1. Entregue o relatório completo.
2. Apresente os resultados das validações.
3. Informe quais proteções estão efetivamente ativas.
4. Informe quais proteções ainda dependem de autorização.
5. Apresente os riscos remanescentes.
6. Apresente os critérios não atendidos.
7. Apresente a proposta atualizada da Fase 2.
8. Informe as autorizações adicionais necessárias.
9. Interrompa a execução.

Não inicie correções funcionais.

Não realize merge na `main`.

Não realize push.

Não realize release.

Não realize deploy.

Não altere a infraestrutura.

Não prossiga automaticamente para outra fase.

Aguarde minha autorização expressa.

---

## 26. Instrução final

O objetivo desta etapa não é simplesmente produzir mais mecanismos de proteção, mais testes ou mais documentação.

O objetivo é comprovar que os mecanismos existentes funcionam, que suas evidências são confiáveis, que suas limitações são conhecidas e que alterações futuras não poderão ser aprovadas silenciosamente mediante manipulação dos próprios processos de validação.

Não confunda implementação com homologação.

Não confunda documentação com proteção ativa.

Não confunda quantidade de testes com qualidade das evidências.

Não confunda ausência de evidência de falha com comprovação de segurança.

Não descarte trabalhos anteriores para simplificar a recuperação.

Não flexibilize critérios de qualidade para acelerar uma entrega.

Preserve primeiro.

Proteja os mecanismos de proteção.

Reproduza as evidências.

Documente as limitações.

Somente depois solicite autorização para avançar.

**AUTORIZO EXCLUSIVAMENTE A EXECUÇÃO DA FASE 1.1 — CONSOLIDAÇÃO, HOMOLOGAÇÃO E FORTALECIMENTO DAS PROTEÇÕES, NOS LIMITES ESTABELECIDOS NESTE DOCUMENTO.**
