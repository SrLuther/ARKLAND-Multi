# Gates de release (fail-closed)

Ponto de entrada: `python scripts/check_release_gates.py [--mode release|prepare]` (também chamado por `_release.ps1`
como primeiro passo, antes de qualquer commit e antes do push). Princípio: **na ausência de evidência suficiente,
bloquear** (exit != 0). Nenhum gate publica, instala ou escreve no git.

| # | Gate | Script | Bloqueia quando | Reverter/contornar |
|---|------|--------|-----------------|--------------------|
| 1 | continuidade | `scripts/check_release_continuity.py --mode release` | script ausente ou exit != 0 | corrigir a causa; não há bypass |
| 2 | segredos | `scripts/check_secrets.py` | script ausente ou exit != 0 | remover o segredo e rotacionar |
| 3 | integridade de testes | `scripts/check_test_integrity.py --base <ref> --worktree` (compara base x worktree, inclui o não commitado) | base não resolve; teste removido/renomeado, menos asserts, novo skip/xfail, tolerância maior, `except: pass`, noqa/type:ignore novo, suíte removida do pipeline, sem justificativa | registrar em `docs/audits/test_change_justifications.json` ou trailer `Test-Change: <motivo>; Evidence: <ref>` |
| 4 | changelog | `scripts/check_changelog_evidence.py --release` | baseline ausente; entrada histórica alterada; versão duplicada não documentada (ou cópia documentada alterada); itens `Unreleased` legados sem evidência (em `--release` a isenção legada NÃO vale); entrada nova sem `Evidência:` válida (commit ancestral de HEAD, arquivos alterados no commit, teste existente, requisito) | corrigir a entrada; baseline só é criada uma vez (`freeze`) |
| 5 | baseline estática | `scripts/static_analysis_baseline.py check` | aumento por ferramenta/componente/regra; baseline/config ausente, ilegível ou divergente; exclusão artificial na config | corrigir o código; `update` só reduz (`--allow-increase --justification` registra aumento) |
| 6 | strict-zero | `scripts/static_analysis_baseline.py strict-zero` | **qualquer** diagnóstico (hoje FALHANDO: release oficial permanece bloqueada) | zerar erros legítimos; é o bloqueio definitivo |
| 7 | suíte integral isolada | `.local/evidence/full_suite_result.json` | ausente; `exit_code != 0`; sem contagens; `failed/errors > 0`; sem `isolated: true`; commit não é HEAD (ou ancestral com só metadados de release alterados); hash do log divergente | reexecutar a suíte isolada e regravar a evidência |
| 8 | builds de plugin | `.local/build-logs/*.result.json` (de `scripts/run_plugin_build.ps1`) | para cada DLL alterada desde `--base`: sem result.json, `exit_code != 0`, DLL anterior ao início do build, hash diferente do manifesto | recompilar via `run_plugin_build.ps1` (serial) |
| 9 | manifesto | `scripts/release_manifest.py verify` | manifesto ausente/incompleto; árvore suja; commit/tree divergentes; binário com hash diferente; versões/evidências divergentes; **versão já usada** por outro commit `release: vX` (qualquer ref, inclusive stash/órfãos) ou por tag `vX` != HEAD | regenerar após novo commit limpo |

Formato da evidência da suíte (`full_suite_result.json`): `{"exit_code":0,"passed":N,"failed":0,"errors":0,"skipped":K,
"isolated":true,"commit":"<sha>","log":"<arquivo no mesmo diretório>","log_sha256":"<hash>"}`.

## Modos

- `release` (padrão): todos os gates bloqueiam.
- `prepare`: usado antes do build; `strict_zero`, `plugin_builds` e `manifest` são reportados como `PENDENTE` e não
  bloqueiam. **Nunca** autoriza commit/push/tag oficial: `_release.ps1` executa o modo `release` depois do commit local e
  antes do `git push` (se falhar, o commit permanece local; reverta com `git reset --soft HEAD~1`).

## Reversão e limites

- Os gates só leem. Para reverter a integração: remover os três trechos "Gates de release" de `_release.ps1`
  (`git revert` do commit que os introduziu). Não remova para "passar": corrija a evidência.
- A baseline estática é de **acompanhamento** (não aprova código). Números atuais: ver
  `docs/audits/static_baseline/baseline.json`. Config: `docs/audits/static_baseline/config/`.
- Equivalência funcional não é provada pelo gate de changelog; ele exige commit + requisito + teste para revisão humana.
- Exceções documentadas do changelog (versões sem commit próprio, como 1.12.47–49) estão em
  `docs/audits/changelog_baseline.json` (`exceptions`).

## Inconsistências históricas (documentadas, não reescritas)

Registradas em `docs/audits/changelog_baseline.json` (`historical_inconsistencies`, `documented_duplicates`, `exceptions`)
e impressas por `check_changelog_evidence.py`:

- 1.12.54 existe em duas variantes (`d58397e6` na main e `c4c720ad` órfão); 1.12.45 aparece 3 vezes no changelog.
- 1.12.55: a tag aponta para `75036a28`, não para o commit de release `805a8a27`. Não há tags v1.12.56–58.
- 1.12.57 e 1.12.58: commits só de metadados; a correção descrita na 1.12.58 não está no commit `28c0db95`; o número
  1.12.58 foi reutilizado pelo conteúdo reconciliado. **1.12.58 não pode ser reutilizada**: o gate de manifesto bloqueia
  qualquer release cuja versão já foi usada (hoje `src/version.py` ainda diz 1.12.58, logo o gate `manifest` em modo
  `release` bloqueia até a decisão do operador sobre a próxima versão).

## Baseline estática: ambiente de medição

Totais do pyright dependem do interpretador cujo `site-packages` ele usa (pacotes ausentes viram `reportMissingImports`;
versões de bibliotecas mudam tipos). A baseline agora grava `environment` (versão do Python, nº e hash dos pacotes) e
`check` avisa quando o ambiente difere. `STATICBL_PROJECT_PYTHON` fixa o interpretador (passado ao pyright por
`--pythonpath`). `check --json-out <arquivo>` grava o resumo medido (para auditoria/diff por arquivo).

## Limitações conhecidas dos gates

- Justificativa por trailer `Test-Change:` é autodeclarada pelo autor do commit; a evidência de revisão é registrada, mas
  a revisão independente é um passo humano (não verificável por script).
- Um script de gate substituído por um que sempre retorna 0 não é detectado (falta assinatura/hash dos scripts de gate).
- A evidência de equivalência funcional é sempre humana; o gate só liga commit + requisito + teste.
- `skipped` na suíte integral é registrado, mas o gate não exige `skipped == 0`.
