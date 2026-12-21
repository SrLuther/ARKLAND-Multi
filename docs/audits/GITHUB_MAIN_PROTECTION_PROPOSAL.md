# Proposta de protecao da `main` no GitHub

Status: PROPOSTA (complementada na Fase 1.1, 2026-12-21; ainda NADA aplicado remotamente). Nada aqui foi aplicado no GitHub. Nenhum comando `gh api` abaixo deve ser executado sem autorizacao explicita e especifica do responsavel pelo repositorio.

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
        run: python -I scripts/check_release_continuity.py --mode ci --remote origin --max-ref-age-hours 1 --verify-remote --allow-network-remote   # em tags/releases: --mode release (--allow-network-remote: o runner tem rede; localmente o padrao recusa remoto de rede)
      - name: Integridade dos validadores (ancora no refs/trust, protegida por ruleset)
        run: |
          git fetch origin 'refs/trust/validators/*:refs/trust/validators/*'
          python -I scripts/validator_integrity.py verify --anchor-ref refs/trust/validators/<id> --require-anchor --strict --canary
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

## 8. Complementos da Fase 1.1 (somente proposta; nada aplicado)

### 8.1 Controles adicionais propostos

| Controle | Proposta | Onde vive | Estado |
|---|---|---|---|
| Controle de bypass | `bypass_actors: []`; nenhum token de automacao (PAT/app) com permissao de bypass; admins sujeitos as regras; alteracao do ruleset so por proprietarios da organizacao e auditada (audit log) | **[GITHUB]** | PENDENTE |
| Protecao de arquivos criticos | CODEOWNERS com `require_code_owner_review: true` para `scripts/check_*.py`, `scripts/static_analysis_baseline.py`, `scripts/release_manifest.py`, `scripts/agent_task_registry.py`, `scripts/validator_integrity.py`, `scripts/run_tests_isolated.py`, `scripts/run_plugin_build.ps1`, `_release.ps1`, `.githooks/**`, `ark_test_isolation/**`, `pytest.ini`, `docs/audits/static_baseline/**`, `docs/audits/validator_integrity_manifest.json`, `docs/audits/protection_change_register.json`, `docs/audits/*_baseline.json`, `docs/audits/continuity_known_exceptions.json`, `AGENTS.md`, `.github/**` (lista = padroes de `CRITICAL_PATTERNS` em `scripts/validator_integrity.py`) | **[GITHUB]** (arquivo CODEOWNERS precisa de PR) | PENDENTE |
| Revisao independente dos validadores | PR que toque arquivo critico exige aprovacao de um code owner que **nao** seja o autor (`require_last_push_approval: true`); o registro local `protection_change_register.json` e autodeclarado, so a regra do servidor impede a auto-aprovacao | **[GITHUB]** | PENDENTE |
| Controle de workflows | `.github/workflows/**` sob CODEOWNERS; `permissions: contents: read` por padrao; acoes fixadas por SHA; proibir `pull_request_target` com checkout de codigo do PR; segredos de release so em ambiente protegido (`environment` com revisores) | **[GITHUB]** | PENDENTE |
| Protecao da ancora de confianca | ruleset de refs `refs/trust/**`: proibir update, delecao e force-push (criacao so por mantenedor); a ancora local (`refs/trust/validators/<id>`) so tem valor quando ha copia protegida fora da maquina do agente | **[GITHUB]** + decisao do operador | PENDENTE |
| Status checks obrigatorios | um job por gate (`validators`, `continuity`, `secrets`, `test-integrity`, `changelog-evidence`, `static-baseline`, `isolated-suite`) com `strict`; o job `validators` executa `validator_integrity.py verify --require-anchor --strict --canary` a partir de uma ancora protegida (`refs/trust/validators/*`) | **[GITHUB]** | PENDENTE |
| Rastreabilidade das publicacoes | tags `v*` imutaveis (ruleset de tags); releases criadas somente por workflow que anexa o manifesto (`release_manifest.json`), o estado dos gates e a evidencia do executor isolado; ambiente `release` com aprovacao obrigatoria | **[GITHUB]** + workflow | PENDENTE |
| Proibir force-push / exclusao da `main` e `release/**` | `non_fast_forward` + `deletion` (ver secao 2) | **[GITHUB]** | PENDENTE |
| Revisoes obrigatorias | `pull_request` com >= 1 aprovacao, descartar aprovacoes obsoletas, aprovacao do ultimo push por outro usuario, resolucao de conversas | **[GITHUB]** | PENDENTE |

### 8.2 O que PERMANECE pendente de aplicacao remota (resumo)

Nenhum dos itens da tabela acima esta aplicado; **o processo de desenvolvimento NAO deve ser declarado integralmente protegido**
enquanto eles estiverem abertos. Em especial: (1) sem ruleset, `git push --force`, exclusao da `main`, `--no-verify` e commits direto
na `main` por outra maquina/token continuam possiveis; (2) sem CODEOWNERS/revisao obrigatoria, o mesmo agente pode alterar validador,
manifesto, registro e ancora no mesmo PR; (3) sem copia protegida da ancora, quem controla a maquina controla a raiz de confianca;
(4) sem tags imutaveis, versao/tag pode ser reutilizada fora da maquina verificada. Requer autorizacao especifica do operador e
ação de um administrador do repositorio; nenhum `gh` foi executado.

### 8.3 Hooks locais: instalacao, verificacao e rollback (homologados somente em repositorios descartaveis)

Homologacao (Fase 1.1): `tests/integrity/test_hooks_homologation.py` e `docs/audits/phase01_1_evidence/hooks/` (repositorios em pasta
temporaria; nada instalado nos repositorios reais).

Instalacao (NAO executada nos repositorios reais; requer autorizacao especifica):
```text
powershell -File scripts/install_git_hooks.ps1 -Repo <caminho>      # git config --local core.hooksPath .githooks (idempotente; nao sobrescreve outro valor sem -Force)
python scripts/validator_integrity.py --root <caminho> hooks-status # detecta hook ausente/desativado/alterado
```
Rollback: `powershell -File scripts/install_git_hooks.ps1 -Repo <caminho> -Uninstall` (remove `core.hooksPath` somente se for
`.githooks`) ou `git config --local --unset core.hooksPath`. Nada e apagado; hooks proprios em `.git/hooks` voltam a valer.

Efeitos sobre worktrees compartilhadas (comprovados em repositorio descartavel com `git worktree add`):
- `core.hooksPath` e gravado na configuracao do repositorio **comum** e vale para **todas** as worktrees (salvo `extensions.worktreeConfig`);
  um unico `install` ativa (ou, no `-Uninstall`, desativa) os hooks em todas elas, inclusive de outras sessoes.
- O valor relativo `.githooks` e resolvido contra a raiz de **cada** worktree: uma worktree cuja branch nao contem `.githooks/`
  fica **sem hooks, silenciosamente** (commit com segredo passou no teste); `validator_integrity.py hooks-status` acusa o caso (`VI-H03`).
  Um caminho absoluto vale para todas, mas passa a executar os hooks de UMA arvore em todas (e a quebrar se ela for movida/removida).
- Se a branch/worktree tiver o `.githooks` desatualizado, vale o conteudo daquela worktree (nao ha versao unica); o manifesto de
  integridade cobre `.githooks/*`.
- Hooks locais seguem contornaveis (`--no-verify`, outro clone, interface web): ver secao 1.
- Os hooks em CRLF funcionam no Git for Windows (testado); em Linux/CI o arquivo precisa estar em LF: recomenda-se `.gitattributes`
  `.githooks/* text eol=lf` (fora do escopo desta fase; PENDENTE de decisao).
