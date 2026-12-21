# Evidencias dos gates e da continuidade (Fase 1.1, Subagente 3) - 2026-12-21

Tudo OFFLINE e em repositorios/espelhos DESCARTAVEIS em pasta temporaria. Nenhum `git fetch/ls-remote/push` contra o `origin` real, nenhum `gh`,
nenhuma instalacao de pacotes. `git fetch` so ocorreu entre pastas locais descartaveis (remoto simulado).

## Roteiro reproduzivel H01-H07, H09-H13, H15 (H08 e H14: agente principal/executor/backup)
```
python docs/audits/phase01_1_evidence/gates/reproduce_h_scenarios.py --out <pasta> --tools-dir <pasta Scripts da venv local com ruff>
```
(HOME/USERPROFILE/APPDATA/LOCALAPPDATA/TEMP em pasta vazia; `--tools-dir` so para H11.) Saidas: `h_scenarios_transcript.txt`, `h_scenarios_result.json`.
Resultado observado (execucao do Subagente 3): 13 cenarios, 0 falhas.

## Replay de continuidade contra o historico real, em espelho descartavel
```
git clone -q --mirror --no-hardlinks <repo>/.git <espelho.git>          # so leitura do repositorio local
python docs/audits/phase01_1_evidence/gates/replay_history_verdicts.py --mirror <espelho.git> --out <pasta>
```
Resultado: `history_replay.txt` - 6 HEADs historicos + 2 pre-push com os MESMOS codigos CONT-* registrados na Fase 1 (0 divergencias) e as 9 refs
`refs/preserve/phase01/named/*` (dado novo, sem registro anterior). Remoto simulado = espelho local reescrito (main := origin/main).

## Suites (pytest, ambiente redirecionado) - ver docs/audits/phase01_1_evidence/gates/pytest_*.txt
