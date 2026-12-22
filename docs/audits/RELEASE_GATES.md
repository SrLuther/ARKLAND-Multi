# Gates de release (fail-closed)

Ponto de entrada: `python scripts/check_release_gates.py [--mode release|prepare]` (também chamado por `_release.ps1`
como primeiro passo, antes de qualquer commit e antes do push). Princípio: **na ausência de evidência suficiente,
bloquear** (exit != 0). Nenhum gate publica, instala ou escreve no git.

| # | Gate | Script | Bloqueia quando | Reverter/contornar |
|---|------|--------|-----------------|--------------------|
| 0 | integridade dos validadores | `scripts/validator_integrity.py verify` (`--require-anchor --strict` em release) | manifesto/ancora ausente ou invalido; validador/arquivo critico alterado, removido ou novo sem registro; alteracao sem entrada revisada no registro; validador esvaziado (heuristica) ou que aceita argumento invalido com exit 0 (canario); orquestrador sem a lista de gates exigida; evidencia da suite sem vinculo, de outro commit, com validadores diferentes, incompleta ou incoerente | registrar a alteracao revisada em `docs/audits/protection_change_register.json` e renovar a ancora; nao ha bypass |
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
- Prova de frescor do remoto (`--remote-proof`): `offline` (PADRAO; o orquestrador nao contata o remoto; a continuidade em
  release **bloqueia** com `CONT-A06`, pois o frescor nao pode ser provado), `local` (so remoto em caminho local; usado em
  simulacoes com repositorio bare descartavel) e `network` (autorizacao expressa do operador; unico caminho para um release
  aprovado). Sem `--offline`, `check_release_continuity.py` recusa remoto de rede (`CONT-A07`) salvo `--allow-network-remote`.
- `prepare`: usado antes do build; `strict_zero`, `plugin_builds` e `manifest` são reportados como `PENDENTE` e não
  bloqueiam. **Nunca** autoriza commit/push/tag oficial: `_release.ps1` executa o modo `release` depois do commit local e
  antes do `git push` (se falhar, o commit permanece local; reverta com `git reset --soft HEAD~1`).

## Reversão e limites

- Os gates só leem. Para reverter a integração: remover os três trechos "Gates de release" de `_release.ps1`
  (`git revert` do commit que os introduziu). Não remova para "passar": corrija a evidência.
- A baseline estática é de **acompanhamento** (não aprova código). Números atuais: ver
  `docs/audits/static_baseline/baseline.json`. Config: `docs/audits/static_baseline/config/`.
- **Baseline vigente da recuperação: `baseline_v3.json`** (P2B-STATIC-001; padrão de `static_analysis_baseline.py compare`).
  A v3 foi gerada da mesma árvore de referência da v2 (`c2c66674`), com as mesmas ferramentas, configuração (hashes idênticos)
  e escopo; a única mudança foi declarar `plugin/arkshop_web` em `extraPaths` do pyright (reflete o `sys.path` real). Ruff e mypy
  são idênticos à v2; no pyright saíram 1.145 diagnósticos (99,7% `reportMissingImports`, agora resolvidos) e entraram 229 tipos reais
  antes mascarados por imports não resolvidos (3.508 -> 2.592), ou seja, a v3 expõe mais diagnósticos legítimos, não menos
  (`tests/gates/test_static_identity.py` verifica isso). v1 e v2 permanecem intactas; `measure` nunca sobrescreve arquivo existente.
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

## Raiz de confianca dos validadores (Fase 1.1)

Problema: quem altera um validador tambem pode alterar o manifesto que o protege. Por isso o manifesto
(`docs/audits/validator_integrity_manifest.json`, inventario SHA-256 dos arquivos criticos) nao basta; ele so vale
se o seu hash estiver **ancorado fora da arvore avaliada**:

| Componente | Onde vive | O que protege |
|---|---|---|
| Ancora (hash do manifesto + contagem/hash-prefixo do registro) | ref Git `refs/trust/validators/<id>` (blob no banco de objetos, lido de `.git`, nao da arvore) e/ou arquivo externo protegido fora do repositorio (`--anchor-file`) | autenticidade do manifesto; um agente que reescreve validador + manifesto na arvore e detectado porque a ancora nao muda |
| Registro de alteracoes | `docs/audits/protection_change_register.json` (append-only verificado contra a ancora) | toda alteracao de arquivo critico precisa de entrada: autor, revisor != autor, hash do diff revisado (recomputado), commit, justificativa, encadeamento manifesto antes -> depois |
| Evidencias vinculadas | bloco `binding` (commit, arvore, hash do manifesto) via `bind-evidence`; evidencia do executor tem digest proprio + hashes da guarda | evidencia de outro commit, antiga ou produzida por validadores diferentes e invalidada |
| Canario + lista de gates | `verify --canary`; `check_release_gates.py --list-gates` | validador trocado por `exit 0` fixo; gate obrigatorio removido/desativado |

Fluxo legitimo: alterar o validador -> commit -> `validator_integrity.py generate --update` -> `register-add`
(autor e revisor diferentes) -> revisao humana -> `anchor-create --update` (renova a ancora). Entre o registro e a
renovacao da ancora, `verify` avisa (`VI-A03`); em `--strict` (release) bloqueia.

**O que NAO protege (limites declarados, nao ha inviolabilidade):**
- Quem pode alterar **toda** a cadeia local (arvore, `.git`/refs, arquivo de ancora e o registro) forja tudo. A raiz de
  confianca local so eleva o custo e torna a adulteracao silenciosa detectavel por quem compara com uma ancora que
  guardou fora da maquina/repositorio.
- A "revisao independente" do registro e **autodeclarada**: nenhum script prova que outra pessoa revisou.
- Um validador malicioso que imita a CLI (argparse) e retorna 0 passa no canario e na heuristica; um teste adversarial
  documenta esse caso (`test_documented_limitation_*`). Apenas revisao humana e protecao remota cobrem isso.
- O manifesto cobre uma lista fixa de padroes (`CRITICAL_PATTERNS`); arquivo critico fora dos padroes nao e coberto.
- A ancora so existe depois que o agente principal/operador a cria (`anchor-create`); ate la o gate `validators` em release bloqueia.
- Dependente de autorizacao remota (PENDENTE): rulesets/CODEOWNERS/revisao obrigatoria no GitHub que impecam a mesma
  pessoa de alterar validador, manifesto e ancora no mesmo PR (ver `GITHUB_MAIN_PROTECTION_PROPOSAL.md`).

Cenarios adversariais testados (`tests/integrity/test_validator_integrity.py`, repositorios descartaveis): validador -> `exit 0`;
validador removido; alterado depois dos testes; manifesto adulterado; evidencia de outro commit; evidencia incompleta/incoerente/
com log substituido; configuracao estatica reduzida; alteracao nao revisada; gate obrigatorio desativado; resultados fabricados;
operacao legitima (nao bloqueada).

## Limitações conhecidas dos gates

- Justificativa por trailer `Test-Change:` é autodeclarada pelo autor do commit; a evidência de revisão é registrada, mas
  a revisão independente é um passo humano (não verificável por script).
- Um script de gate substituído por um que sempre retorna 0 agora é detectado por hash + âncora + canário + heurística
  (`validator_integrity.py`), mas **não** quando o atacante controla árvore, `.git` e âncora e imita a CLI (ver acima).
- A evidência de equivalência funcional é sempre humana; o gate só liga commit + requisito + teste.
- `skipped` na suíte integral é registrado, mas o gate não exige `skipped == 0`.
