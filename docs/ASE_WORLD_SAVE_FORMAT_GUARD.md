# Leitura segura dos saves do ASE

O primeiro `int16` little-endian do `.ark` indica a versão do formato. O
gerenciador reconhece versões 8 (antiga), 9 (padrão) e 11 (nova). Antes de
iniciar os modos PRIMITIVE e TEK, lê o mundo ativo `<mapa>.ark` no diretório
`AltSaveDirectoryName`. Para a versão 8 usa `-oldsaveformat`; para a versão
11 usa `-newsaveformat`; para a versão 9 mantém o modo padrão. O gerenciador
remove flags de save manuais conflitantes dos argumentos adicionais.

A preferência administrativa continua armazenada. Quando ela difere do
formato encontrado, a partida usa o formato de leitura do mundo e registra
"migração pendente" no log e na auditoria. Ela **não** converte automaticamente
o arquivo nem afirma que o primeiro `SaveWorld` já usará a preferência nova.
A versão do mundo, SHA-256, tamanho, horário, modo efetivo e preferência são
gravados em `ShooterGame/Saved/Config/ARKLAND/world_save_guard/`. Um cabeçalho
desconhecido, diretório errado ou mundo ausente quando há outros dados ARK
bloqueia a partida para evitar um mundo vazio.

Na produção do servidor 2 em 10/12/2026, `Ragnarok.ark` tinha versão 11 e
SHA-256 `C4247339C1D1EDB08EA29EE4FFD695AE3568B4E0A01F2C42340629B8F5833C45`.
Uma cópia de resgate foi guardada em
`E:\ARKLAND-Rescue\server-02-20261210-2148`, incluindo 134 arquivos de
save, configuração e logs. O teste com `-oldsaveformat` escreveu no log
"successfully started", mas RCON e A2S não responderam; por isso esse log
isolado não prova um mundo operacional. O `.ark` permaneceu idêntico ao backup.
Os inicializadores locais agora exigem marcador de carga do mundo e resposta
A2S antes de anunciar ONLINE; no TEK, o Fatal Error `LoadWorld` impede o
reinício automático em ciclo.

Não há conversão v11→v8 validada para o executável ASE 361.7. Antes de mudar
o formato do arquivo em produção, é necessário testar uma ferramenta ou
procedimento nativo com cópia isolada e comparar mundo, estruturas, dinos,
inventários, perfis, tribos e mods após dois reinícios. Não altere o primeiro
par de bytes manualmente; isso não converte o conteúdo binário. Não faça wipe
ou restauração automática. O rollback desta mudança de gerenciador consiste
em restaurar a versão anterior do código; os dados ARK não são tocados por
essa rotina.
