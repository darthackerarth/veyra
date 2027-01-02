# Instalação no Windows 11 x64

O Veyra executa na sessão do usuário. O instalador EXE é por usuário e pode registrar a inicialização no login. Elevação é usada somente quando o usuário autoriza a configuração do Firewall do Windows. O MSI, quando gerado, instala no diretório Program Files. As opções de execução no login e firewall do MSI ficam na interface após a instalação.

## Instalar e configurar

1. Abra o artefato Windows da [CI do pull request](https://github.com/darthackerarth/veyra/pull/1/checks), verifique os hashes em `veyra-windows.SHA256SUMS` e execute `Veyra-Setup-x64.exe`. Os instaladores alfa são unsigned. O SmartScreen pode exibir um aviso de reputação ou assinatura.
2. Marque as opções de inicialização e firewall somente se desejadas. O firewall autoriza TCP 49735 e UDP 5353 apenas no perfil privado, para endereços `LocalSubnet` e os executáveis do Veyra. Use o perfil privado em uma rede em que confia. A porta padrão está nas regras do instalador.
3. Abra o Veyra no menu Iniciar. Use **Novo código de pareamento** e transfira o convite completo ao celular em um canal privado. No Android, escolha o receptor descoberto ou informe o IP exibido em **Painel**. O código é de uso único e expira em dois minutos.
4. No Windows, selecione o telefone em **Dispositivos** e autorize a abertura automática para ele. Em **Configurações**, escolha links e/ou vídeos e clique em **Aplicar e reiniciar**. O navegador e o player padrão do Windows são usados. Vídeos com extensão e assinatura inicial compatíveis incluem MP4, M4V, MOV com `ftyp`, MKV e WebM.
5. Feche a janela. O ícone de bandeja mostra disponibilidade e dispositivos vistos recentemente. **Pausar ou retomar recebimento** para ou inicia o receptor. **Encerrar Veyra** fecha o agente e o receptor.

```powershell
Get-FileHash .\Veyra-Setup-x64.exe -Algorithm SHA256
Start-Process .\Veyra-Setup-x64.exe
# Quando o pacote MSI estiver disponível
msiexec.exe /i .\Veyra-x64.msi
```

Na versão portátil, extraia o ZIP completo em uma pasta e abra `Veyra.exe`. O Windows continua usando `%LOCALAPPDATA%\Veyra` para as preferências e identidade. O destino de mídia padrão é `%USERPROFILE%\Veyra`. Use um volume NTFS para o diretório de recebimento. Antes de mover a versão portátil, remova as integrações de firewall e inicialização ligadas ao caminho antigo.

## Rede e diagnóstico

- Confirme que o telefone no Wi-Fi e o Windows no Wi-Fi ou Ethernet se alcançam. Uma rede de convidados pode bloquear tráfego entre clientes mesmo quando o SSID coincide.
- **Painel** lista os endereços das placas físicas ativas. O publicador DNS-SD refaz o anúncio quando muda o endereço. Adaptadores detectados apenas como virtuais, como Hyper-V, VMware, VirtualBox ou VPN em software, ficam fora dos anúncios.
- Se multicast estiver bloqueado, use o IPv4 físico manualmente, por exemplo `192.168.1.42:49735`. Digite IPv6 entre colchetes. Em endereços link-local, informe o escopo de interface do telefone quando exigido pelo Android.
- Em redes privadas, verifique as regras `Veyra (LAN TCP)` e `Veyra (LAN mDNS)` no Firewall do Windows. Se escolher outra porta de escuta, as regras do instalador continuarão valendo para 49735.
- Após uma mudança de DHCP, o Android tenta o endereço do anúncio quando ele corresponde ao prefixo da identidade pareada. O pin completo ainda é verificado antes de autenticar. Se necessário, use **Atualizar endereço** após digitar o novo IP.
- A comunicação do Veyra é entre os dispositivos. O navegador aberto pelo Veyra pode precisar de internet para acessar um site remoto.

## Atualizar e desinstalar

Feche pela bandeja antes de atualizar ou desinstalar. Use o desinstalador registrado em **Aplicativos instalados**. O EXE pode autorizar a retirada das regras do firewall e apagar pareamentos, preferências e histórico. Para instalação MSI ou portátil, desmarque a inicialização e retire as regras em **Configurações** antes de remover os arquivos. Atualizações preservam o estado do usuário. Arquivos de mídia recebidos permanecem no diretório escolhido.
