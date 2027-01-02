# Compatibilidade do Veyra 0.3 alpha

O APK declara Android 10 a partir da API 29 e usa target API 35. **Toque duplo e deslize na área do Veyra** funciona pelo mecanismo de overlay autorizado onde o Android e a janela de origem permitem a sobreposição. Um aplicativo de origem é elegível para gesto externo somente quando uma sessão em reprodução publica uma URL utilizável ou uma URI de vídeo para a qual o Veyra já tem permissão. A matriz descreve os caminhos implementados. Confirmação por aplicativo e versão depende de teste físico.

| Origem | Ativação externa nas APIs 29–35 | Alternativa |
| --- | --- | --- |
| YouTube | Condicional a uma URL publicada pela sessão. Links `youtube.com/watch` e `youtu.be` reconhecidos podem receber a posição publicada. Toque no vídeo continua sob controle do YouTube. | Compartilhar o link. |
| Chrome, Firefox, Brave, Edge | Condicional a uma URL publicada pela sessão do navegador. Metadados com título e arte apenas são insuficientes. | Compartilhar a página. Para reprodução interna, o site precisa aceitar o link. |
| VLC e players locais | Condicional a uma URL HTTP(S) publicada ou URI de vídeo concedida ao Veyra. Um caminho privado ou título é insuficiente. | Compartilhar vídeo por `content://` ou usar o seletor de arquivos. |
| Google Fotos | Condicional aos mesmos metadados e permissões. A presença de um vídeo em reprodução não concede leitura. | Compartilhar arquivo ou link disponibilizado pelo aplicativo. |
| Instagram e TikTok | Sem integração específica. Usam a área flutuante somente se expuserem um identificador utilizável por sessão. | Usar o compartilhamento nativo ou copiar um link oferecido pelo aplicativo. |
| Twitch e Vimeo | Sem validação física. A sessão precisa publicar uma URL utilizável. | Compartilhar o link público. |
| Spotify e streaming protegido | Sem integração de reprodução ou transferência de DRM. | Compartilhar link público. O destino pode exigir login. |
| Vídeo HTML5 | Depende da sessão publicada pelo navegador e pelo site. | Compartilhar a página. |
| Outras origens elegíveis | Sessão publicada com identificador transferível e autorização de leitura quando necessário. | Compartilhar uma URL ou arquivo concedido. |
| DRM, somente título, URI privada, janelas que ocultam overlays | Fluxo externo indisponível para o conteúdo. | Link ou arquivo explicitamente compartilhável, se a origem o oferecer. |

## Comportamento por Android

| Android | APIs e limites relevantes |
| --- | --- |
| 10–11, API 29–30 | Serviço em primeiro plano, overlay autorizado, Tile, NSD e MediaSession via acesso às notificações. NSD usa a resolução legada. |
| 12/12L, API 31–32 | Restrições a partir do segundo plano. Inicie na tela do Veyra ou pela retomada autorizada após boot. A área flutuante recebe apenas os próprios toques. |
| 13, API 33 | Notificações exigem autorização. Acesso às notificações de um APK instalado manualmente pode exigir liberar a configuração restrita na tela de informações do app. |
| 14, API 34 | Serviço declara `connectedDevice`. Tile usa `PendingIntent` e o NSD pode oferecer múltiplos endereços. Apps podem ocultar overlays. |
| 15, API 35 | Mantém `connectedDevice` e início opt-in pelo app ou após boot, conforme política do sistema. O fluxo depende da autorização de overlay para ativação e deslize externos. |
| 16–17, API 36–37 | Validar em aparelhos antes de declarar suporte. A mudança do target para API 37 exige tratar a permissão de rede local ou adotar a seleção mediada pelo Android. |

O motor usa `MotionEvent` e `GestureDetector` apenas na janela criada pelo Veyra. `AccessibilityService` e suas APIs de gestos dependem de modos e permissões que podem modificar o fluxo de toque. O Veyra não registra um serviço de acessibilidade. O acesso às sessões só consulta metadados de mídia no momento da ativação. Se mais de uma sessão estiver em reprodução, o caminho externo pede compartilhamento para evitar selecionar a mídia errada. [AccessibilityService](https://developer.android.com/reference/android/accessibilityservice/AccessibilityService) · [MediaSessionManager](https://developer.android.com/reference/android/media/session/MediaSessionManager) · [Acesso à LAN](https://developer.android.com/privacy-and-security/local-network-permission)

## Desktop

| Plataforma | Escopo |
| --- | --- |
| Windows 11 x64 | Alvo do receptor, executável interativo, bandeja e instaladores. Validação física pendente. |
| Linux amd64 | Receptor Rust, Tk e anúncio Avahi preservados. Consulte as execuções da CI. |
| Windows ARM64, macOS, iOS | Sem distribuição nesta versão. |
