# Aceitação física do Veyra 0.3 alpha

Registre o commit, SHA-256 dos artefatos, build do Windows 11, modelo e versão do Android, tipo de interface do PC e resultado de cada linha. Faça a primeira rodada com Android por Wi-Fi e Windows por Ethernet, em rede privada. Faça outra com Windows no Wi-Fi. Use Bluetooth desligado nos dois aparelhos. Os testes físicos desta lista estão pendentes.

| # | Teste | Procedimento e evidência esperada |
| --- | --- | --- |
| 1 | URL | Use **Compartilhar → Veyra**, envie uma página HTTP(S) e veja a confirmação de entrega no Android. |
| 2 | Arquivo de vídeo | Compartilhe um MP4 e compare SHA-256 de origem e destino. Repita com Wi-Fi interrompido durante um arquivo grande. |
| 3 | Janela fechada | Feche com X e repita o envio. Confirme o receptor ativo e o histórico ao reabrir pela bandeja. |
| 4 | Pós-login | Autorize a inicialização, encerre a sessão e faça login novamente. Confirme ícone e recebimento antes de abrir a janela principal. |
| 5 | Android sem tela principal | Ative o envio rápido, saia com Home e depois remova a Activity de recentes. Confirme o serviço e a notificação. Teste separadamente uma reinicialização autorizada. |
| 6 | Reconexão | Desconecte a rede dos dois lados em momentos diferentes e mude o IP do PC via DHCP. Meça redescoberta e envie novamente sem cadastrar o endereço quando houver mDNS. Teste entrada manual com multicast indisponível. |
| 7 | Persistência do pareamento | Reinicie ambos e confirme que um envio autenticado ainda funciona. Revogue o telefone no PC e confirme a recusa no próximo envio. |
| 8 | Abertura | Teste com permissão desligada, ligada para o telefone e desligada para um segundo telefone. Verifique o navegador e o player padrão. Compare entrega com aceite de abertura. |
| 9 | Ativação externa | Em cada app da matriz, tente o controle flutuante com uma sessão em reprodução. Registre app/versão, identificador publicado, resultado e sucesso do compartilhamento alternativo. |
| 10 | Direções | Associe dois computadores a direções diferentes. Faça o gesto nas duas direções, tente uma direção sem associação e deixe o prazo expirar. |
| 11 | Gestos nativos | Confira o duplo toque de navegação do YouTube, os toques do Instagram e controles dos players fora da área do Veyra. Teste em retrato e paisagem. |
| 12 | Sem Bluetooth | Execute pareamento e envios com Bluetooth desligado. |
| 13 | Identidade visual | Verifique logo, painéis, contraste, indicação roxa discreta e ausência de janela principal no envio rápido. |
| 14 | Instaladores | Faça instalação limpa, atualização e desinstalação EXE e MSI separadamente. Teste autorização de firewall, perfil público, preservação de estado e remoção dos atalhos. |
| 15 | APK | Instale pelo APK da CI, confirme permissões, NotificationListener, Tile, envio por compartilhamento e execução em segundo plano. |

## Medições

Faça pelo menos 20 repetições em conexão ativa e 20 após religar a interface. Registre mediana e p95 para gesto → indicador, swipe → confirmação de URL, swipe → aceite de abertura, swipe → primeiro bloco de arquivo e rede restaurada → autenticação. Registre a configuração da rede e o tamanho do vídeo. Compare com as metas de 150 ms, 300 ms, 1 s, 1 s e 2 s, respectivamente. A CI mede loopback separadamente. A confirmação de reprodução requer observação do player.

## Instalação do APK e do DEB

```sh
adb install -r veyra-0.3.0-alpha-debug.apk
sudo apt install ./veyra_0.3.0~alpha_amd64.deb
```

No Android, pareie por convite antes de habilitar **Envio rápido**. Autorize notificações, acesso às sessões e a sobreposição, e ative **Mostrar controle flutuante**. Abra uma mídia em reprodução, toque duas vezes na área flutuante e deslize a partir do indicador. O controle de toque simples e o botão dos Ajustes rápidos são alternativas configuráveis. O app oferece uma janela de dois a seis segundos com padrão de três. Com um só computador, qualquer direção funciona. Com vários, configure uma direção para cada um em **Gestos**.

O APK debug usa a chave de teste gerada pelo ambiente de build. Uma compilação assinada com outra chave pode impedir atualização por cima de uma instalação existente. Confira a origem e o hash antes de instalar. O AAB unsigned é um artefato de build.

## Consumo e latência

Em aparelho de teste, compare períodos iguais de 30 minutos com envio rápido desligado, ligado em repouso e com envios repetidos. Mantenha brilho, rede e alimentação constantes. Antes e depois de cada período salve localmente os resultados de `adb shell dumpsys meminfo org.veyraapp` e `adb shell dumpsys batterystats org.veyraapp`. Registre PSS e diferenças de consumo estimado, inclusive o estado de carga. No Windows use `Get-Process Veyra,veyra-daemon | Select-Object Name,WorkingSet64,CPU`. Repita após bloquear e desbloquear o celular. Não confunda estimativa do Android com medição elétrica.

Para cada rede, registre 100 envios de URL pública e separe o instante do gesto, indicação visual, recibo de entrega, aceite de abertura e primeiro quadro reproduzido quando observável. Use uma única base de tempo, por exemplo filmagem dos dois aparelhos com conteúdo de teste. Conte falhas e calcule percentis apenas para amostras válidas, informando o total.
