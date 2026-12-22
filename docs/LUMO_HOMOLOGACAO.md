# Lumo: homologação operacional

Somente em servidor Discord de TESTE com canais de teste (nunca o oficial). Use um token de teste e `instance_path` próprio. Para acelerar, edite as datas `lumo_*_next_at` e os carimbos no settings de teste (o intervalo de 6 h é fixo no código; use relógio do sistema ou aguarde).

| Comportamento | Teste automatizado | Verificação manual (homologação) | Aceite |
|---|---|---|---|
| Intervalo global mínimo de 6 h (principal + jogo) | `test_lumo_global_limit_restart.py` (48 h, canais separados/compartilhado), `test_lumo_flood_48h.py` | Ativar anúncios nos dois canais de teste e deixar 12 h com conversa humana a cada hora | Nunca dois anúncios automáticos com menos de 6 h entre si, em qualquer canal |
| Respeito à atividade humana | `test_lumo_main_announcement_spacing.py`, `test_lumo_flood_48h.py` | Deixar a última mensagem do canal ser do Lumo; nada deve ser enviado até uma pessoa falar | Zero anúncios enquanto a última mensagem for do Lumo; envio só após mensagem humana e >= 6 h |
| Canais compartilhados e separados | parametrização `shared` nos testes acima | Repetir o ciclo com `lumo_interaction_channel_id` igual e diferente de `lumo_game_chat_channel_id` | Mesmo limite de 6 h nas duas configurações |
| Persistência após reinício | `test_lumo_global_limit_restart.py::test_restart_in_the_middle...`, `test_lumo_announcement_spacing.py` | Após um anúncio, reiniciar o WebStore em < 6 h | Nenhum novo anúncio antes de 6 h do carimbo |
| Falha de gravação + reinício | `test_lumo_restart_after_failed_save.py` | Após um anúncio, tornar `settings.json` somente leitura, reiniciar, restaurar permissão | Sem reenvio antes de 6 h (carimbo no sidecar); sidecar apagado/corrompido: primeiro anúncio adiado 6 h |
| Sem mensagens duplicadas | `test_lumo_echo_and_capture.py::test_same_game_event_delivered_twice...`, `test_lumo_announcement_spacing.py` | Disparar o mesmo evento de jogo duas vezes | Uma única resposta |
| Sem ciclo Discord<->jogo | `test_lumo_echo_and_capture.py`, `test_lumo_global_limit_restart.py::test_*relay*` | Escrever no Discord de teste e no jogo de teste; observar o canal | Lumo nunca responde a si mesmo nem ao eco do relay; sem reentrada |
| Captura do chat independente do Lumo | `test_lumo_echo_and_capture.py::test_discord_capture_is_independent...` | Desligar Lumo e manter o Chat Arkland ligado | Chat continua sendo capturado/relayado |
| Cooldown de 10 min para menções | `test_lumo_echo_and_capture.py::test_greeting_mention_keeps_ten_minute_cooldown`, `test_lumo_global_limit_restart.py::test_mention_reply_cooldown...` | Mencionar o Lumo 2x em < 10 min | Segunda menção sem resposta até 10 min |
| BetLand automático desligado | `test_lumo_flood_48h.py::test_auto_betland...`, `test_lumo_betland_migration.py` | Carregar um settings legado de teste | `lumo_auto_betland_enabled`, `lumo_auto_polls_enabled`, `lumo_game_auto_betland_enabled` = false |

## Como ler o estado

- Sidecar do carimbo: `<instance_path>/lumo_last_auto_announcement.json` (`{"last_auto_at": "..."}`). Efetivo = máximo entre ele, os carimbos `lumo_*_last_auto_announcement_at` do settings e a memória do processo.
- Log (`arkshop_web.lumo.gateway`): `sent_state_not_saved` (envio ok, gravação falhou) e avisos "sidecar do carimbo ... reiniciado por segurança" (fail-closed).
- Auditoria: `lumo_automatic_announcement` / `lumo_game_announcement` com `status`.

## Limitação conhecida

Se settings E sidecar forem perdidos ao mesmo tempo (disco totalmente indisponível, apagado e sem backup) a memória do envio anterior não existe; o sistema não consegue saber. Mitigações: sidecar ilegível/corrompido fecha em fail-closed; a regra de atividade humana impede novo envio enquanto a última mensagem do canal for do próprio Lumo. Sidecar ausente é tratado como instalação nova.
