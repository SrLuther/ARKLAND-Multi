# Protecao de credenciais e isolamento de testes (Fase 1)

Este documento NAO contem valores de segredos. Achados sao citados apenas como `arquivo:linha:tipo`.

## 1. Isolamento central de testes

Problema: testes gravavam/zeravam dados reais (ex.: `save_ai_keys("","")` em
`%APPDATA%\ARKLAND-ServerManager\cloud_credentials.json`; `asm_last_pids.json`; tentativas em `D:\backups`).

Implementacao (`ark_test_isolation/`, ativada por `pytest.ini` -> `addopts = -p ark_test_isolation.plugin`):

* `plugin.py` roda em `pytest_load_initial_conftests` (tryfirst), ANTES de qualquer conftest/import do projeto:
  cria sandbox exclusivo, redefine APPDATA, LOCALAPPDATA, USERPROFILE, HOME, HOMEDRIVE/PATH, TEMP/TMP/TMPDIR,
  PROGRAMDATA, XDG_*, remove variaveis de credenciais/servicos (NVIDIA/OPENAI/DISCORD/MYSQL/ARK*/SSH_*/AWS_*/GIT_*...),
  limpa `tempfile.tempdir`, desliga bytecode, exporta `ARKLAND_TEST_SANDBOX` (+token/owner/cfg) e verifica que
  `Path.home()`, `expanduser`, `gettempdir`, `APPDATA` resolvem dentro do sandbox.
* `guard.py` (`sys.addaudithook`): escrita/criacao/remocao/rename/mkdir/shutil/sqlite so sob o sandbox e o `--basetemp`
  (mais `*.pyc` em `__pycache__` do repo); leitura bloqueada em caminhos reais proibidos (resolvidos ANTES do env ser trocado:
  `%APPDATA%\ARKLAND*`, `~/.ssh`, `~/.aws`, `D:\ARKLAND*` ...); rede nao-loopback e DNS externo bloqueados; portas 3306/3307
  bloqueadas em qualquer host; `os.system`, `os.startfile`, escrita no registro bloqueados; subprocessos so para
  `python`, `git` (sem comandos de rede; escrita so em dir autorizado) e utilitarios de leitura. `ssh/scp/sc/net/taskkill/
  schtasks/powershell/cmd/mysql*/msbuild/cl/...` sao bloqueados (testes nao disparam builds C++).
* Subprocessos: o env aponta `PYTHONPATH` para `<sandbox>/_site` com `sitecustomize.py` que reinstala a guarda no filho
  (falha ao instalar => `os._exit(97)`). `python -I/-E/-S` e `env=` explicito sem o sandbox sao bloqueados.
* Violacoes sao registradas em memoria: mesmo se o teste engolir a excecao, a sessao termina com exit 1.
* Fail-closed: sandbox nao criado, env nao aplicado, auto-teste da guarda falhou, variavel herdada sem token valido,
  ou plugin ausente (`-o addopts=`; segunda barreira em `tests/conftest.py` e `plugin/arkshop_web/tests/conftest.py`
  via `require_active()`) => sessao aborta (exit != 0, mensagem `ARKLAND-ISOLAMENTO`).
* Excecoes por teste: marcadores `allow_network` / `allow_mysql` (registrados; NAO usados em nenhum teste).
* Uso: `python -m pytest` na raiz (a raiz precisa estar no `sys.path`; `pytest` puro pode nao achar o plugin => erro, nunca
  execucao sem isolamento). xdist: workers herdam o env/sandbox (suporte implementado, nao testado: xdist nao instalado).
* Reverter: remover `-p ark_test_isolation.plugin` do `addopts` e as 2 chamadas `require_active()` nos conftest.

Revisao adversarial (Subagente 2, 21/12/2026) - vias de escape encontradas e FECHADAS (cada uma com teste em
`tests/isolation/test_isolation_escapes.py`): `shutil.copy2` no Windows (so emite `_winapi.CopyFile2`), `_winapi.CreateFile`,
`_winapi.CreateJunction`, ctypes/Win32 nomeado (`CreateFileW`, `CopyFileW`, `ShellExecuteW`, `TerminateProcess`... via `ctypes.dlsym`),
`os.kill`/`TerminateProcess` de processo que nao e descendente do teste, `sqlite ATTACH DATABASE`, loop `asyncio` Proactor
(`ConnectEx` nao emite `socket.connect`), `sort /O`, `git diff --output`, `git -c core.fsmonitor=...`, `git config --file`,
`git branch/worktree` mutantes fora do sandbox, python embutido com `._pth` (ignora PYTHONPATH e fugiria da guarda),
leitura de caminho real proibido via junction/8.3 (agora tambem compara o `realpath`). Tambem corrigidos: `-C <dir>` era
confundido com subcomando do git; `ARKLAND_TEST_KEEP_SANDBOX` era apagada pelo proprio scrub `^ARK`; auto-teste da guarda em
sessao pytest aninhada; mensagens de violacao agora trazem o nodeid do teste.

Limitacoes que PERSISTEM (protecao contra acidente, NAO sandbox de seguranca): codigo nativo que chama syscalls sem passar por
`ctypes.dlsym` nomeado (ordinais, ponteiros previamente resolvidos, extensoes C como `psutil.Process.kill`); `os.listdir`/`stat`
de diretorios reais nao sao bloqueados (so leitura de conteudo); `git` e `python` permitidos executam codigo arbitrario dentro
do que a guarda deles permite; `pytest --noconftest -o addopts=` (ou `-p no:ark_test_isolation.plugin` junto de `--noconftest`)
remove plugin E segunda barreira: a sessao roda SEM isolamento (reportar como risco; mitigacao: sempre usar o runner oficial e
variaveis de ambiente redirecionadas); `_winapi.CreateProcess` direto so e aceito vindo de `subprocess`/`multiprocessing`;
volumes sem nomes 8.3 nao exercitam a via 8.3.

## 2. Protecao de credenciais no versionamento

* `scripts/check_secrets.py` (`--staged` padrao, `--all`, `--repo`, `--fail-on-tracked-ignored`): detecta chaves
  `nvapi-`, `sk-`, tokens/webhooks Discord, GitHub/AWS/Google/Slack, blocos de chave privada, connection strings com senha,
  `ApiKey/WebApiKey/Password/Secret/Token/...` com valor nao-placeholder. Caminhos PROTEGIDOS (`*/bin/config.json`,
  `*/configs/config.json`, `cloud_credentials*.json`, `.env*`, chaves `*.pem/id_rsa*`...) exigem conteudo TEMPLATE.
  Allowlist de placeholders (`FAKE-`, `CHANGE_ME`, `<...>`, vazio, `chave`, ...) no proprio script. Saida: `arquivo:linha:tipo [digest4]`,
  nunca o valor. Erro => exit 2 (fail-closed); achados => exit 1. Em `--staged` so linhas adicionadas sao avaliadas
  (arquivos protegidos: conteudo inteiro).
* `.githooks/pre-commit` chama o script em `--staged`. O hook local NAO substitui CI.
  Ativacao (a cargo do agente de hooks/operador): `git config core.hooksPath .githooks`; em Unix/Git Bash,
  `git update-index --chmod=+x .githooks/pre-commit`. Opcional `ARKLAND_PYTHON=<python>`.
* `.gitignore` nao protege arquivos ja rastreados: `git ls-files -ci --exclude-standard` e reportado como
  `ALERTA tracked-but-ignored` (ex.: `plugin/CustomShop/bin/config.json`, `plugin/CustomDinoDeliver/{bin,configs}/config.json`,
  `plugin/ChatArkland/bin/config.json`). Nada foi desrastreado nem o historico alterado.
* `.gitignore`: apenas acrescimos (sessoes de agentes, `cloud_credentials*.json`, backups de config, `.env.*`, chaves).

## 3. Estado encontrado (somente leitura, sem valores)

* Indice atual: configs rastreados de plugins (`plugin/*/bin/config.json`, `plugin/*/configs/config.json`) tem campos de segredo
  (`WebApiKey`, `ApiKey`, `ServerKey`, `UiKey`, `CloudShareKey`) VAZIOS no conteudo rastreado; `--all` (revalidado em 21/12) so acusa
  arquivos de teste/fixtures e `docs/config.json:969` (ver 3b). Achados remanescentes de `--all` sao fixtures de teste com formato de webhook/URL ficticios (revisar/
  adicionar placeholder). `node_modules/` esta rastreado (3000+ arquivos) - fora do escopo.
* Historico: `git log --all -S'nvapi-'` -> 9 commits mencionam o prefixo; `-G'nvapi-[A-Za-z0-9_-]{30,}'` -> 0 commits com token longo;
  chaves privadas OpenSSH -> 0 commits. Configs de plugin: 29 commits tiveram valor literal (>=8 chars) em campos
  `*Key/Password` (NAO classificado como segredo real; requer revisao do operador).

## 3b. Protecao REAL x apenas documentacao (secao 10 do prompt)

| Item | Natureza | Observacao |
|---|---|---|
| `.githooks/pre-commit` + `scripts/check_secrets.py --staged` | Protecao real LOCAL, mas so ativa com `git config core.hooksPath .githooks` (config local, nao versionada) e pode ser pulada com `--no-verify` | Provado em repo descartavel (cenario 9): credencial ficticia bloqueada (exit != 0), placeholder `FAKE-NOT-A-SECRET-0001` aceito, nvapi bloqueado. NAO protege contra clone sem hook configurado |
| Qualquer `config.json` agora e "protegido" no scanner (antes so `*/bin|configs|config/config.json`) | Protecao real (no hook) | `docs/config.json` passou a ser acusado (`protected-nonplaceholder`, linha 969): campo `WebApiKey` tem 31 letras minusculas, nao placeholder reconhecido. NAO foi classificado como segredo real; requer revisao do operador |
| `.gitignore` | Apenas prevencao de NOVOS `git add`; NAO protege rastreados | 12 arquivos fora de `node_modules` estao rastreados e casam o ignore (configs `ChatArkland/bin`, `CustomDinoDeliver/{bin,configs}`, `CustomShop/bin` e binarios/instaladores). `plugin/Moderation/bin/config.json` NAO e rastreado (apenas `plugin/Moderation/configs/config.json`) |
| Alerta `tracked-but-ignored` do scanner | Informativo (exit 0) salvo `--fail-on-tracked-ignored` | Recomendado ligar essa flag no CI da Fase 2 |
| Isolamento de testes (`ark_test_isolation`) | Protecao real (runtime) contra os testes tocarem `cloud_credentials.json` real (WEB-09) | Ver `docs/audits/phase01_evidence/isolation/` |
| Separacao template x operacional | So proposta | Sem `*.example` criado: exigiria copiar/limpar configs de plugin (fora do meu escopo de arquivos). Proposta: `config.json.example` com campos sensiveis vazios por plugin + `git rm --cached` dos operacionais (requer autorizacao) |
| Sanitizacao de logs | Ja existe `src/diagnostics/redact.py` (usada no coletor de diagnostico, com testes `test_diag_collector`); `check_secrets` nunca imprime valores | Nao auditado nesta etapa o conjunto de logs dos plugins C++ |
| Segredos ja no historico / rotacao | NAO feito (proibido na Fase 1) | ver secao 4 |

## 4. Exige autorizacao do operador (nao feito)

* Rotacao de qualquer chave/token que tenha existido em historico ou fora do cofre.
* Limpeza/reescrita de historico (filter-repo/BFG), force-push.
* `git rm --cached` dos configs operacionais e separacao template (`config.json.example`) x config local;
  mitigacao local opcional manual: `git update-index --skip-worktree <arquivo>`.
* Instalar/ativar o hook em checkouts de producao/CI; adicionar etapa de CI com `check_secrets.py --all`.
* Qualquer acesso a `%APPDATA%\ARKLAND-ServerManager\cloud_credentials.json` real.
