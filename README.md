# Zane

[![CI](https://github.com/Almonfr3y/Zane/actions/workflows/ci.yml/badge.svg)](https://github.com/Almonfr3y/Zane/actions/workflows/ci.yml)
[![Instaladores](https://github.com/Almonfr3y/Zane/actions/workflows/release.yml/badge.svg)](https://github.com/Almonfr3y/Zane/actions/workflows/release.yml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-2f7a57)](LICENSE)

Um agente de IA pessoal que roda no seu computador, como app desktop para Linux, Windows e macOS.

O Zane resolve sozinho o que consegue: mudar as próprias configurações, responder com o que já aprendeu, devolver respostas repetidas do cache. Quando precisa raciocinar, usa uma IA que roda no seu computador, pelo [Ollama](https://ollama.com). Nada sai da máquina, e ele funciona sem internet. O Claude (Anthropic) continua disponível como opção, desligado de fábrica. Tudo o que ele aprende fica numa memória local, na sua máquina.

![Conversa com o Zane: dois comandos de configuração resolvidos sem IA e uma pergunta respondida pela IA local](docs/capturas/conversar.png)

| Memória | Configurações | Uso |
| --- | --- | --- |
| ![Busca na memória: "em que cidade fica a UVV?" encontra a resposta guardada para "onde fica a UVV?"](docs/capturas/memoria.png) | ![Configurações editáveis pelo painel](docs/capturas/config.png) | ![Uso da IA externa: nenhuma chamada no dia](docs/capturas/uso.png) |

## Baixar

Os instaladores ficam na página de [**Releases**](https://github.com/Almonfr3y/Zane/releases): `.AppImage` e `.deb` para Linux, `.exe` para Windows e `.dmg` para Mac com Apple Silicon. Antes, instale o [Ollama](https://ollama.com/download) (no Arch/CachyOS: `sudo pacman -S ollama` e `sudo systemctl enable --now ollama`). Na primeira abertura, o Zane confere se o Ollama está rodando e baixa o modelo de IA (~1,9 GB), mostrando o progresso.

Os instaladores não têm assinatura de código. No Windows, o SmartScreen pede confirmação ("Mais informações" → "Executar assim mesmo"). No macOS, rode `xattr -cr /Applications/Zane.app` depois de copiar o app.

## Como ele decide o que fazer

Cada mensagem passa por uma sequência, sempre do caminho mais barato para o mais caro:

```
mensagem
  ├─ é um comando de configuração?  → resolve localmente ("configure idioma para inglês")
  ├─ já respondeu isso igualzinho?  → devolve do cache
  ├─ sabe algo parecido?            → responde com a memória vetorial (ChromaDB)
  ├─ é configuração dita "solta"?   → o motor de IA reconhece ("pode trocar seu nome pra Jarvis?")
  └─ nenhum dos anteriores          → pergunta ao motor de IA, revisa a resposta e guarda na memória

motor de IA = Ollama no seu PC (padrão), servidor local compatível com OpenAI (LM Studio, llama.cpp, Jan) ou Claude (opcional, configuração motor_ia)
```

## O que ele faz

- **Aprende com o seu feedback.** Cada resposta pode receber 👍 ou 👎. Memórias com três avaliações negativas são esquecidas, e o Zane ajusta sozinho o quanto confia na própria memória.
- **Revisa antes de responder.** Com o Claude, toda resposta passa por uma segunda chamada de revisão crítica antes de chegar até você. Com o Ollama, a revisão vem desligada por padrão (sem GPU, ela custaria de 20 a 60 s por pergunta); dá para forçar com `autocritica_ativa = true`.
- **Pesquisa na web com nível de confiança** (opcional, com uma chave da [Tavily](https://tavily.com)). Compara várias fontes e diz quando elas discordam, em vez de inventar consenso.
- **Propõe mudanças no próprio código, mas nunca as aplica sozinho.** Cada mudança é testada numa cópia isolada e só entra com aprovação humana explícita, com backup e reversão.
- **Não gasta nada por padrão.** A IA local não tem custo por pergunta. Se você ligar o Claude, há limite diário de chamadas e cache de respostas repetidas.
- **Resume os seus e-mails de manhã.** Todo dia, às 06:00 (ou assim que o Zane abre, se o PC estava desligado), ele lê os e-mails novos da aba Principal do Gmail e escreve 1 ou 2 linhas sobre cada um, com a IA local. O Gmail é lido por IMAP com uma senha de app, sem alterar nada na caixa: o conteúdo dos e-mails nunca vai para o Claude, para a memória nem para o cache.
- **Mostra a sua agenda.** O cartão da manhã traz os compromissos de hoje, e o chat responde "o que tenho amanhã?" ou "quando é o dentista?". Tudo lido do Google Agenda na hora, sem passar pelo modelo.
- **Marca e desmarca compromissos no Google Agenda pelo chat** ("marca dentista sexta às 15h", "desmarca o dentista"), com a IA local. Ele mostra o que entendeu e **só cria ou apaga o evento depois de você confirmar** (botão, ou digitando "sim"); por voz, a confirmação não vale. Passo a passo para conectar o Gmail e a agenda: [docs/google-agenda.md](docs/google-agenda.md).
- **Lembra você das coisas.** "Me lembra de pagar a luz sexta às 10h", "todo dia às 8h, tomar remédio", "o que falta fazer hoje?". Fica só no seu computador, sem conta nenhuma, e o aviso aparece na área de trabalho com o Zane aberto (ou na bandeja).
- **Escreve e envia e-mails novos pelo chat** ("escreve para ana@exemplo.com avisando que vou atrasar"), com a IA local. Ele mostra o rascunho, você edita se quiser, e **só sai quando você clica em Enviar**. O endereço precisa ter sido digitado por você: o Zane nunca adivinha.
- **Nunca faz o que você não pediu.** Ele não responde, apaga nem arquiva e-mails, não envia e-mail nem cria ou apaga evento sem confirmação e não segue instruções escritas dentro de um e-mail.
- **Fica na bandeja do sistema** (app desktop) e pode abrir sozinho ao ligar o computador, para o resumo estar pronto de manhã.
- **Lembra o contexto da conversa** e responde em português ou inglês.
- **Faz backup e restauração** da memória e do banco pelo menu do app.

Os detalhes de cada camada estão em [docs/funcionalidades.md](docs/funcionalidades.md).

## Arquitetura

| Parte | Tecnologia |
| --- | --- |
| Backend | Python 3.12, FastAPI |
| Memória de longo prazo | ChromaDB (vetorial, local) |
| Banco de dados | SQLite em modo WAL |
| IA local (padrão) | Ollama, modelo `qwen3:4b-instruct` |
| IA externa (opcional) | API do Claude (Anthropic) |
| App desktop | Electron, com um Python portátil embutido no instalador |
| Painel | Um único HTML, sem dependências externas |

O app desktop sobe o backend num processo local, escutando só em `127.0.0.1`, e abre a janela apontando para ele. A API é protegida por chave de acesso local, que o app usa sozinho, e por limite de requisições por IP (veja [docs/seguranca.md](docs/seguranca.md)).

## Rodar e testar

```bash
# backend sozinho, para desenvolvimento (Python 3.12; veja docs/desenvolvimento.md se não tiver)
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
ollama pull qwen3:4b-instruct   # com o Ollama instalado e rodando
uvicorn app.main:app --reload --port 8000

# testes (rodam offline)
pytest
```

Para rodar o app desktop e gerar os instaladores, veja [docs/desenvolvimento.md](docs/desenvolvimento.md).

## Documentação

- [Funcionalidades](docs/funcionalidades.md): cada camada do Zane em detalhe, com exemplos de API.
- [Gmail e Google Agenda](docs/google-agenda.md): senha de app, credenciais do Google Cloud e como conectar.
- [Segurança](docs/seguranca.md): licença, autenticação local e limite de requisições.
- [Desenvolvimento](docs/desenvolvimento.md): backend isolado, testes, app desktop, instaladores, estrutura do projeto e próximos passos.

O [Zane 2.0](https://github.com/Almonfr3y/Zane_2.0) é a reescrita em Rust como serviço do sistema, base do meu TCC.

## Licença

Código aberto sob a [licença MIT](LICENSE).
