# Evidências de homologação — agente principal (Fase 1.1)

Todas as execuções foram feitas pelo agente principal, offline, com HOME/APPDATA/TEMP redirecionados e proxy-armadilha
(`127.0.0.1:9`; nenhuma tentativa de rede). Commit avaliado nos cenários H: `d82cdf88b525fd0411e2fa05c8fb726002f44967`
(scripts de proteção idênticos aos do HEAD final; depois dele só entram documentos, manifesto, registro e âncora).

| Arquivo | O que é |
|---|---|
| `h_principal.py` / `h_principal_result.json` | H08 (escrita fora, leitura de credencial simulada, rede) e H10 (inclusive com justificativa revisada e revisor = autor) + controles positivos. 10/10. |
| `h_sa3_script_reproduced_by_principal*.{json,txt}` | Roteiro do subagente 3 (H01–H07, H09, H11–H13, H15) executado e lido pelo principal. 13/13. |
| `ev_protection_final.json` (+ `.junit.xml` **fora do repositório**) | Evidência **do executor oficial** da execução final das suítes de proteção (`tests/isolation tests/executor tests/integrity tests/gates tests/continuity`: **412 passed, 1 skipped, 0 failed**, `isolation_valid=true`). `dirty=true` e seleção parcial: **serve para homologação, não para release**. O `.junit.xml` **não foi commitado**: os nomes dos testes parametrizados contêm as constantes **fictícias** do scanner (formato de chave NVIDIA) e o `check_secrets` bloqueou o commit; o arquivo está em `BK-20261221-0840-P11\evidence_junit\` e o SHA-256 dele consta em `log_sha256` da evidência (confere). |
| `static_compare_after_fix.json` | `compare` individual vs baseline v2: 4.166 preexistentes, 0 novos. |
| `protection_final_console.txt` | Saída do console da execução acima. |

H14 (recuperação de backup) foi feita por comandos manuais de leitura nos backups e restauração em pasta descartável;
resultado resumido em `docs/audits/ARKLAND_PROTECTION_HOMOLOGATION.md` §1.
