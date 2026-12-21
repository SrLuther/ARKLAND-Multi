# Homologacao dos hooks locais (Fase 1.1, Subagente 3) - 2026-12-21

Tudo em repositorios DESCARTAVEIS (pasta temporaria). Nenhum hook instalado nos repositorios reais; `core.hooksPath` real intocado.

## install_git_hooks.ps1 (execucao manual em repo descartavel, Windows PowerShell 5.1)
| Passo | Resultado | exit |
|---|---|---|
| install | `core.hooksPath=.githooks configurado (somente este repositorio)` | 0 |
| install de novo (idempotencia) | `ja e .githooks; nada a fazer` | 0 |
| valor conflitante (`other`) sem -Force | `ABORTADO ... Nada foi alterado`; valor permaneceu `other` | 2 |
| `-Uninstall` com valor `.githooks` | `core.hooksPath removido (local)`; valor vazio | 0 |

## Testes automatizados (`tests/integrity/test_hooks_homologation.py`, 5 testes)
- pre-commit bloqueia segredo FICTICIO (valor nunca impresso) e libera commit limpo; falha fechada sem Python.
- pre-push: fast-forward liberado; force-push nao-FF e delecao bloqueados (main do remoto simulado intacta).
- `--no-verify` CONTORNA o hook (limitacao documentada em teste).
- `validator_integrity.py hooks-status` detecta hook ausente (VI-H01 core.hooksPath ausente; VI-H02 outro caminho; VI-H03 arquivo ausente; VI-H04 difere do manifesto).
- worktrees: `core.hooksPath` e herdado por TODAS as worktrees; valor relativo resolve por worktree: worktree em branch sem `.githooks/` fica SEM hooks silenciosamente (segredo passou); valor absoluto cobre todas.
- Hooks com CRLF executaram no Git for Windows (teste manual).

Rollback: `install_git_hooks.ps1 -Uninstall` ou `git config --local --unset core.hooksPath`.
