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
