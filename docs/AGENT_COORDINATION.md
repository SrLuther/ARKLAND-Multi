# Coordenação entre agentes e sessões

Política e mecanismo local para impedir que sessões/agentes sobrescrevam o trabalho umas das outras (causa registrada
na auditoria: trabalho não commitado de outra sessão misturado e lint em massa sem validação).

## Regras

1. **Um responsável por área.** Cada sessão reivindica um escopo (arquivos/globs) antes de editar; escopos ativos não
   podem se sobrepor.
2. **Worktrees e branches independentes** por sessão/agente. Nunca editar o checkout de outra sessão.
3. **Commits pequenos e temáticos.** Nada de commits "re-apply tudo"; cada commit explica uma mudança e cita evidência.
4. **Revisão independente antes da aprovação**: quem escreveu não aprova; o coordenador integra e é responsável pela
   evidência final.
5. **Proibido descartar alterações de terceiros** (`git reset --hard`, `git clean`, `git checkout -- .`, `stash drop`,
   remover worktrees/branches de outras sessões). Alterações pendentes de sessão interrompida são **preservadas**.
6. **Máximo de 3 subagentes simultâneos** (o contador é imposto pelo registro).
7. Builds C++ continuam seriais (`scripts/run_plugin_build.ps1`), conforme `AGENTS.md`.
8. **Validadores e evidencias sao protegidos** (`scripts/validator_integrity.py`): um agente nao altera um validador, o
   manifesto de integridade e a ancora no mesmo passo nao revisado. A alteracao de arquivo critico exige entrada em
   `docs/audits/protection_change_register.json` com revisor diferente do autor (autodeclarado localmente) e renovacao da
   ancora pelo agente principal/operador. Subagentes **nao** criam nem renovam a ancora.
9. **Execucao de testes** apenas pelo executor isolado (`scripts/run_tests_isolated.py`); resultado de subagente que nao
   anexa a evidencia do executor e RELATADO, nao COMPROVADO. O agente principal reproduz as validacoes criticas.
10. **Offline**: nenhum agente executa `git fetch/pull/push/ls-remote`, `gh` ou instalacao de pacotes sem autorizacao
    expressa; simulacoes de remoto usam repositorio bare local descartavel.

## Mecanismo

`scripts/agent_task_registry.py` grava `.local/agent-sessions/<id>.json` (a pasta `.local/` já é ignorada pelo git:
`/.local/` em `.gitignore`). Campos: id, agente, tipo (`main`/`subagent`), worktree, branch, escopo, status
(`ativa`/`encerrada`/`abandonada`), `started_at`, `heartbeat_at`, `ended_at`, `limitations`.

```
python scripts/agent_task_registry.py claim --id a3 --agent gates --worktree D:/DOC/wt --branch recovery/x --scope "scripts/check_*.py" "docs/audits/**" [--subagent]
python scripts/agent_task_registry.py heartbeat --id a3
python scripts/agent_task_registry.py check-conflicts --id a3 --worktree D:/DOC/wt
python scripts/agent_task_registry.py detect-stale
python scripts/agent_task_registry.py review --id a3 --reviewer "<nome>" --decision "preservar|assumir"
python scripts/agent_task_registry.py release --id a3 [--note "limitação/interrupção"]
python scripts/agent_task_registry.py list
```

Comportamento fail-closed:

- `claim` usa uma trava exclusiva (`.local/agent-sessions/.claim.lock`, O_EXCL) contra claims simultâneos; trava órfã
  bloqueia (revisão humana) e **nunca** é apagada automaticamente. Barras invertidas são normalizadas (`..\\x` é recusado).

- `claim` é **bloqueado** se: o escopo for vazio/amplo (`**`, caminhos absolutos ou com `..`); houver sobreposição com
  sessão ativa **ou abandonada ainda sem revisão humana**; o id já existir; ou já houver 3 subagentes ativos. A detecção
  de sobreposição é conservadora (na dúvida, bloqueia).
- Registro ilegível => todas as operações bloqueiam (não se prova ausência de conflito).
- `check-conflicts` lista arquivos modificados na worktree que pertencem ao escopo de outra sessão (ativa/abandonada) ou
  que estão fora do escopo da própria sessão.
- Sem `heartbeat` dentro do timeout (padrão 30 min, `--timeout-minutes`), `detect-stale`/`claim`/`list` marcam a sessão
  como **abandonada** (somente o JSON é alterado), registram a limitação e exigem `review` humano. **Nunca** apagam,
  revertem ou movem arquivos; `detect-stale` apenas informa quantas alterações pendentes foram preservadas. Uma sessão
  abandonada não pode ser encerrada nem ter o escopo reivindicado antes da revisão.

## Limitações

O registro é cooperativo (não impede edição direta de arquivos nem de sessões que não o consultem) e local à máquina.
Não substitui revisão humana nem os gates de release (`docs/audits/RELEASE_GATES.md`).
