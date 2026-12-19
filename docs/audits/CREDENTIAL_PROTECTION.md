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

Limitacoes: audit hooks nao cobrem codigo nativo/ctypes que escreve direto no SO, nem processos nao-Python lancados via
executaveis permitidos (`git`); `python -I` em processos fora do pytest nao e coberto; `sqlite3.connect` e tratado como escrita;
a guarda e protecao contra acidente, nao sandbox de seguranca contra codigo malicioso.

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
  (`WebApiKey`, `ApiKey`, `ServerKey`, `UiKey`, `CloudShareKey`) VAZIOS no conteudo rastreado; `--all` nao acusou segredo fora de
  arquivos de teste. Achados remanescentes de `--all` sao fixtures de teste com formato de webhook/URL ficticios (revisar/
  adicionar placeholder). `node_modules/` esta rastreado (3000+ arquivos) - fora do escopo.
* Historico: `git log --all -S'nvapi-'` -> 9 commits mencionam o prefixo; `-G'nvapi-[A-Za-z0-9_-]{30,}'` -> 0 commits com token longo;
  chaves privadas OpenSSH -> 0 commits. Configs de plugin: 29 commits tiveram valor literal (>=8 chars) em campos
  `*Key/Password` (NAO classificado como segredo real; requer revisao do operador).

## 4. Exige autorizacao do operador (nao feito)

* Rotacao de qualquer chave/token que tenha existido em historico ou fora do cofre.
* Limpeza/reescrita de historico (filter-repo/BFG), force-push.
* `git rm --cached` dos configs operacionais e separacao template (`config.json.example`) x config local;
  mitigacao local opcional manual: `git update-index --skip-worktree <arquivo>`.
* Instalar/ativar o hook em checkouts de producao/CI; adicionar etapa de CI com `check_secrets.py --all`.
* Qualquer acesso a `%APPDATA%\ARKLAND-ServerManager\cloud_credentials.json` real.
