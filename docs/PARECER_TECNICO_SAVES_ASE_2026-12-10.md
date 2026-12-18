# Parecer tecnico: saves ASE e indisponibilidade dos servidores ARKLAND

Data da verificacao: 10/12/2026 (America/Sao_Paulo). Este parecer separa o que foi observado do que ainda precisa ser provado. Nenhum wipe, restauracao ou conversao de save foi executado.

## Conclusao operacional

Os mundos dos servidores 2, 3 e 4 ainda existem, e copias de resgate foram verificadas por SHA-256. Os tres mundos ativos usam cabecalho de versao 11; o servidor 5, que responde a consulta A2S, usa versao 8 e `-oldsaveformat`. Alterar apenas a flag de inicializacao nao converte a estrutura de um mundo v11 em v8. Nao foi identificada ou validada uma conversao v11 para v8 que preserve estruturas, criaturas, personagens, tribos e inventarios. Portanto, nao ha base tecnica para afirmar que o proximo save desses mundos pode ser gravado em v8 sem risco de perda ou corrupcao.

O servidor 5 nao deve entrar em eventual wipe dos servidores afetados. Para 2, 3 e 4, um wipe e uma opcao operacional se a prioridade for voltar ao formato antigo rapidamente, mas deve ser decidido somente apos guardar os backups fora do diretorio ativo. As copias permitem uma futura tentativa de recuperacao, mesmo que um mundo novo seja iniciado.

## Evidencias por servidor

- **Servidor 2, Ragnarok:** `E:\Mapas\02\ShooterGame\Saved\savegame\Ragnarok.ark`, v11. Arquivo original de 82.745.734 bytes, SHA-256 `C4247339C1D1EDB08EA29EE4FFD695AE3568B4E0A01F2C42340629B8F5833C45`. Backup de 134 arquivos de save, configuracoes e logs em `E:\ARKLAND-Rescue\server-02-20261210-2148`. Um teste com `-oldsaveformat` registrou `has successfully started!`, mas a consulta A2S e a autenticacao RCON nao responderam; o hash do mundo nao mudou nesse teste. Um teste separado com `-newsaveformat` tambem nao confirmou disponibilidade A2S. Durante esse segundo teste o mundo ativo foi regravado em v11, com 83.663.370 bytes e SHA-256 `F51F71F036C8705DD9AF2EBD5E2EA9F9EDB03835851534807C1A249454031B05`. Essa versao posterior tambem foi copiada para `post-modern-test` dentro do resgate. O arquivo original continua preservado; a validade da versao posterior para jogo nao foi confirmada.
- **Servidor 3, Alps:** `E:\Mapas\03\ShooterGame\Saved\savegame\Alps.ark`, v11, 86.072.869 bytes, SHA-256 `F87FBD2ABB0B4A3F06E6F6B4227207BE62808E15CD0EF0FB921B781CBDAE082A`. Backup de 84 arquivos de save, configuracoes e logs em `E:\ARKLAND-Rescue\server-03-20261210-2234`. O teste isolado com `-newsaveformat` nao respondeu a A2S (porta 27017) durante a observacao; o processo de teste foi encerrado. O hash do mundo ativo permaneceu identico ao backup.
- **Servidor 4, Valguero_P:** `E:\Mapas\04\ShooterGame\Saved\savegame\Valguero_P.ark`, v11, 130.636.595 bytes, SHA-256 `A40B61D8BFD222E9C5AB6C93523B18797993EB085D4132056713F9F3992FA7E7`. Backup de 69 arquivos de save, configuracoes e logs em `E:\ARKLAND-Rescue\server-04-20261210-2234`. Nao foi feito novo teste de inicializacao neste servidor nesta etapa.
- **Servidor 5, Crystal Isles:** processo observado com `-oldsaveformat`, mundo `CrystalIsles.ark` v8 e resposta A2S. E o exemplo funcional do formato antigo. A observacao nao equivale a um teste completo de integridade de todos os dados do mundo.
- **Servidor 1, Alps:** mundo v9 observado; sua indisponibilidade nao foi investigada suficientemente para atribuir causa.

Os logs antigos de 2, 3 e 4 contem mensagens de inicializacao com e sem a flag antiga. Essa mensagem, isolada, nao comprova que clientes conseguem entrar, que o mundo carregou integralmente ou que o save subsequente sera legivel. No servidor 2 houve `LoadWorld` fatal em um crashstack anterior. A falha pode envolver formato, dados do mundo, mods, recursos ou outra causa; a coincidencia de v11 nos tres servidores afetados ainda nao prova causalidade unica.

## Limite da solucao implementada no gerenciador local

O codigo local identifica as versoes 8, 9 e 11 no cabecalho e escolhe uma flag de leitura correspondente. Quando a preferencia administrativa difere do arquivo, registra que a migracao continua pendente. Essa rotina **nao converte o save** e nao faz o primeiro salvamento no formato escolhido pelo administrador. Nenhuma alteracao local foi implantada no executavel de producao. Portanto, a solicitacao original de iniciar um mundo v11 e passar a salva-lo em v8 ainda nao esta atendida.

O gerenciador local tambem passou a exigir marcador de inicializacao e resposta A2S antes de marcar o servidor como online. Isso corrige um falso positivo de estado, mas nao corrige a carga do mundo nem a incompatibilidade binaria.

## Pontos tecnicos para discutir com Lumo

1. Existe ferramenta ou procedimento **comprovado** para ASE 361.7 que leia um mundo v11 e exporte um mundo v8 completo, inclusive perfis (`.arkprofile`), tribos (`.arktribe`), estruturas, criaturas, inventarios e dados de mods? Solicitar demonstracao em copia isolada, com comparacao antes/depois e dois reinicios.
2. A versao 11 deste conjunto de saves requer mesmo `-newsaveformat` no binario instalado, ou o carregamento historico ocorria em modo padrao? Testar em ambiente isolado; logs anteriores sem flag nao resolvem essa duvida.
3. Por que 2, 3 e 4 nao respondem A2S depois da tentativa de partida? Investigar crashstack, consumo de memoria, dependencia de mods, estado do cluster e acesso a portas antes de atribuir todas as falhas ao formato.
4. Se nao houver conversor confiavel, definir janela de wipe apenas para os mundos afetados, verificar copia externa e restaurabilidade dos backups, iniciar os mundos novos em v8, testar login/save/reinicio e manter os saves v11 arquivados para eventual recuperacao futura.

**Nao alterar os primeiros bytes do `.ark` para simular v8.** O cabecalho e apenas um identificador; essa alteracao nao reestrutura o restante do arquivo.
