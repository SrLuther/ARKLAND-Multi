# Prompt do operador — Fase 1 do Plano de Recuperação e Integridade

> Registro do prompt original, sem edições de conteúdo, mantido como referência permanente da autorização e dos limites da Fase 1.
>
> - Origem: instrução do operador do ARKLAND (texto colado na sessão de trabalho).
> - Registrado em: 21/12/2026.
> - Estado: trabalho de recuperação **não publicado**. Este arquivo não altera a versão oficial 1.12.58.
> - Relatório de resultado: `docs/audits/ARKLAND_RECOVERY_PHASE_01.md`.

---

ARKLAND — PLANO DE RECUPERAÇÃO E INTEGRIDADE
FASE 1 — PRESERVAÇÃO, ISOLAMENTO E PROTEÇÃO DO DESENVOLVIMENTO
1. Contextualização
A auditoria independente identificou falhas graves no processo de desenvolvimento do Arkland, incluindo:
- Sobrescrita não fast-forward da origin/main.
- Retirada de 60 commits da linha principal de desenvolvimento.
- Releases sem correspondência integral com o código-fonte.
- Divergência entre versões, changelogs, commits e binários.
- Reconciliação com riscos de regressões.
- Testes automatizados capazes de modificar dados reais.
- Possível sobrescrita das credenciais NVIDIA e OpenAI.
- Ausência de mecanismos eficazes de bloqueio de operações indevidas.
- Milhares de diagnósticos de análise estática pendentes.
- Riscos operacionais em plugins e mecanismos de inicialização dos servidores.
O relatório de auditoria deverá ser utilizado como referência para esta etapa:

docs/audits/ARKLAND_AUDITORIA_INTEGRIDADE_E_REGRESSOES.md

A reconciliação existente NÃO está aprovada para merge, release ou publicação.

A prioridade absoluta é recuperar a confiabilidade do processo de desenvolvimento antes de realizar novas correções funcionais.
2. Autorização concedida
Autorizo exclusivamente:
- Preservação do histórico e dos trabalhos existentes.
- Criação de referências locais de segurança.
- Criação e validação de backups.
- Criação de ambientes isolados.
- Implementação de mecanismos de isolamento dos testes.
- Implementação de mecanismos locais de proteção do desenvolvimento.
- Implementação de validações preventivas de releases.
- Documentação das políticas permanentes.
- Testes dos mecanismos de proteção implementados.
- Commits locais em branch exclusiva desta etapa.
Esta autorização NÃO se estende às correções funcionais identificadas na auditoria.
3. Proibições absolutas
Não está autorizado:
- Merge na main.
- Push para qualquer branch remota.
- Force-push.
- Geração de releases oficiais.
- Alteração da versão oficial do projeto.
- Publicação de instaladores.
- Deploy.
- Atualização de plugins em produção.
- Reinicialização de servidores ou serviços.
- Alterações em bancos de dados reais.
- Alterações em configurações de produção.
- Acesso SSH aos servidores.
- Exclusão de branches, stashes ou worktrees existentes.
- Exclusão de arquivos históricos.
- Reescrita destrutiva do histórico Git.
- Execução de git clean, git reset --hard, git gc, git prune ou operações equivalentes sobre os ambientes existentes.
- Correções generalizadas de lint, tipagem ou funcionalidades.
- Alteração silenciosa de contratos funcionais.
- Descarte de trabalhos realizados por outras sessões.
Caso alguma operação necessária ultrapasse os limites desta autorização, interrompa aquela operação e solicite minha aprovação.
4. Prioridade emergencial — credenciais de IA
A auditoria identificou que a execução dos testes pode ter sobrescrito as credenciais reais da NVIDIA e da OpenAI.

Antes de executar qualquer nova suíte de testes:
1. Identifique a localização efetiva do arquivo cloud_credentials.json.
2. Verifique exclusivamente sua integridade estrutural.
3. Verifique se os campos de credenciais esperados estão preenchidos ou vazios.
4. Identifique backups disponíveis.
5. Compare datas de modificação e metadados relevantes.
6. Informe se existem indícios de sobrescrita.
7. Preserve os arquivos existentes sem modificá-los.
É expressamente proibido:
- Exibir valores de chaves de API.
- Registrar credenciais em logs.
- Copiar credenciais para relatórios.
- Inserir credenciais em commits.
- Enviar credenciais para serviços externos.
- Restaurar ou substituir credenciais sem autorização específica.
O relatório deverá informar apenas o estado das credenciais: presentes, ausentes, vazias, inválidas estruturalmente ou não verificáveis.

Caso exista suspeita de exposição, informe a necessidade de rotação das chaves, sem executá-la.
5. Preservação integral do projeto
Antes de modificar qualquer código, produza um inventário completo do estado atual.

Preserve, no mínimo:
- main local.
- Referência local de origin/main.
- release/v1.12.52-urgent.
- reconcile/v1.12.52-into-main.
- wip/2026-12-17.
- Commit c4c720ad.
- Commit 7f2ab271.
- Commit c00e1092.
- Commit 28c0db95.
- Commit 06110082.
- Commit 131f1018.
- Commit c084be42.
- Todos os stashes existentes.
- Todas as tags existentes.
- Reflogs relevantes.
- Todas as worktrees existentes.
- Alterações rastreadas não commitadas.
- Arquivos não rastreados relevantes.
- Documentações e relatórios.
- Logs de compilação.
- Artefatos e binários relevantes.
- Configurações locais necessárias à recuperação.
Não presuma que uma referência existente constitui um backup suficiente.

Crie referências permanentes locais para commits órfãos e trabalhos que dependam exclusivamente de reflogs ou stashes.

Crie backups independentes do repositório, incluindo um Git bundle quando aplicável, e mecanismos complementares para preservar conteúdos que não estejam contemplados pelo bundle.

Credenciais e configurações sensíveis deverão permanecer separadas dos backups destinados ao versionamento.

Para cada backup, registre:
- Identificador.
- Origem.
- Data e horário.
- Conteúdo abrangido.
- Localização.
- Tamanho.
- Hash SHA-256, quando aplicável.
- Método de recuperação.
- Resultado da verificação de integridade.
Valide a recuperação em ambiente temporário isolado.

Um backup não deverá ser considerado confiável apenas porque foi criado. Sua capacidade de recuperação deverá ser comprovada.

Não exclua nem reorganize destrutivamente as aproximadamente 35 worktrees identificadas pela auditoria.
6. Ambiente exclusivo de recuperação
Crie uma nova branch local, preferencialmente:

recovery/phase-01-development-integrity

Utilize como base a branch reconciliada, preservando seu HEAD original.

Crie uma worktree exclusiva para esta etapa.

Não trabalhe diretamente:
- Na pasta principal.
- Na main.
- Na worktree original da reconciliação.
- Nas worktrees de outras sessões.
- Nos diretórios utilizados pela infraestrutura real.
Registre:
- Branch de origem.
- Commit de origem.
- Nova branch.
- Localização da worktree.
- Estado inicial.
- Escopo autorizado.
- Identificação da sessão responsável.
A branch reconciliada original deverá permanecer intacta.
7. Isolamento obrigatório dos testes
Este é um requisito crítico e deverá ser implementado antes de executar novamente qualquer suíte integral.

Investigue todos os mecanismos pelos quais os testes podem acessar:
- APPDATA.
- LOCALAPPDATA.
- USERPROFILE.
- HOME.
- TEMP.
- TMP.
- Diretórios reais da WebStore.
- Configurações reais do ServerManager.
- Arquivos de credenciais.
- Bancos de dados.
- Diretórios dos servidores.
- Chaves SSH.
- Configurações de plugins.
- APIs externas.
- Discord.
- Serviços locais ou remotos.
Implemente um mecanismo centralizado de isolamento que utilize diretórios temporários exclusivos.

Quando aplicável, utilize fixtures automáticas, variáveis de ambiente, mocks, injeção de dependências e mecanismos adicionais de proteção.

O isolamento deverá ser estabelecido antes da importação de módulos que possam resolver caminhos reais ou executar operações durante sua inicialização.

Não dependa exclusivamente de fixtures que sejam executadas depois da importação dos módulos.

Implemente proteção contra:
- Escrita em diretórios reais.
- Acesso acidental a credenciais.
- Conexões indevidas a bancos de dados.
- Requisições externas não autorizadas.
- Execução de comandos operacionais.
- Inicialização ou encerramento de servidores.
- Alterações em arquivos fora do ambiente de testes.
Sempre que possível, utilize restrições reais de acesso do sistema operacional ou sandbox, complementando os mocks.

Caso o isolamento não possa ser garantido, bloqueie a execução da suíte correspondente.
Testes obrigatórios do isolamento
Crie testes que comprovem que:
1. Uma tentativa de gravação fora do ambiente autorizado é bloqueada.
2. Credenciais fictícias são utilizadas durante os testes.
3. Nenhuma configuração real é modificada.
4. Nenhum banco de dados real é acessado.
5. Nenhuma conexão externa não autorizada é realizada.
6. Os testes continuam detectando falhas funcionais legítimas.
7. O isolamento também funciona em subprocessos.
8. O isolamento é estabelecido antes das importações críticas.
9. O encerramento dos testes não deixa processos indevidos em execução.
10. Uma falha no isolamento impede a continuidade da execução.
Não utilize os dados reais do operador como mecanismo experimental de validação.

Utilize arquivos sentinela e ambientes simulados.
8. Proteção permanente da continuidade Git
Implemente mecanismos preventivos contra a repetição do incidente ocorrido em 10/12/2026.

Investigue e proteja:
- Ancestralidade entre branches.
- Divergências entre a branch local e a remota.
- Commits exclusivos não integrados.
- Releases originados de branches desatualizadas.
- Tags duplicadas ou inconsistentes.
- Versões reutilizadas.
- Alterações não commitadas.
- Arquivos não rastreados relevantes.
- Trabalhos simultâneos de múltiplos agentes.
Implemente um verificador centralizado, preferencialmente:

scripts/check_release_continuity.py

O verificador deverá ser integrado aos mecanismos de release e CI, sem executar publicação real nesta etapa.

Deverá bloquear operações quando:
- A referência remota necessária estiver indisponível ou desatualizada.
- A ancestralidade exigida não estiver comprovada.
- Existirem divergências não reconciliadas.
- Existirem commits relevantes não integrados.
- A versão pretendida já tiver sido utilizada.
- A tag correspondente estiver inconsistente.
- O estado do código não corresponder ao manifesto esperado.
- A árvore de trabalho apresentar alterações incompatíveis com uma publicação reproduzível.
- As validações obrigatórias não tiverem sido executadas.
- Existirem falhas críticas não resolvidas.
O mecanismo deverá operar em modo fail-closed: na ausência de evidência suficiente, a publicação deverá ser bloqueada.

Não implemente mecanismos automáticos de merge, rebase ou descarte de alterações para contornar bloqueios.
Proteção da main remota
Prepare a configuração recomendada para proteção da branch main no GitHub, contemplando:
- Proibição de force-push.
- Proibição de exclusão da branch.
- Verificações obrigatórias.
- Revisão antes de integração.
- Controle de permissões.
- Bloqueio de publicação quando os gates falharem.
Não altere as configurações remotas nesta etapa.

Entregue a proposta para autorização posterior e indique quais proteções dependem efetivamente do GitHub.

Hooks locais e scripts não deverão ser apresentados como proteção suficiente contra sobrescrita remota.
9. Integridade de versões, changelogs e binários
Implemente mecanismos que garantam rastreabilidade entre:
- Versão.
- Commit.
- Tag.
- Changelog.
- Código-fonte.
- Configuração de compilação.
- Dependências.
- Binários.
- Instaladores.
- Relatórios de validação.
Prepare um manifesto de release que contemple, quando aplicável:
- Versão do projeto.
- Versão de cada plugin.
- Commit de origem.
- Identificação da árvore Git.
- Data de compilação.
- Ferramentas utilizadas.
- Versões das dependências.
- Hash SHA-256 dos artefatos.
- Resultados dos testes.
- Identificação dos relatórios de auditoria.
- Estado das validações obrigatórias.
Não reutilize versões anteriormente publicadas.

Não recrie tags históricas apontando para commits presumidos.

Não modifique o histórico para simular que releases anteriores eram consistentes.

As inconsistências históricas deverão ser documentadas de forma transparente.

Implemente mecanismos de verificação entre changelog e alterações efetivamente presentes no código.

Reconheça que a simples existência de arquivos ou símbolos não comprova equivalência funcional. Utilize referências a commits, requisitos, testes e evidências comportamentais.
10. Proteção contra exposição de credenciais
Investigue os mecanismos de versionamento e publicação que possam incluir arquivos sensíveis.

Considere especialmente:
- cloud_credentials.json.
- plugin/CustomShop/bin/config.json.
- plugin/Moderation/bin/config.json.
- Arquivos .env.
- Chaves SSH.
- Tokens Discord.
- Chaves NVIDIA.
- Chaves OpenAI.
- Credenciais MySQL.
- WebApiKeys.
- Backups de configurações.
- Logs contendo informações sensíveis.
Implemente:
- Regras adequadas de exclusão.
- Verificação de segredos antes de commits e releases.
- Bloqueio de inclusão indevida de configurações reais.
- Separação entre templates e configurações operacionais.
- Sanitização de logs e relatórios.
Atenção: adicionar um arquivo ao .gitignore não impede que arquivos anteriormente rastreados continuem sendo versionados.

Investigue essa condição e implemente proteção efetiva contra inclusão indevida, sem remover configurações reais ou reescrever o histórico.

Não execute rotação de credenciais nem limpeza destrutiva do histórico nesta etapa.
11. Proteção contra manipulação de testes
Implemente mecanismos que identifiquem alterações potencialmente perigosas nos testes.

Inclua detecção de:
- Exclusão de testes.
- Redução de asserções.
- Inclusão de skip.
- Inclusão de xfail.
- Aumento injustificado de tolerâncias.
- Supressão de erros.
- Alterações de comportamento esperado.
- Remoção de verificações de segurança.
- Exclusão de suítes do pipeline.
- Alterações que reduzam a capacidade de detectar regressões.
Esses mecanismos deverão exigir justificativa técnica e evidência de revisão.

Não bloqueie indiscriminadamente alterações legítimas em testes, mas impeça que mudanças relevantes sejam aceitas silenciosamente.

Não altere testes funcionais existentes nesta etapa, exceto quando estritamente necessário para implementar e comprovar o isolamento autorizado.
12. Política de análise estática
A política final do Arkland será de zero erros legítimos de análise estática, compilação e validação.

Entretanto, os diagnósticos existentes deverão ser tratados em etapa posterior.

Nesta fase:
- Registre a quantidade atual de diagnósticos.
- Identifique as ferramentas e configurações utilizadas.
- Estabeleça uma baseline exclusivamente para acompanhamento.
- Implemente mecanismos que impeçam o aumento injustificado de diagnósticos.
- Impeça a introdução de novos erros pelas alterações desta fase.
- Prepare o bloqueio definitivo de releases enquanto os critérios finais não forem atendidos.
A baseline NÃO representa aprovação dos erros existentes.

Não utilize:
- Supressões generalizadas.
- Exclusões artificiais de arquivos.
- Desativação de regras legítimas.
- Alterações de tipagem destinadas apenas a esconder diagnósticos.
- Redução artificial do escopo das ferramentas.
A correção dos 2.007 diagnósticos do Pyright, 373 do Mypy e 113 do Ruff deverá ocorrer posteriormente, de maneira organizada e validada por componente.
13. Política de trabalho simultâneo entre agentes
Implemente e documente uma política de coordenação para evitar que múltiplas sessões comprometam a continuidade do projeto.

Requisitos:
- Uma sessão responsável por cada área de alteração.
- Escopos de trabalho explicitamente definidos.
- Worktrees independentes.
- Branches identificáveis.
- Commits pequenos e temáticos.
- Registro de início e encerramento de tarefas.
- Identificação dos arquivos em alteração.
- Verificação de conflitos antes da integração.
- Preservação de trabalhos interrompidos.
- Proibição de descarte de alterações de terceiros.
- Revisão independente antes da aprovação.
- Registro de limitações e interrupções dos agentes.
O agente principal deverá coordenar e validar as atividades.

Nenhum agente poderá presumir que arquivos modificados por outra sessão são descartáveis.
14. Utilização de subagentes
Autorizo até três subagentes simultâneos.

Distribuição sugerida:
Subagente 1 — Preservação e continuidade Git
Responsável por inventário, backups, referências permanentes, recuperação e mecanismos de proteção de ancestralidade.
Subagente 2 — Isolamento e segurança
Responsável pelo isolamento dos testes, proteção de credenciais, prevenção de acesso a dados reais e validação das barreiras de segurança.
Subagente 3 — Gates, versionamento e governança
Responsável pelos mecanismos de release, manifestos, changelogs, análise estática, proteção dos testes e políticas de trabalho simultâneo.

O agente principal deverá:
- Definir os limites de atuação.
- Evitar sobreposição de arquivos.
- Revisar todas as alterações.
- Reproduzir as validações críticas.
- Consolidar os resultados.
- Assumir responsabilidade pela entrega final.
Nenhuma área poderá ser considerada concluída caso o subagente responsável tenha sido interrompido antes da entrega das evidências necessárias.
15. Decisões funcionais já estabelecidas para etapas futuras
Registre as seguintes decisões, sem implementá-las nesta fase:
Lumo
- A captura do chat do jogo deverá permanecer independente da participação do Lumo.
- A regra de anúncios automáticos deverá respeitar o intervalo mínimo de seis horas e a atividade humana.
- A regra deverá ser aplicada também quando os canais forem compartilhados.
Moderation
- O comportamento atual do comando /item deverá ser preservado.
- Eventuais mecanismos de proteção contra abuso deverão ser discutidos separadamente.
- Não reintroduza cooldown sem autorização.
CustomShop
- A recarga a quente deverá ser considerada insegura até comprovação técnica em ambiente de homologação.
- O bloqueio funcional será implementado na etapa de correções.
Inicialização dos servidores
- As alterações relacionadas ao formato de save, detecção de mundo carregado e monitoramento deverão ser preservadas.
- Sua homologação ocorrerá separadamente.
- Nenhuma implementação deverá ser descartada.
Análise estática
- A meta final permanece zero erros legítimos.
- A baseline temporária será utilizada apenas para acompanhamento da recuperação.
16. Atualização obrigatória do AGENTS.md
Documente as políticas aprovadas nesta fase no AGENTS.md, preservando todas as regras anteriores que não sejam incompatíveis.

Inclua obrigatoriamente:
- Continuidade Git.
- Preservação de trabalhos.
- Isolamento de testes.
- Segurança de credenciais.
- Controle de branches.
- Coordenação entre agentes.
- Limite de três subagentes.
- Versionamento.
- Changelog.
- Auditoria.
- Rastreabilidade.
- Proteção contra regressões.
- Gates de release.
- Autorização de operações críticas.
- Proibição de alterações destrutivas.
- Obrigatoriedade de evidências de validação.
Não substitua indiscriminadamente o documento existente.

Resolva conflitos entre regras mediante análise explícita e registre qualquer incompatibilidade que exija decisão do operador.

Toda regra tecnicamente automatizável deverá possuir mecanismo correspondente de aplicação ou bloqueio.

A documentação isoladamente não será considerada suficiente.
17. Validação dos mecanismos implementados
Execute testes controlados em ambientes descartáveis para comprovar o funcionamento das proteções.

Simule, no mínimo:
1. Branch local desatualizada.
2. Histórico divergente.
3. Tentativa de publicação com versão duplicada.
4. Tag inconsistente.
5. Changelog sem evidência correspondente.
6. Binário incompatível com o manifesto.
7. Árvore de trabalho inadequada para publicação.
8. Teste tentando escrever em diretório real.
9. Tentativa de inclusão de credencial fictícia em commit.
10. Teste desabilitado sem justificativa.
11. Introdução de novo erro de análise estática.
12. Falha de validação antes de um release.
13. Interrupção de uma sessão com alterações pendentes.
14. Tentativa de recuperação de backup.
15. Indisponibilidade de informações necessárias à aprovação.
Utilize repositórios locais descartáveis e credenciais fictícias para essas simulações.

Não realize pushes reais, releases oficiais ou alterações na infraestrutura.

Para cada cenário, apresente:
- Condição simulada.
- Resultado esperado.
- Resultado obtido.
- Evidência.
- Situação final.
18. Versionamento e registro desta etapa
Não altere a versão oficial 1.12.58.

Registre esta etapa como trabalho de recuperação ainda não publicado.

Utilize commits locais temáticos e identificáveis.

Mantenha um registro de alterações específico da recuperação, destinado à futura integração autorizada ao changelog oficial.

Não apresente esta fase como uma nova versão publicada.
19. Relatório obrigatório
Gere o relatório:

docs/audits/ARKLAND_RECOVERY_PHASE_01.md

O relatório deverá conter:
1. Resumo executivo.
2. Estado inicial do projeto.
3. Situação das credenciais, sem exposição de valores.
4. Inventário de branches, tags, stashes e worktrees.
5. Backups realizados.
6. Evidências de recuperação dos backups.
7. Referências históricas preservadas.
8. Ambiente isolado criado.
9. Mecanismos de isolamento implementados.
10. Mecanismos de proteção Git.
11. Gates de release implementados.
12. Proteções de credenciais.
13. Proteções contra manipulação de testes.
14. Baseline de análise estática.
15. Política de coordenação entre agentes.
16. Alterações realizadas no AGENTS.md.
17. Arquivos modificados.
18. Commits locais criados.
19. Resultados das validações.
20. Falhas encontradas durante esta etapa.
21. Limitações técnicas.
22. Proteções que dependem de autorização remota.
23. Riscos ainda existentes.
24. Plano de rollback.
25. Proposta para a Fase 2.
26. Parecer técnico final.
Para cada mecanismo implementado, informe:
- Qual problema resolve.
- Como funciona.
- Onde está implementado.
- Como foi testado.
- Qual evidência comprova sua eficácia.
- Quais limitações permanecem.
- Como pode ser revertido.
Não apresente resultados presumidos como resultados comprovados.
20. Critérios de conclusão
Esta fase somente poderá ser considerada concluída quando:
- O histórico estiver preservado.
- Os trabalhos existentes estiverem protegidos.
- Os backups tiverem recuperação comprovada.
- A situação das credenciais estiver investigada.
- Os testes estiverem isolados ou bloqueados quando o isolamento não puder ser garantido.
- As proteções locais contra divergências estiverem implementadas e testadas.
- Os gates preventivos estiverem funcionando.
- As políticas permanentes estiverem documentadas.
- Nenhuma nova regressão conhecida tiver sido introduzida.
- Nenhum novo erro legítimo tiver sido introduzido pelas alterações desta fase.
- Todas as limitações estiverem documentadas.
- A branch reconciliada original permanecer intacta.
- A main permanecer intacta.
- A produção permanecer intacta.
- O relatório completo estiver disponível.
Proteções que dependam de configuração remota deverão permanecer identificadas como pendentes, não como concluídas.
21. Parada obrigatória
Ao concluir esta etapa:
1. Entregue o relatório completo.
2. Apresente os resultados das validações.
3. Informe os riscos ainda existentes.
4. Apresente a proposta detalhada para a Fase 2.
5. Informe quais autorizações adicionais serão necessárias.
6. Interrompa a execução.
Não inicie correções funcionais.

Não prossiga automaticamente para a próxima fase.

Não realize merge, push, release ou deploy.

Aguarde minha autorização expressa.
22. Instrução final
O Arkland não precisa apenas de um código funcional. Precisa de um processo de desenvolvimento confiável, verificável, rastreável e resistente a erros humanos e de agentes de inteligência artificial.

Nenhuma pressa operacional justifica a perda de funcionalidades, a sobrescrita de históricos, a exposição de credenciais ou a publicação de versões inconsistentes.

Preserve primeiro. Proteja depois. Valide cada proteção.

Somente após a comprovação dessas garantias será autorizada a correção dos problemas funcionais.

AUTORIZO EXCLUSIVAMENTE A EXECUÇÃO DA FASE 1, NOS LIMITES ESTABELECIDOS NESTE DOCUMENTO.

---

## Instruções complementares do operador (mesma sessão, 21/12/2026)

- Ao concluir tudo o que foi pedido, gerar o relatório com o **novo status do caso** e o andamento de tudo.
- Meta declarada: tornar o código **o mais próximo possível do estável novamente**.
- Registrar este prompt em `docs/PROMPTS/`.
