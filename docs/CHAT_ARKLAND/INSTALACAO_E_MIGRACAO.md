# Chat Arkland — instalação e migração

## Limites desta release

O Chat Arkland permanece experimental até a homologação dentro do ARK e a
confirmação da comunicação com o Gateway Discord real. A publicação no
gerenciador não instala o plugin em servidores ativos. Não aplicar os arquivos
SQL nem iniciar o plugin em produção sem aprovação específica e plano de
rollback. Nenhuma migração ou alteração estrutural do banco foi executada nesta
atualização.

## Instalação pelo gerenciador

1. Selecione o servidor no gerenciador e abra **Plugins**.
2. Confira a versão/estado do ChatArkland e use a ação de instalação ou
   atualização.
3. A instalação coloca `ChatArkland.dll`, `PluginInfo.json` e `config.json` em
   `ShooterGame/Binaries/Win64/ArkApi/Plugins/ChatArkland`.
4. Atualizações substituem o binário e o manifesto, preservando o
   `config.json` já existente. Revise qualquer erro exibido antes de iniciar o
   servidor.
5. Faça backup dos arquivos e valide primeiro em uma instalação descartável.

O `config.json` empacotado não contém chave de API, identifica uma instância
vazia e mantém `ObserveOnly` habilitado. A chave interna é distribuída pelo
procedimento administrativo protegido; não a copie para repositórios, logs ou
configurações públicas.

## Banco central

O serviço precisa das tabelas descritas em `plugin/ChatArkland/migrations/`.
Esses arquivos são referências versionadas para revisão; não são executados
pelo gerenciador. O runtime valida o schema por metadados e leitura; não cria
tabelas, índices ou registros padrão durante inicialização ou requisições.
Preserve os dados e faça backup verificável antes de qualquer futura migração
aprovada.

O banco existente e os dados do site não foram alterados na preparação desta
release. Até a migração aprovada e a validação do backend, considere a ponte
indisponível; não interprete a presença da opção no gerenciador como prova de
conexão operacional.

## Bootstrap do runtime (release 1.12.54)

O backend passou a validar schema e registros obrigatórios somente por leitura. Ele não executa DDL nem insere valores padrão. O provisionamento deve ocorrer por migração revisada, manual e autorizada; esta release não executa nenhuma migração. Até o provisionamento e a validação do Gateway/Jogo, o chat permanece indisponível com resposta 503 explícita, sem afetar o chat nativo.
