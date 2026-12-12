# Ligar playlists automáticas e legenda pesquisável (só pelo navegador)

Nada precisa rodar no computador: tudo é feito no navegador (funciona no celular).
Use a **conta Google dona do canal VivaLeve**.

## 1. Criar um cliente OAuth "Aplicativo da Web" (Google Cloud)
1. Abra https://console.cloud.google.com/apis/credentials e escolha o **mesmo projeto** do upload do YouTube.
2. **Criar credenciais → ID do cliente OAuth → Tipo: Aplicativo da Web**. Nome: `VivaLeve playlists`.
3. Em **URIs de redirecionamento autorizados**, adicione exatamente:
   `https://developers.google.com/oauthplayground`
4. Salve e copie o **ID do cliente** e a **Chave secreta do cliente**.
5. Em **Tela de consentimento OAuth**, confirme que o app está **Em produção** (em "Teste" o token expira em 7 dias).

## 2. Gerar o refresh token (OAuth Playground)
1. Abra https://developers.google.com/oauthplayground
2. Clique na engrenagem ⚙️ (canto superior direito) → marque **Use your own OAuth credentials** →
   cole o ID e a chave secreta do passo 1.
3. Na caixa da esquerda **Input your own scopes**, cole:
   `https://www.googleapis.com/auth/youtube.force-ssl`
   e clique **Authorize APIs**. Entre com a conta do canal e escolha o canal **VivaLeve**. Se aparecer
   "app não verificado", clique em **Avançado → Acessar**.
4. Clique **Exchange authorization code for tokens** e copie o **Refresh token**.
5. Volte na engrenagem e, por segurança, apague as credenciais do Playground.

## 3. Salvar no GitHub
Repositório → **Settings → Secrets and variables → Actions → New repository secret**:
- `YOUTUBE_MANAGE_CLIENT_ID` = ID do cliente do passo 1
- `YOUTUBE_MANAGE_CLIENT_SECRET` = chave secreta do passo 1
- `YOUTUBE_MANAGE_REFRESH_TOKEN` = refresh token do passo 2

## 4. Testar
**Actions → "VivaLeve — testar permissão de playlists e legendas" → Run workflow.**
Verde com `YOUTUBE_MANAGE_CHECK_OK: canal VivaLeve` = pronto: os próximos uploads públicos já entram
nas playlists e recebem a legenda. (O teste só lê; não cria nada.)
