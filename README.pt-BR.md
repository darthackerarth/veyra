# Veyra

**Swipe. Send. Continue.**

[GitHub · darthackerarth/veyra](https://github.com/darthackerarth/veyra)

O Veyra envia links e arquivos do Android ao Windows ou Linux pela rede local. Depois de parear, use o compartilhamento do Android ou o controle flutuante opcional. Gestos externos dependem de uma sessão de mídia compatível. O aceite da abertura não comprova reprodução.

[English](README.md) · [Arquitetura](docs/ARCHITECTURE.md) · [Protocolo](docs/PROTOCOL.md) · [Resultados de testes](docs/TEST_REPORT.md) · [Roadmap](ROADMAP.md)

## Veyra 0.3 alpha

A atualização está em validação no [PR de Windows e envio por gestos](https://github.com/darthackerarth/veyra/pull/1). Consulte a [instalação Windows](docs/WINDOWS_INSTALLATION.md), a [matriz de apps](docs/COMPATIBILITY.md) e o [roteiro de aceitação](docs/ACCEPTANCE_03.md).

## Estado da versão

Consulte o [estado das compilações e validações](PROJECT_STATE.md). Os passos abaixo cobrem Linux. Para Windows 11, siga o [guia Windows](docs/WINDOWS_INSTALLATION.md).

## Primeiro envio

1. [Instale o pacote .deb ou compile no Linux](docs/LINUX_INSTALLATION.md). Abra **Veyra** como usuário normal.
2. [Instale o APK Android de depuração ou compile pelo código-fonte](docs/ANDROID_INSTALLATION.md). Conecte o celular e o computador à mesma rede.
3. No computador, clique em **Novo código de pareamento**. No celular, selecione o dispositivo descoberto ou digite seu IP local, cole o convite completo e toque em **Parear**. Transfira o convite por um canal privado em até dois minutos.
4. No navegador do celular, use **Compartilhar → Veyra** e toque em **Enviar**. Para enviar um vídeo local, use **Escolher arquivo** ou compartilhe pelo gerenciador de arquivos.
5. No computador, selecione o item em **Atividade**. Os links usam o navegador padrão. Para abrir um vídeo ou áudio recebido, instale o mpv e confirme em **Abrir selecionado**.

Para enviar por gesto, selecione o dispositivo, associe uma direção, toque duas vezes na área do gesto e deslize em até três segundos. Ajuste a distância mínima no controle deslizante. Configure a abertura automática de links, a pasta de recebimento e os limites de tamanho no desktop.

## Guias

- [Kali Linux e instalação](docs/LINUX_INSTALLATION.md)
- [Android](docs/ANDROID_INSTALLATION.md)
- [Windows](docs/WINDOWS_INSTALLATION.md), [macOS](docs/MACOS_INSTALLATION.md) e [iOS](docs/IOS_INSTALLATION.md)
- [Desenvolvimento e verificação](docs/DEVELOPMENT.md)
- [Diagnóstico de problemas](docs/TROUBLESHOOTING.md)
- [Modelo de ameaças](docs/THREAT_MODEL.md) e [divulgação responsável](SECURITY.md)

Autor · Arthur Moreira da Silva (`darthackerarth`)

Licença · [MIT](LICENSE)
