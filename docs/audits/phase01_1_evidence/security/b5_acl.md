# B5 (sensitive-local-only) — permissões (Fase 1.1)

Responsável: Subagente 1. 21/12/2026. Tudo COMPROVADO (executado e observado por este agente), exceto onde indicado.

## Localização efetiva
`C:\Users\Ciano\ARKLAND-recovery-backups\BK-20261221-0130\sensitive-local-only` (pasta com 8 subpastas de hash, 8 `config.json`, 1 manifesto sem valores; 38 itens, 9 arquivos). Nenhum conteúdo foi impresso.

## Antes
- Dono: usuário atual (operador). Herança ativada: **todas** as entradas eram herdadas de `BK-20261221-0130` (ACE explícita: nenhuma).
- Contas: `NT AUTHORITY\SYSTEM` (F), `BUILTIN\Administrators` (F), usuário operador (F). Nenhum acesso para Users/Everyone/Authenticated Users.
- Observação: a falha da Fase 1 foi de sintaxe do `icacls`; o estado real já era restrito a 3 contas, mas com herança e Administrators.

## Preparação
- ACL original salva fora da pasta: `icacls <B5> /save ... /t /c` (exit 0), listagem legível, SDDL e dono salvos em `BK-20261221-0840-P11\private\acl_rollback\` (fora do repo).
- Sintaxe validada em pasta descartável em `%TEMP%` (removida): `/inheritance:r`, `/grant:r *<SID>:(OI)(CI)F *S-1-5-18:(OI)(CI)F`, propagação aos filhos, e rollback.
- Achado: `icacls /restore` com o arquivo salvo **falha sem elevação** (erro 1300, privilégio de restauração de dono). Rollback adotado e validado em pasta descartável: `icacls "<B5>" /reset /t /q` (devolve exatamente a ACL herdada; comparação idêntica). `/restore` fica como alternativa em prompt elevado.
- Princípio do menor privilégio: dono + SYSTEM; **Administrators removido** porque o operador é dono e o token atual não está elevado (grupo "somente negar"); Administrators pode retomar posse se necessário (rollback).

## Aplicado (somente em B5)
```
icacls "<B5>" /inheritance:r                      (exit 0)
icacls "<B5>" /grant:r "*<SID operador>:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F"   (exit 0)
```
Usados SIDs para independer do idioma do Windows.

## Depois (verificado)
| Verificação | Resultado |
|---|---|
| ACL da pasta B5 | apenas SYSTEM (F) e operador (F), ambas explícitas, herança desativada |
| ACL de todos os 38 itens | exatamente 2 ACE em cada (filhos herdam da nova pasta); 0 itens com outro número |
| Administrators/Users/Everyone | removidos / ausentes |
| Operador mantém acesso | listagem dos 38 nomes OK; cópia de um arquivo para temp com hash idêntico, depois removida |
| Hashes | SHA-256 e tamanho dos 9 arquivos **idênticos** antes/depois (`b5_hashes_before.tsv` == `after`) |
| Outras pastas | `BK-20261221-0130\bundle` mantém ACL herdada original (não tocada); pasta de usuário, volume e repo não alterados |
| Recuperação | possível: operador é dono; rollback `icacls /reset /t /q` documentado |

## Limitações
- Proteção contra outras contas locais comuns, não contra administrador que assuma posse ou contra o próprio operador/malware com seu token. Sem criptografia em repouso (BitLocker não verificado).
- Pastas irmãs de B1–B6 continuam herdadas (contêm histórico e logs; fora do escopo autorizado). O `private\` de `BK-20261221-0840-P11` recebeu a mesma ACL restrita (pasta criada nesta fase).
