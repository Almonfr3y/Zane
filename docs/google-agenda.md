# Conectar o Gmail e o Google Agenda

O Zane usa duas conexões com o Google, e cada uma funciona de um jeito:

- **Gmail (resumo da manhã):** leitura por IMAP, com uma **senha de app**, sem alterar nada na caixa. A mesma senha serve para **enviar** (SMTP) os e-mails que você pedir no chat e confirmar.
- **Google Agenda (criar eventos):** login pelo Google (OAuth), com uma credencial que **você** cria no Google Cloud. O Zane mostra os seus compromissos, cria eventos e, quando você pede para desmarcar ou remarcar, procura o evento na agenda e o apaga ou muda de horário depois da sua confirmação. Se você ligar `convites_automaticos`, ele também põe na agenda, sem perguntar, as reuniões recebidas por e-mail.

As duas se configuram no painel, em **Configurações → Conexões**. Pode fazer só uma delas.

## Parte 1: Gmail (senha de app e IMAP)

1. **Ligue a verificação em duas etapas** na sua conta Google (em [myaccount.google.com/security](https://myaccount.google.com/security)). Sem ela, o Google não deixa criar senha de app.
2. **Crie a senha de app** em [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) (no painel, o link "Criar uma senha de app" abre essa página). Dê um nome, por exemplo "Zane". O Google mostra uma senha de 16 letras. Copie agora: ela não aparece de novo.
3. **Ligue o IMAP** no Gmail: engrenagem → **Ver todas as configurações** → aba **Encaminhamento e POP/IMAP** → **Acesso IMAP: Ativar IMAP** → Salvar alterações.
4. No Zane, em **Configurações → Conexões → Gmail**, preencha o **Endereço do Gmail** e a **Senha de app** e salve. O Zane grava as credenciais e em seguida testa o login. Se o teste falhar, mostra o erro e mantém o que foi gravado: corrija a senha (ou ligue o IMAP) e salve de novo.

O que o Zane faz com isso: abre a caixa **só para leitura** (nem a marca de "lido" muda), olha apenas a **aba Principal** e lê só os e-mails que chegaram depois do último resumo. Ele nunca responde, apaga, arquiva nem marca e-mails. Para enviar um e-mail novo, ele mostra o rascunho no chat, e a mensagem só sai quando você clica em **Enviar**; o texto do rascunho é apagado do banco do Zane depois de enviado, cancelado ou expirado (1 hora). A senha de app dá acesso a todo o seu e-mail, então ela fica só no arquivo `.env` do seu computador e nunca aparece no painel nem nos logs. Para revogar, apague a senha de app na página do Google.

## Parte 2: Google Agenda (Google Cloud)

O Zane não vem com uma credencial do Google embutida: você cria a sua, de graça, e ela vale só para o seu uso. São uns 10 minutos.

### 1. Criar um projeto

1. Entre em [console.cloud.google.com](https://console.cloud.google.com) com a sua conta Google.
2. No topo da página, clique no seletor de projetos → **Novo projeto**.
3. Nome: "Zane" (qualquer um serve). Clique em **Criar** e selecione o projeto criado.

### 2. Ativar a Google Calendar API

1. Menu → **APIs e serviços** → **Biblioteca**.
2. Procure por **Google Calendar API**, abra e clique em **Ativar**.

### 3. Configurar a tela de consentimento

1. Menu → **APIs e serviços** → **Tela de consentimento OAuth** (em contas novas, o Google chama essa área de **Google Auth Platform**).
2. Se pedir o tipo de usuário, escolha **Externo** e continue.
3. Preencha o nome do app ("Zane") e o seu e-mail como e-mail de suporte e como contato do desenvolvedor.
4. Nos **usuários de teste** (no Google Auth Platform, ficam em **Público-alvo → Usuários de teste → Adicionar usuários**), adicione **só o seu próprio e-mail** — o mesmo da conta que você vai escolher no login — e clique em **Salvar**. Confira que ele aparece na lista.
5. Não precisa adicionar escopos aqui: o Zane pede o escopo `https://www.googleapis.com/auth/calendar.events` no momento do login.

### 4. Criar a credencial

1. Menu → **APIs e serviços** → **Credenciais** → **Criar credenciais** → **ID do cliente OAuth**.
2. Tipo de aplicativo: **App para computador** (Desktop app). Dê um nome e clique em **Criar**.
3. O Google mostra o **ID do cliente** (termina em `.apps.googleusercontent.com`) e a **chave secreta do cliente**. Copie os dois.

### 5. Publicar o app

Esta etapa é a que mais gente esquece. Enquanto o app está em modo **Teste**, o Google **expira o seu login a cada 7 dias**, e você teria de reconectar toda semana.

1. No Google Auth Platform, abra **Público-alvo** (na interface antiga, **Tela de consentimento OAuth**).
2. Em **Status da publicação**, clique em **Publicar aplicativo** e confirme, para passar de "Teste" para "Em produção".

Se o Google pedir para "completar as informações do branding" mesmo com o Branding preenchido, dá para seguir em modo **Teste**: tudo funciona, só é preciso clicar em **Conectar Google Agenda** de novo a cada 7 dias. Em **Branding**, não envie logotipo (com logotipo o Google exige verificação).

Você não precisa pedir a verificação do Google: para uso pessoal, o app publicado e não verificado funciona (o limite é de 100 usuários, e o único usuário é você).

### 6. Conectar no Zane

1. No painel do Zane, em **Configurações → Conexões → Google Agenda**, cole o **Client ID** e o **Client secret** e salve.
2. Clique em **Conectar Google Agenda**. O navegador abre na tela de consentimento do Google.
3. Escolha a sua conta. Como o app não é verificado, o Google mostra **"O Google não verificou este app"**: clique em **Avançado** → **Acessar Zane (não seguro)** (o texto exato muda um pouco) e continue. O app é seu, então é seguro.
4. Confira a permissão pedida (ver e editar os eventos da sua agenda) e aceite.
5. Termine: o navegador mostra uma página do Zane dizendo que a agenda foi conectada, e o painel passa a mostrar **conectada**.

Depois disso, peça pelo chat: "marca dentista sexta às 15h". O Zane mostra o que entendeu e **só cria o evento depois de você confirmar** (botão **Confirmar**, ou digitando "sim"). Por voz, a confirmação não vale. Para apagar: "desmarca o dentista de amanhã". Quem conectou a agenda numa versão anterior não precisa reconectar. Os eventos vão para a sua agenda principal (`primary`); sem horário de fim, duram 1 hora.

## Problemas comuns

- **Login do Gmail recusado:** confira se copiou a senha de 16 letras e se o endereço está certo. Se o IMAP não estiver ligado, o Zane avisa; veja o passo 3 da Parte 1.
- **O Google pede para conectar de novo toda semana:** o app ficou em modo Teste. Faça o passo 5 e conecte mais uma vez.
- **"Acesso bloqueado" ou "Erro 403: access_denied" (app "em fase de testes"):** a conta escolhida no login não está na lista de usuários de teste do mesmo projeto da credencial (passo 3). Confira o projeto selecionado, o e-mail exato e se a lista foi salva; a mudança pode levar alguns minutos para valer. Sempre comece pelo botão **Conectar Google Agenda** do painel (recarregar a aba antiga do Google não funciona).
- **Agenda desconectada ("token revogado"):** você removeu o acesso na conta Google. Clique em **Conectar Google Agenda** de novo.
- **Desconectar:** use o botão **Desconectar** no painel. Para tirar o acesso também no Google, remova o Zane em [myaccount.google.com/permissions](https://myaccount.google.com/permissions).
