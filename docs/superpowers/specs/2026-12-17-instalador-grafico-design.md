# Janela de configuração e motores de IA intercambiáveis

Data: 2026-12-17 · Estado: aguardando aprovação do Miguel

## Intenção

O Zane precisa rodar bem em PCs fracos, como o do próprio Miguel (11 GB de
RAM, só CPU). Quem sabe o que roda bem numa máquina é quem usa: por isso cada
pessoa escolhe o próprio motor e modelo de IA, e **o Zane funciona por
inteiro com qualquer um deles** (chat, ferramentas de agenda e Gmail, escrita
de e-mails, resumo da manhã). Os modelos pequenos vão melhorar; trocar de
modelo tem de ser fácil e não pode quebrar nada.

Junto com isso, quem instala o Zane (no futuro pelo AUR, hoje pelo .deb,
AppImage, .exe ou .dmg) passa por uma janela de configuração em etapas:
idioma, nome, motor de IA, Gmail e Agenda (agora ou depois) e as funções
principais. Ninguém precisa caçar isso nas Configurações.

"Modular", por enquanto, quer dizer só isto: motor e modelo à escolha de
cada um.

## Objetivos

1. Uma camada única de motor: todo o Zane fala com ela, nunca com um motor
   específico.
2. Motores suportados: Ollama (qualquer modelo), qualquer servidor local
   compatível com a API da OpenAI (LM Studio, llama.cpp, Jan…) e o Claude
   (que hoje só responde texto e passa a ter ferramentas e JSON).
3. Janela de configuração de 6 etapas na primeira abertura, também
   disponível depois em Configurações.
4. Agenda do Google funcionando para qualquer pessoa que instalar.

## Não objetivos

- OpenAI, Gemini e outras APIs pagas (fica para depois).
- Teste automático de desempenho do modelo no PC (está no backlog em
  `docs/desenvolvimento.md`; agora a escolha é só por lista).
- Publicar no AUR (separado, depende de conta no AUR).
- Qualquer configuração durante a instalação do pacote: o AUR (makepkg/yay)
  roda no terminal, sem tela, e as regras do AUR proíbem instalação
  interativa. A janela abre na primeira vez que o Zane é aberto, igual em
  todos os sistemas.

## Antiobjetivos (seria um fracasso mesmo funcionando)

- Piorar o que já funciona com o qwen2.5:3b no PC do Miguel: aquecimento,
  `keep_alive`, opções de contexto, correções por código (dia da semana, nome
  do evento, agenda respondida por código).
- Uma função que falha escondida com um motor: se o modelo não suporta
  ferramentas, a pessoa é avisada na escolha, não descobre depois.
- Mostrar a janela de novo para quem já usa o Zane configurado.

## Abordagens consideradas

**Camada de motor**

- **A. Um adaptador por tipo de motor (escolhida).** O código atual de
  `app/ia_local.py` vira o adaptador Ollama sem mudar comportamento; entra um
  adaptador "compatível com OpenAI"; o Claude (`app/external_ai.py`) ganha a
  mesma interface. Preserva tudo o que foi afinado com o 3B; cada motor novo
  é um arquivo a mais.
- B. Um adaptador só, compatível com OpenAI, também para o Ollama (que fala
  esse formato). Menos código, mas esse formato do Ollama não expõe opções
  que o Zane usa (ex.: `keep_alive`); risco de piorar o que funciona.

**Janela**

- **A. Dentro do painel (`app/static/index.html`), crescendo a partir do
  assistente de primeira abertura atual (escolhida).** Reaproveita i18n,
  chamadas ao backend e a instalação do Ollama que já existem.
- B. Janela separada do Electron antes do painel: repetiria boa parte do que
  o painel faz, sem ganho para quem usa.

O Miguel escolheu A e A.

## O que já existe (ponto de partida)

- `app/motor_ia.py`: escolhe entre Ollama e Claude, mas só para texto
  (`perguntar`).
- `app/ia_local.py`: Ollama com `perguntar`, `perguntar_json`, `conversar`
  (ferramentas), `conversar_stream`, `aquecer`, `status`, `baixar_modelo`.
- Chamam o Ollama **direto**, sem passar pela escolha de motor:
  `app/orchestrator.py` (ferramentas, streaming, aquecimento),
  `app/redator_email.py` (JSON) e `app/resumo_email.py` (texto).
- Assistente de primeira abertura em `index.html` (`verificarPrimeiroUso`,
  `mostrarAssistente`), guiado por `GET /setup-info` (`primeiro_start` =
  motor não está pronto). Só trata do motor.
- Já existem soltos: `nome_usuario`, `idioma` (pt-BR e en), cartão Conexões
  (Gmail por senha de app, Agenda por OAuth), botão "Instalar voz", início
  automático, segundo plano, `resumo_email_ativo`/`resumo_email_horario`,
  `pesquisa_web_ativa`, `autocritica_ativa`.
- Agenda: OAuth com `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` lidos do `.env`
  do Miguel, escopo `calendar.events`, projeto do Google em modo Teste.

## Desenho

### 1. Camada de motor

- Uma interface comum que todo adaptador implementa: texto, JSON com esquema,
  conversa com ferramentas (retorno `{"conteudo", "chamadas"}` como hoje),
  streaming, aquecimento (pode ser "não faz nada"), estado (pronto? qual
  modelo? suporta ferramentas?) e listagem de modelos disponíveis.
- Os erros continuam os de hoje (`ErroMotorIA` e filhos), generalizados para
  qualquer motor (ex.: "motor indisponível" em vez de "Ollama
  indisponível"), para o painel mostrar a mesma mensagem amigável.
- Adaptadores: **Ollama** (o código atual, comportamento idêntico),
  **compatível com OpenAI** (endereço base configurável, modelo escolhido da
  lista que o servidor devolve; chave opcional) e **Claude**.
- `orchestrator.py`, `redator_email.py` e `resumo_email.py` passam a chamar
  só a camada. Com `motor_ia=ollama`, o Zane nunca chama o Claude (regra de
  hoje, mantida para qualquer motor local).
- Novas configurações: o motor escolhido (`ollama`, `openai_compativel`,
  `claude`) e, para o compatível com OpenAI, endereço, modelo e chave
  opcional. A chave vai para o `.env`, como a do Claude.
- Suporte a ferramentas: o adaptador informa se o modelo suporta. Sem
  suporte, o chat ainda funciona (como hoje com `_ModeloSemTools`), e a
  janela/Configurações avisam que agenda e e-mail não vão funcionar com
  aquele modelo.
  - *Decisão do Claude:* no compatível com OpenAI não há jeito padrão de
    perguntar isso, e muitos servidores aceitam o campo `tools` e o ignoram.
    O botão "Testar" da etapa "Servidor local" faz uma chamada curta com uma
    ferramenta de teste e pede que o modelo a use; se não vier chamada de
    ferramenta, o modelo é marcado como "sem ferramentas" e a pessoa vê o
    aviso. O resultado fica guardado junto com o modelo escolhido.
- *Decisão do Claude:* endereço do "Servidor local". Aceita qualquer
  endereço, mas, se não for da própria máquina (localhost) nem da rede local
  (IP privado), a janela avisa que conversas, memória e e-mails passarão a
  ir para outra máquina e pede confirmação.

### Privacidade dos e-mails com o Claude (decisão do Miguel)

Hoje o Zane promete que o conteúdo dos e-mails nunca vai para o Claude. Essa
promessa **muda**: se a pessoa escolher o Claude como motor, resumo da manhã
e escrita de e-mails passam a usar o Claude, e o conteúdo dos e-mails vai
para a Anthropic. A perda de privacidade tem de ficar **clara e em
evidência**:

- Na aba *Claude* da etapa Motor de IA, um aviso destacado (não texto
  miúdo), antes do campo da chave, dizendo em linguagem simples o que sai do
  computador: as conversas e o conteúdo dos e-mails lidos, resumidos e
  escritos. Continuar exige uma confirmação explícita (caixa "Entendi que
  meus e-mails e conversas vão para a Anthropic").
- O mesmo aviso e a mesma confirmação ao trocar para o Claude em
  Configurações.
- Com o Claude ativo, uma indicação permanente e visível no painel (ex.: no
  topo ou junto ao nome do motor) de que as conversas e os e-mails estão
  saindo do computador.
- Com motor local (Ollama ou servidor local na própria máquina/rede), a
  promessa de hoje continua valendo e nada sai do computador.
- A proteção contra instruções escondidas em e-mails continua igual para
  qualquer motor: o resumo e o rascunho de e-mail são gerados **sem
  ferramentas**, e criar/apagar evento ou enviar e-mail continua exigindo
  o botão de confirmação.
- README, `docs/funcionalidades.md` e `docs/seguranca.md` são reescritos
  para dizer: "o conteúdo dos e-mails não sai do computador, a menos que
  você escolha o Claude como motor".

### 2. Janela de configuração

Seis etapas, nesta ordem (aprovada pelo Miguel): **Idioma → Seu nome → Motor
de IA → Gmail e Agenda → Funções → Pronto**. Voltar e Continuar em todas;
o que é salvo em cada etapa vale na hora.

- **Idioma:** pt-BR ou en; o resto da janela já aparece no idioma escolhido.
- **Seu nome:** grava `nome_usuario` (o Zane usa para reconhecer a pessoa e
  assinar e-mails). Pode ficar vazio.
- **Motor de IA (esboço aprovado: abas por origem):** abas *Ollama (baixar
  aqui)*, *Servidor local* e *Claude (pago)*.
  - Ollama: se não estiver instalado/rodando, o passo de instalar que já
    existe. Modelos agrupados em **Leve / Equilibrado / Forte**, cada um com
    tamanho aproximado e RAM recomendada; o padrão (qwen2.5:3b) vem marcado;
    campo para digitar qualquer outro modelo.
  - Servidor local: endereço, botão para testar, lista de modelos que o
    servidor oferece.
  - Claude: aviso de privacidade em destaque com confirmação (ver "Privacidade dos e-mails com o Claude"), depois a chave da API.
  - O download do modelo começa ao continuar e segue enquanto a pessoa passa
    pelas outras etapas.
- **Gmail e Agenda (esboço aprovado):** cada um com "Conectar agora" e
  "Depois". Agenda abre o login do Google e avisa que o alerta de "app não
  verificado" é esperado. Gmail pede a senha de app, com um "Como gerar a
  senha de app?".
- **Funções (esboço aprovado):** chaves com os padrões atuais: abrir junto
  com o computador, continuar rodando ao fechar a janela, resumo da manhã
  (06:00, horário editável), pesquisar na internet (desligado), comando de
  voz (desligado; baixa vários GB, liga o "Instalar voz" que já existe),
  revisar respostas antes de mostrar (desligado). As duas primeiras só
  aparecem no app desktop.
- **Pronto:** progresso do download do modelo (e da voz, se ligada) e o botão
  para entrar no Zane.
- **Quando aparece:** na primeira abertura, quando ainda não há configuração
  concluída. Quem já usa (motor pronto e configurações existentes) não vê a
  janela ao atualizar. Em Configurações, "Refazer configuração inicial" abre
  a janela de novo com os valores atuais preenchidos.

### 3. Agenda para qualquer pessoa

- O ID e o segredo do projeto Google passam a ir **dentro do app**, não mais
  só no `.env` (para apps de computador o Google trata esse segredo como
  público). O `.env` continua podendo sobrescrever, para quem quiser usar o
  próprio projeto.
  - *Decisão do Claude:* os valores **não** são gravados no código (o
    repositório é público e a proteção de push do GitHub barra segredos
    `GOCSPX-`). Eles entram na hora de gerar o app, a partir de segredos do
    GitHub Actions no `release.yml` (e de variáveis de ambiente no build
    local), num arquivo empacotado junto com o backend. Quem roda a partir
    do código continua usando o `.env`; sem valores em nenhum dos dois, a
    Agenda aparece como "indisponível nesta versão" em vez de dar erro.
- **Tarefa do Miguel no Google Cloud (fora do código):** mudar o projeto para
  "Em produção" sem verificação (qualquer pessoa conecta, com aviso de app
  não verificado, limite vitalício de 100 pessoas, sem expirar a cada 7
  dias) e, em paralelo, pedir a verificação do escopo `calendar.events`
  (sensível, não restrito): página de privacidade, domínio e vídeo. Depois
  de mudar para produção, a própria conexão do Miguel precisa ser refeita.
- Gmail não muda: senha de app.

## Ordem de construção

1. Camada de motor (com o adaptador Ollama sem mudar comportamento, depois o
   compatível com OpenAI, depois o Claude).
2. Janela de configuração.
3. Google dentro do app.

Cada parte é um PR próprio. *Decisão do Claude:* e-mails só passam a ir
para o Claude quando o aviso e a confirmação de privacidade existirem; até
lá (fim da parte 1), resumo e escrita de e-mails continuam no motor local.

## Deixado para quem constrói

- Nomes de módulos, classes e funções; onde ficam os adaptadores.
- A lista exata de modelos em Leve/Equilibrado/Forte e seus tamanhos (só
  modelos com suporte a ferramentas no Ollama); onde essa lista mora.
- Como detectar "configuração inicial concluída" (ex.: uma marca nas
  configurações), desde que quem já usa não veja a janela.
- Textos da janela, seguindo o tom do painel atual, em pt-BR e en.
