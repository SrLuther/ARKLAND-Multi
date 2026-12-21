# Preservação complementar da worktree 02 (Fase 1.1)

Responsável: Subagente 1. Data: 21/12/2026. Classificação das afirmações: COMPROVADO = observado por este agente.

## 1. Situação encontrada
- Worktree 02 = sandbox `release/1.12.7` (HEAD `8933716c`) em `%TEMP%\vscode-agent-codex-sandbox-LosFVB\arkland-release-1.12.7`. **Ainda existe** (COMPROVADO, diretório e `.git` presentes; HEAD lido com `rev-parse`; **nenhum `git add`/`git status` foi executado nela**).
- A lista de 38.390 não rastreados do backup B3 (`untracked_list.txt`): **38.390 de 38.390 arquivos existem** no disco (COMPROVADO por `stat`), 1.255.009.459 bytes.
- Última modificação do sandbox: 2026-11-29 (diretório); HEAD de 2026-11-13. Nenhuma atividade recente observada.

## 2. O que são os arquivos
Todos os 38.390 estão sob `.python-full/` — **um Python 3.12 portátil** (stdlib, DLLs, tcl e `site-packages` com ~35,6 mil arquivos: pip, pytest, PyInstaller, aiohttp, paramiko, etc.). Não há código-fonte do ARKLAND entre os não rastreados. Relevância técnica: **baixa para o código**, útil como registro reproduzível do ambiente do sandbox (versões em `*.dist-info`). `.python-full/` consta no `.gitignore` do projeto atual.

| Categoria | Arquivos | Bytes |
|---|---:|---:|
| python-site-packages | 35636 | 1108821698 |
| python-tcl | 1265 | 7074289 |
| python-Lib | 1119 | 29833153 |
| python-include | 215 | 1258846 |
| python-DLLs | 71 | 76166624 |
| python-Scripts | 38 | 4009216 |
| python-libs | 34 | 727968 |
| python-root | 11 | 27111006 |
| python-share | 1 | 6659 |

Comparação com o Python 3.12.9 instalado no sistema (arquivos fora de `site-packages`): igual=938, diferente=1693, ausente no sistema=123 (COMPROVADO por SHA-256). "Diferente" não indica adulteração: versões/build distintos do Python 3.12.x são esperadas e NÃO foram investigadas.

## 3. Preservação (sem `git add`)
Método: leitura direta do sistema de arquivos + compactação ZIP (deflate), com SHA-256 e tamanho de cada arquivo registrados durante a leitura.
Destino (fora do repo): `C:\Users\Ciano\ARKLAND-recovery-backups\BK-20261221-0840-P11\worktree02\`.

| Artefato | Tamanho (bytes) | SHA-256 |
|---|---:|---|
| `untracked_nonsensitive.zip` | 369884871 | `6a6316994f80a804ea4ebe1c5e5ff6647cf42485fbb827cc87aa4ec0ae5dbc36` |
| `manifest_worktree02_untracked.tsv` | 9074121 | `16445fe3d190554329cb2056ef1a86f9bfc4527eb8b63b322b7d60facca083b0` |
| `private/untracked_flagged_sensitive.zip` | 569061 | `7e67399a2203e4968b0891623319fed467763e859552de2c4593db28a74f7e1a` |

- `untracked_nonsensitive.zip`: 38.367 arquivos. `private/untracked_flagged_sensitive.zip`: **23 arquivos** marcados por padrão de conteúdo ou nome (cabeçalhos PEM e palavras-chave em bibliotecas, p.ex. cryptography, paramiko, certifi, PyInstaller); marcados por cautela, **provavelmente falsos positivos de código de biblioteca** (nenhum valor foi exibido ou conferido). Mantidos separados em `private\`.
- Manifesto por arquivo (caminho relativo, tamanho, SHA-256, categoria, método, destino, sensibilidade, nº de padrões, comparação com o Python do sistema): `manifest_worktree02_untracked.tsv` (38.390 linhas; fora do repo por volume).
- Sensibilidade: 23 "sim ou indeterminado (padrão/nome)"; 38.367 "não detectado" (varredura de padrões em texto <= 8 MiB; binários não analisados por conteúdo = limitação).

## 4. Validação da recuperação (COMPROVADO)
Ambos os ZIPs foram extraídos em pasta temporária isolada (`%TEMP%\p11_restore_*`, removida depois); `zipfile.testzip()` = sem erros; os **38.390 arquivos** extraídos tiveram tamanho e SHA-256 comparados com o manifesto: **0 divergências**.

## 5. Limitações e pendências
- Os arquivos **rastreados** alterados (2.899) continuam preservados apenas como patch em B3 (`02-...tracked.patch`, 606 MB); **o patch não foi aplicado/restaurado** nesta fase (NÃO VERIFICADO).
- Arquivos ignorados pelo `.gitignore` do sandbox (não listados como "não rastreados") não foram inventariados.
- O sandbox continua em `%TEMP%` e pode ser limpo pelo VS Code/agente; nada foi excluído por este agente.
- Ausência de arquivos: nenhuma (0 ausentes).
