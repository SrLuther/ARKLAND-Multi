# Versão 1.12.43

Data do pacote: 28/11/2026. Lançamento autorizado pelo administrador nesta sessão; a publicação do instalador não substitui a aplicação nos serviços de produção.

## Validação do lançamento

- 129 testes Python e três subtestes aprovados: versões e gate dos plugins, reconexão TEK, persistência do instalador, preferência de inicialização, sincronização de direitos, transporte/chat e auditoria do save.
- Sintaxe dos módulos Python e do painel JavaScript de StructureLimits conferida.
- Testes C++ do núcleo de StructureLimits aprovados com o SDK ASE local.
- Chat Arkland recompilado com testes C++ aprovados. Executável do gerenciador inspecionado pelo leitor CArchive do PyInstaller: versões ChatArkland 0.1.3 e StructureLimits 0.9.10-dev conferidas, hashes das DLLs embutidas iguais aos arquivos recém-compilados e módulos do painel de plugins/menu de inicialização presentes.
- WebStore inspecionada no CArchive/PYZ: controles StructureLimits, contrato do chat, parser `arkparser` e os dois assets do painel presentes no executável.
- Corrigida uma referência local indevida a `messagebox` que impedia a confirmação de salvamento das configurações globais TEK.
- Corrigida a interrupção do script de release por avisos de fim de linha do Git. O teste de preferência de inicialização isola a migração independente de backups.
- As falhas de entrega da loja/DinoLab foram diagnosticadas separadamente; este lançamento não afirma corrigi-las.
- Conferência adicional de status: 65 testes aprovados e cinco falhas preexistentes. Quatro esperam o formato antigo do painel Discord com contagem por linha; uma esgota o relógio simulado do teste de retenção Steam. Código e testes desses dois módulos são idênticos aos da 1.12.42. Os testes do mapeamento de estados e da reconexão dos processos passaram; as cinco falhas não foram ocultadas nem alteradas para liberar o pacote.

## Conteúdo

- Gerenciador e Web Store 1.12.43, acompanhados do atualizador.
- Botões de instalação do Chat Arkland e StructureLimits com seleção do mapa, conferência do processo real, backup e preservação da configuração.
- Reconciliação periódica de mapas TEK iniciados externamente, corrigindo o estado enviado ao site e Discord.
- Início manual com console oculto e uso desse modo na inicialização automática junto com o aplicativo.
- Chat Arkland 0.1.3, com `/licencas`, fonte ampliada e correção do fallback para o apelido Steam.
- StructureLimits 0.9.10-dev experimental, incluindo painel, recarga de configuração com jogadores conectados, consulta por tribo, nomes legíveis, controle de notificações e licença temporária de teste.
- [Guia de manutenção dos plugins](GUIA_RECARGA_PLUGINS_SEM_REINICIAR_MAPA.md), também incluído no instalador.

As notas públicas da versão são mantidas em [src/version.py](../src/version.py), [CHANGELOG.md](../CHANGELOG.md) e [version.json](../version.json).

## Instalação e persistência

O instalador atualiza os executáveis do aplicativo. A instalação das DLLs nos mapas segue os controles do gerenciador e não ativa silenciosamente plugins ausentes. Configurações existentes do Chat Arkland e StructureLimits são preservadas; modelos novos não contêm credenciais reais. StructureLimits novo permanece desativado e o Chat Arkland novo começa em observação.

Atualizar o gerenciador pode interromper brevemente seus serviços Web Store/MariaDB. Planeje essa aplicação depois de salvar alterações abertas. A troca de DLL de um mapa segue o guia específico; a recarga de configuração do StructureLimits é uma operação separada e funciona com jogadores conectados.

## Homologação do StructureLimits

A entrega do aplicativo mantém esse componente identificado como experimental. A instalação não ativa fiscalização geral nem compra de licença comercial.

No 05, foram conferidos inventário, atribuição à tribo, retenção do item após o veto e uso de duas vagas extras reais sobre LEG 5, atingindo sete AutoCrafters. Permanecem pendentes de confirmação humana nesta preparação:

- Veto do oitavo enquanto a licença extra estiver ativa, com confirmação de item preservado.
- Retirada/expiração da licença e recusa de novas colocações acima do primário, preservando estruturas existentes.
- LPE global e fiscalização das demais classes de estruturas.
- Conferência visual da fonte ampliada após aplicar o Chat Arkland 0.1.3 no mapa.
- Conferência dos controles e do status com o gerenciador atualizado em produção.

## Arquivos para o lançamento

O instalador esperado é `installer/ARKLAND-Multi-Setup-v1.12.43.exe`. Os executáveis usados no pacote ficam em `dist/ARKLAND-ServerManager.exe`, `dist/ARKLAND-WebStore.exe` e `dist/ARKLAND-Updater.exe`.

O manifesto de preparação e os SHA-256 são gerados na pasta `installer`. Eles vinculam os arquivos efetivamente compilados à versão e às verificações de empacotamento; não substituem a homologação humana acima.

## Fluxo de preparação e publicação

Para repetir a preparação pelo fluxo do projeto:

```powershell
.\_release.ps1 -Version "1.12.43" -PrepareOnly
```

Esse modo atualiza metadados, executa as verificações de versão, compila o pacote e encerra antes de commit, push ou publicação.

Quando o lançamento estiver autorizado, o fluxo padrão é:

```powershell
.\_release.ps1 -Version "1.12.43"
```

Esse segundo comando faz commit e push para `main`, cria a release pública e envia o instalador. Não é um comando de prévia. O script exige versões e changelogs coerentes dos oito plugins, compilação concluída, instalador novo e tamanho dentro dos limites definidos no projeto.
