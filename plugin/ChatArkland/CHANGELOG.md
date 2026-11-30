# Changelog — Chat Arkland

## [0.1.4] — destaque das licenças no HUD — 29/11/2026

- A listagem de `/licencas` usa laranja (RGBA 1, 0.65, 0, 1) para destacar o texto sobre fundos claros. Preserva escala 0,65, duração de 15 segundos e critérios de validade das licenças. Demais notificações mantêm suas cores. DLL e testes do núcleo aprovados; aplicada por recarga somente do Chat Arkland em 04/05, preservando PIDs dos mapas. Contraste em jogo depende da conferência visual do administrador.
- Log de inicialização passa a usar a versão do cabeçalho, evitando texto antigo fixo após atualização.

## [0.1.3] — leitura de licenças no HUD — 29/11/2026

- Aumenta a escala da listagem de `/licencas` de 0,50 para 0,65 (30%), preservando os 15 segundos de exibição. Demais notificações mantêm suas escalas.
- Mudança de apresentação compilada; a implantação depende de uma recarga da DLL em janela com o servidor alvo vazio.

## 0.1.2 — nome do personagem e /licencas — 28/11/2026

- Remove o fallback para PlayerState.PlayerName (persona Steam) quando o pawn não está disponível. Prefere o nome persistente da configuração do personagem, depois o pawn e um cache vinculado ao PlayerDataID; não reutiliza o nome de outro personagem.
- `/licencas` exibe no HUD somente grupos ativos confirmados pelo Permissions. Grupos permanentes recebem “Permanente”; temporários mostram dias, horas e minutos calculados na consulta. Grupos vencidos ou ainda não iniciados são omitidos, duplicidades são consolidadas e ausência de sincronização é informada sem inventar permanência.
- O backend fornece a listagem verificada separadamente das licenças usadas pelas tags do chat. Nenhum cargo, direito ou data de vencimento é alterado.

## 0.1.1 — emojis básicos — 26/11/2026

- Corrige tags `<img src="Chat.Image" ...>` dos emojis nativos que apareciam como texto no global. O serviço central normaliza tags conhecidas, emoticons e Unicode e emite somente os oito assets confirmados no servidor: Smile, Sad, Laugh, Wink, Tongue, Evil, Blank e Eyes.
- Ícones são emitidos como runs próprios, fora dos spans de cor; markup, caminhos e atributos arbitrários continuam escapados. URLs e identificadores não são convertidos em emoticons.
- DLL normaliza antes do filtro e renderiza os mesmos ícones nas mensagens privadas e no fallback local. Os canais nativos de tribo/local/aliados preservam sua mensagem quando não houver censura; a ponte continua restrita ao global.
- As definições de emojis são compartilhadas pelo Python e pelo contrato C++ gerado. O build usa `--contract-only` e não reescreve migrações SQL durante a compilação.
- 91 testes Python aprovados, incluindo 15 casos novos dos emojis, e testes C++ do núcleo aprovados. Compilação confirma o código; apresentação visual no jogo ainda deve ser conferida depois da implantação.

## Serviço central 1.12.35 — 26/11/2026

- Captura imutável das mensagens novas de humanos e do Lumo no canal configurado, incluindo autoria estável e horário, com apresentação nos blocos do chat do jogo.
- Fila durável, envio idempotente ao jogo, anexos copiados antes da exclusão e originais removidos somente após confirmação da cópia completa. Resultados ambíguos preservam o original, sem repetição cega; falhas de exclusão repetem somente a exclusão.
- Diagnóstico de permissões e fila na administração; migração aditiva 004 em InnoDB/utf8mb4. Não reorganiza o histórico anterior. Mantém a DLL 0.1.0 e não exige reiniciar mapas.

## 0.1.0 — experimental — 26/11/2026

- Homologação ampliada aos mapas 01–04 por autorização do administrador, depois de confirmar que estavam parados e vazios. O administrador arquivou o KalsCrossChat; as pastas legadas estavam ausentes antes da instalação. DLL verificada por SHA-256, identidades por instância, revisão central distribuída e carga confirmada nos quatro processos. Servidor 05 ocupado preservado, sem reinstalação ou reinício; 06 desativado preservado. StructureLimits não foi instalado nos 01–04. Esta ampliação não declara concluídos os testes funcionais entre jogadores/mapas.

- DLL ASE x64 independente, callbacks públicos de chat/tick, worker de rede e observação segura com o chat legado presente.
- Hub central autenticado, configurações revisionadas, publicação concorrente protegida e restauração de revisão.
- ID público permanente por SteamID, chat global, mensagens privadas por destinatário com confirmação, /r, /online e /joinleave.
- Unicode, horários de Brasília em 24 horas, grupos administrativos, licenças aprovadas, cores RGBA e censura por asteriscos.
- Transporte no Gateway existente do Lumo, bloqueio de outros bots/webhooks, deduplicação e proteção contra ciclos.
- Administração web em português, bootstrap protegido, descoberta de tags pendentes e diagnóstico da sincronização.
- Migrações, build próprio, pacote com manifesto e procedimentos de instalação/reversão. Homologação dentro do jogo pendente.

## Diagnóstico em produção — 29/11/2026

- Serviço central havia retornado ao executável anterior (`732D039A...`), embora a API continuasse identificando a base 1.12.42 e a DLL 05 estivesse em 0.1.2. O cache recebia somente identidade/tags, sem o contrato `license_listing`.
- Restaurado o artefato central validado (`1839BEE7...`), com backup do executável, dados e SQL; catálogo e cinco processos de jogo preservados. Cache do 05 confirmou a listagem verificada e recente de cinco grupos ativos. Comando presente no binário carregado e KalsCrossChat ausente. Exibição visual de `/licencas` aguardando nova tentativa do jogador.
