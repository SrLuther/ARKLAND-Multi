# Proposta de protecao da `main` no GitHub

Status: PROPOSTA. Nada aqui foi aplicado no GitHub. Nenhum comando `gh api` abaixo deve ser executado sem autorizacao explicita e especifica do responsavel pelo repositorio.

**Declaracao de escopo (21/12/2026):** nenhuma configuracao do GitHub foi alterada, nenhum `gh`/`gh api` foi executado e nenhum push/fetch para o remoto real foi feito durante a Fase 1. Este documento so descreve o que um humano autorizado (admin do repositorio) precisaria aplicar. Itens marcados **[GITHUB]** so existem com configuracao no servidor; itens **[LOCAL]** sao rede de seguranca da maquina do operador e NAO substituem os primeiros.

## 1. Aviso central

O hook local `.githooks/pre-push` (e `scripts/check_release_continuity.py`) NAO e protecao suficiente contra sobrescrita remota:

- pode ser contornado com `git push --no-verify`;
- so vale na maquina onde `core.hooksPath` foi configurado;
- nao protege outros clones, outras maquinas, a interface web do GitHub nem tokens de automacao.

Ele e uma rede de seguranca contra acidentes do operador, nao um controle de acesso. A protecao efetiva contra force-push, delecao e regressao de historico so existe no servidor (GitHub).

## 2. Regras propostas (ruleset da branch `main`)

| Regra | Valor proposto |
|---|---|
| Proibir force-push (non-fast-forward) | Sim |
| Proibir delecao da branch | Sim |
| Exigir Pull Request | Sim (1 aprovacao minima; descartar aprovacoes obsoletas) |
| Status checks obrigatorios | `continuity` (workflow abaixo) e testes |
| Exigir branch atualizada com a base antes do merge | Sim (`strict`) |
| Restringir quem pode fazer push direto | Somente administradores/mantenedores (ou ninguem; so via PR) |
| Historico linear | Opcional (proibe merge commits; pode conflitar com o fluxo de reconciliacao por merge) |
| Aplicar tambem a administradores | Recomendado (sem bypass), ou bypass restrito e auditado |
| Padrao `release/*` | Mesmo ruleset (sem force-push/delecao) |
| Tags `v*` | Ruleset de tags: proibir atualizacao e delecao; criacao so por mantenedores |

### 2.1 Cobertura dos requisitos da Fase 1 (secao 8)

| Requisito | Mecanismo proposto | Onde vive |
|---|---|---|
| Proibir force-push | regra `non_fast_forward` em `main` e `release/**` | **[GITHUB]** (local: hook so detecta, contornavel) |
| Proibir exclusao da branch | regra `deletion` | **[GITHUB]** |
| Verificacoes obrigatorias | status checks `continuity`, `secrets`, `test-integrity`, `changelog-evidence`, `static-baseline`, `isolated-suite` (um job por gate de `docs/audits/RELEASE_GATES.md`), com `strict` | **[GITHUB]** (os scripts rodam tambem localmente) |
| Revisao antes da integracao | `pull_request` com >= 1 aprovacao, descartar aprovacoes obsoletas, aprovacao do ultimo push por quem nao empurrou; CODEOWNERS (abaixo) | **[GITHUB]** |
| Controle de permissoes | push direto proibido (so via PR); `bypass_actors: []`; tokens de automacao sem permissao de bypass; permissao de criar tags `v*` restrita a mantenedores | **[GITHUB]** |
| Bloqueio quando gates falham | status checks obrigatorios: PR nao integra com check vermelho/ausente; tags `v*` criadas somente por workflow que reexecuta o gate `continuity --mode release` | **[GITHUB]** + workflow |
| Nao reutilizar versao / tags imutaveis | ruleset de tags `v*` (`update`, `deletion`, `non_fast_forward`) | **[GITHUB]** |

CODEOWNERS (proposta, nao criado): exigir revisao de um responsavel para `scripts/check_*`, `.githooks/**`, `docs/audits/**`, `ark_test_isolation/**`, `tests/**`, `pytest.ini`, `AGENTS.md`, `_release.ps1` e `.github/**`, de modo que ninguem enfraqueca os gates dentro do mesmo PR que os usa (requer `require_code_owner_review: true`). Excecoes de continuidade (`continuity_known_exceptions.json`) tambem ficam sob CODEOWNERS: elas so valem se datadas e justificadas, e uma entrada nova e uma mudanca revisavel.

## 3. Workflow CI minimo sugerido

NAO foi criado `.github/`. O YAML abaixo e apenas texto de proposta; para adota-lo, um humano deve cria-lo em `.github/workflows/continuity.yml` por PR.

```yaml
name: continuity
on:
  pull_request:
    branches: [main, 'release/**']
  push:
    tags: ['v*']
permissions:
  contents: read
jobs:
  continuity:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0        # historico completo: necessario para ancestralidade
          fetch-tags: true
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Verificar continuidade (somente leitura)
        run: python -I scripts/check_release_continuity.py --mode ci --remote origin --max-ref-age-hours 1 --verify-remote   # em tags/releases: --mode release
      - name: Testes do verificador
        run: python -m pip install pytest && python -m pytest tests/continuity -q
```

Observacoes: em `pull_request` o HEAD do checkout e um merge commit sintetico; para checar a ancestralidade do ramo do PR, adaptar com `--expected-commit` ou checar fora do merge sintetico. Isto deve ser validado num PR de teste antes de torná-lo obrigatorio.

## 4. O que depende do GitHub x o que local/scripts podem fazer

| Garantia | Depende do GitHub (servidor) | Local / scripts |
|---|---|---|
| Impedir force-push na `main` | SIM (ruleset). Local: so aviso, contornavel | Hook detecta nao fast-forward na maquina do operador |
| Impedir delecao de branch/tag | SIM | Hook bloqueia delecao na maquina do operador |
| Exigir PR e revisao | SIM | Nao ha como impor |
| Exigir checks verdes antes do merge | SIM | Scripts so reportam |
| Restringir quem faz push | SIM | Nao ha como impor |
| Tags imutaveis | SIM (ruleset de tags) | Verificador compara tags com pins documentados (somente deteccao) |
| Detectar versao duplicada/tag para outro commit | Parcial (CI roda o mesmo verificador) | SIM (`check_release_continuity.py`) |
| Detectar que HEAD omite commits publicados | Parcial (CI) | SIM (ancestralidade) |
| Provar que a ref local nao esta desatualizada | Nao | `--verify-remote` (ls-remote) ou fetch manual |
| Proteger contra quem usa `--no-verify` ou outra maquina | SIM, apenas pelo servidor | NAO |
| Backup/recuperacao do historico | Nao e garantido pelo GitHub | Bundles (`git bundle`) feitos localmente; ver `tests/continuity/test_bundle_recovery.py` |

## 5. Comandos `gh api` de EXEMPLO (NAO EXECUTAR)

Marcados como NAO EXECUTAR: dependem de revisao do schema atual da API e de autorizacao. Substituir `OWNER/REPO`.

```text
# NAO EXECUTAR - exemplo: ruleset da main
gh api -X POST repos/OWNER/REPO/rulesets --input - <<'JSON'
{
  "name": "protect-main",
  "target": "branch",
  "enforcement": "active",
  "conditions": {"ref_name": {"include": ["refs/heads/main", "refs/heads/release/**"], "exclude": []}},
  "rules": [
    {"type": "deletion"},
    {"type": "non_fast_forward"},
    {"type": "pull_request", "parameters": {"required_approving_review_count": 1, "dismiss_stale_reviews_on_push": true, "require_code_owner_review": false, "require_last_push_approval": false, "required_review_thread_resolution": false}},
    {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": true, "required_status_checks": [{"context": "continuity"}]}}
  ],
  "bypass_actors": []
}
JSON

# NAO EXECUTAR - exemplo: ruleset de tags imutaveis
gh api -X POST repos/OWNER/REPO/rulesets --input - <<'JSON'
{
  "name": "protect-release-tags",
  "target": "tag",
  "enforcement": "active",
  "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
  "rules": [{"type": "deletion"}, {"type": "update"}, {"type": "non_fast_forward"}],
  "bypass_actors": []
}
JSON

# NAO EXECUTAR - exemplo: somente leitura, listar rulesets atuais
gh api repos/OWNER/REPO/rulesets
```

## 6. Plano de adocao e rollback (proposto)

1. Rodar o ruleset em `enforcement: "evaluate"` (dry-run) para ver o que seria bloqueado.
2. Habilitar o workflow `continuity` via PR e confirmar o resultado num PR de teste.
3. Promover para `active`. Rollback: mudar `enforcement` para `disabled` ou remover o ruleset (`gh api -X DELETE repos/OWNER/REPO/rulesets/ID`, NAO EXECUTAR sem autorizacao).
4. Antes de qualquer ativacao: registrar a `main` atual (SHA) e manter bundle local de todas as refs.

## 7. Limitacoes

- Esta proposta nao foi validada contra a API real (sem acesso/autorizacao); os JSONs devem ser conferidos na documentacao vigente do GitHub.
- O verificador em `--mode release` exige `git ls-remote` (prova de frescor); sem rede/remoto ele BLOQUEIA (fail-closed). Em CI isso e esperado, pois o runner tem rede.
- Hooks (`.githooks/*`) e `scripts/install_git_hooks.ps1` sao conveniencia local; qualquer pessoa/maquina/token sem o hook (ou com `--no-verify`) ignora tudo isto. Apenas o item **[GITHUB]** protege o remoto.
- Plano gratuito/privado pode limitar rulesets/branch protection; confirmar o plano do repositorio.
