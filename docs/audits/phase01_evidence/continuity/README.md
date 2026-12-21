# Evidencias de continuidade Git (Fase 1, Subagente 1) - 2026-12-21

Tudo foi executado em repositorios DESCARTAVEIS (pytest tmp / clone descartavel do historico real em pasta temporaria). Nenhum push, fetch de rede, commit, tag ou alteracao no repositorio real; nada no GitHub.

Reproducao (APPDATA/LOCALAPPDATA/USERPROFILE/HOME/TEMP/TMP apontados para pasta vazia):
`python -m pytest -p no:cacheprovider --basetemp=<pasta> tests/continuity -v`  -> 49 passed (303.79 s) - ver `pytest_continuity_full.txt`.

| # | Cenario | Condicao simulada | Esperado | Obtido | Evidencia (teste / arquivo) | Situacao |
|---|---|---|---|---|---|---|
| 1 | Branch local desatualizada | outra maquina avanca origin/main; HEAD de release cortado do main antigo; tambem ref nao buscada | BLOQUEIO CONT-B01 / CONT-A04 | bloqueado (exit 1) | `test_scn1_local_branch_stale_vs_origin_blocks`, `test_scn1_ref_not_fetched_detected_by_verify_remote`, `test_stale_fetch_age_blocks`; real: `real_history_verdicts.txt` (HEAD=c00e1092/efbc090c/d58397e6 => CONT-B01) | PASSOU |
| 2 | Historico divergente | remoto e local avancam em paralelo; push --force | BLOQUEIO CONT-B01 e hook CONT-P01; remoto intacto | bloqueado; hook real recusou `git push --force`, remoto inalterado | `test_scn2_diverged_history_blocks`, `test_real_hook_blocks_force_push_but_no_verify_bypasses_it`, `test_prepush_non_fast_forward_blocked`; real: pre-push efbc090c sobre 28c0db95 => CONT-P01 | PASSOU |
| 3 | Versao duplicada | tag vX ja aponta outro commit / versao ja no CHANGELOG de outro commit | BLOQUEIO CONT-D03 / CONT-D04 | bloqueado | `test_scn3_*`; real: HEAD=c084be42 (1.12.58 ja em 28c0db95) => CONT-D04; HEAD=c4c720ad => D03+D04 | PASSOU |
| 4 | Tag inconsistente | tag semver nao ancestral de HEAD; tag pinada movida; pin sem isencao explicita | BLOQUEIO CONT-B02 / CONT-B04 | bloqueado; isencao so com `ancestry_exempt` explicito e reportada como INFO | `test_scn4_*`, `test_pin_alone_does_not_exempt_tag_ancestry`; real: 24 tags fora de 28c0db95 => CONT-B02; mover v1.12.54 => CONT-P04 | PASSOU |
| 14 | Recuperacao de backup | bundle sintetico (roundtrip) e bundle REAL BK-20261221-0130 (somente leitura) | verify/fetch/fsck limpos; refs/SHAs/arvore identicos; bundle intocado | verify OK ("complete history"), fsck limpo, origin/main=28c0db95, orfao c4c720ad recuperavel, mtime/size do bundle inalterados | `test_scn14_bundle_roundtrip_*`, `test_scn14_real_bundle_verify_fetch_fsck_readonly`, `scn14_bundle_cli.txt` (sha256 1520afc1...ef29, 1734 refs) | PASSOU |

Outros arquivos: `real_history_verdicts.txt` (veredito contra historico real + pre-push + auditoria historica), `install_hooks_run.txt` (execucao real do instalador em repo descartavel).

## Veredito contra o incidente de 10/12 (historico real)
- origin/main (28c0db95) publicando 1.12.58: BLOQUEADO (CONT-B02: 24 tags semver nao ancestrais; CONT-C01: 9 branches origin/release/* com codigo fora).
- Branch reconciliada c084be42: ancestralidade OK, mas BLOQUEADO por CONT-D04 (1.12.58 reutilizada; exige nova versao).
- Linhas 1.12.52/1.12.53/1.12.54 (c00e1092, efbc090c, d58397e6, orfao c4c720ad): BLOQUEADAS (CONT-B01/B02/C01; o orfao tambem D03/D04).
- Push nao fast-forward sobre origin/main: CONT-P01. Mover tag v1.12.54: CONT-P04. Push FF legitimo de c084be42: liberado (esperado).
- Auditoria historica (`--mode audit`, nao e gate) acusa duas linhas para 1.12.54 (c4c720ad, d58397e6), 1.12.26 e 1.11.5.

## Limitacoes
- Hooks locais nao protegem o remoto (`--no-verify` os contorna: provado em teste). Protecao efetiva = GitHub (`docs/audits/GITHUB_MAIN_PROTECTION_PROPOSAL.md`, nada aplicado).
- A guarda de isolamento do pytest proibe iniciar powershell; o instalador foi exercitado manualmente (`install_hooks_run.txt`) e coberto no pytest apenas por verificacao estatica.
- `--mode release` exige `git ls-remote` (sem rede/remoto => BLOQUEIA). Nesta execucao o "remoto" era o repositorio local, nao o GitHub.
- Gates de manifesto/validacoes/falhas criticas pertencem a `scripts/check_release_gates.py` (gates 2-9), nao a este verificador.
