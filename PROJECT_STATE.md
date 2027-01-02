# Veyra 0.3.0-alpha

Branch `feat/windows-global-handoff` · [PR #1 em rascunho](https://github.com/darthackerarth/veyra/pull/1). Sem tag ou release na recuperação. Manter a versão já declarada no Cargo e no Android até a aceitação.

## Retomada

O workspace não continha checkout. A branch oficial estava em `2f08148`, à frente de main (`a91abe0`). A [CI anterior](https://github.com/darthackerarth/veyra/actions/runs/53183497645) falhou no primeiro handshake TLS no Windows com WinError 10053, antes do empacotamento. Não havia issues abertas separadas.

- `6e01e64` restaura modo bloqueante no socket aceito antes de aplicar prazos. O teste adia o ClientHello por 150 ms para expor a herança do modo não bloqueante do listener no Winsock.
- `5a41d73` mede 100 entregas de URL em loopback. Cada envio usa conexão nova. O segundo intervalo começa após autenticação na mesma amostra.
- `c3f657d` atualiza o envio rápido Android. Cada tentativa lê a lista atual de DNS-SD. O ID permanece igual. Até três esperas aleatórias de 150–299, 300–599 e 600–1199 ms entre tentativas de transporte. Falhas TLS e do protocolo não iniciam outro ciclo. O prazo de conexão se soma a essas esperas.

## Arquitetura e limites

O agente Tk da sessão do usuário controla o processo Rust por pipes. A identidade Windows usa DPAPI. O Android Kotlin usa Keystore, serviço em primeiro plano, DNS-SD e TLS 1.3 com pinagem. O protocolo continua na versão 1. O overlay é visível e opcional. A resolução exige uma sessão em reprodução com identificador utilizável. Use o compartilhamento do sistema quando faltar permissão ou mídia. O recibo de abertura indica aceite pelo sistema. Reprodução, pausa sincronizada, streaming progressivo e controle universal de toques não estão disponíveis.

## Continuidade

1. Leia AGENTS.md, confira git status, git branch -avv e gh pr checks 1. Compare o último commit de código com as execuções antes de repetir builds. Consulte [relatório](docs/TEST_REPORT.md) e [matriz](docs/COMPATIBILITY.md).
2. Siga a [aceitação física](docs/ACCEPTANCE_03.md) em rede privada. Registre versões, hashes e latências sem incluir convites, tokens ou URLs pessoais. Verifique especialmente mudança DHCP durante envio, reconexão após suspensão, revogação e recusa de abertura sem autorização.
3. Meça bateria e memória, valide os instaladores numa máquina limpa e documente compatibilidade por aplicativo. Mantenha Bluetooth suspenso e a publicação bloqueada até a revisão física.

## Estabilização da distribuição

- `7808d7f` corrigiu a assinatura que impedia a criação do menu. A auditoria posterior encontrou alertas no Pillow e no zeroconf. Pillow 13.0.0 ainda reportava CVE-2026-137940 sem versão corrigida na consulta.
- `7a43caa` substituiu pystray, Pillow e six por pywin32 312 com Shell_NotifyIcon, mantendo o ICO e os comandos. Zeroconf passou a 0.154.1. A lista de dependências de execução do desktop passou no pip-audit.
- `8d82603` separou o perfil do navegador da limpeza do teste. O [job Windows](https://github.com/darthackerarth/veyra/actions/runs/53243442686/job/164883817896) passou no Windows Server 2025. O emulador da mesma execução falhou ao procurar o switch por texto.
- `41be14a` adicionou um ID ao switch. A CI captura a primeira tela no emulador limpo antes de ampliar a área útil para localizar o controle. Nenhuma captura é feita pelo APK.

## Resultado consolidado

[CI 53244116915](https://github.com/darthackerarth/veyra/actions/runs/53244116915) aprovada em `41be14a` nos seis jobs de verificação. A publicação ficou bloqueada conforme previsto. O relatório registra [hashes e tempos](docs/TEST_REPORT.md#verified-build-41be14a). Os artefatos da CI expiram. Não foram validados Windows 11 físico, celular físico, Wi-Fi para Ethernet, DHCP, consumo ou reprodução por aplicativo. O próximo marco é a aceitação física, sem alterar a identidade visual.
