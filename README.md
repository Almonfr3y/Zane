# Zane

[![CI](https://github.com/Almonfr3y/Zane/actions/workflows/ci.yml/badge.svg)](https://github.com/Almonfr3y/Zane/actions/workflows/ci.yml)
[![Instaladores](https://github.com/Almonfr3y/Zane/actions/workflows/release.yml/badge.svg)](https://github.com/Almonfr3y/Zane/actions/workflows/release.yml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-2f7a57)](LICENSE)

Um agente de IA pessoal que roda no seu computador, como app desktop para Linux, Windows e macOS.

O Zane resolve sozinho o que consegue: mudar as próprias configurações, responder com o que já aprendeu, devolver respostas repetidas do cache. Só chama uma IA externa (Claude) quando realmente precisa. Tudo o que ele aprende fica numa memória local, na sua máquina.

![Conversa com o Zane: comandos de configuração resolvidos localmente, sem chamar a IA externa](docs/capturas/conversar.png)

| Memória | Configurações | Uso e licença |
| --- | --- | --- |
| ![Busca na memória: "em que cidade fica a UVV?" encontra a resposta guardada para "onde fica a UVV?"](docs/capturas/memoria.png) | ![Configurações editáveis pelo painel](docs/capturas/config.png) | ![Uso da IA externa e licença](docs/capturas/uso.png) |

## Baixar

Os instaladores ficam na página de [**Releases**](https://github.com/Almonfr3y/Zane/releases): `.AppImage` e `.deb` para Linux, `.exe` para Windows e `.dmg` para Mac com Apple Silicon. Na primeira abertura, o Zane pede a sua chave da API da Anthropic.

Os instaladores não têm assinatura de código. No Windows, o SmartScreen pede confirmação ("Mais informações" → "Executar assim mesmo"). No macOS, rode `xattr -cr /Applications/Zane.app` depois de copiar o app.

## Como ele decide o que fazer

Cada mensagem passa por uma sequência, sempre do caminho mais barato para o mais caro:

```
mensagem
  ├─ é um comando de configuração?  → resolve localmente ("configure idioma para inglês")
  ├─ já respondeu isso igualzinho?  → devolve do cache
  ├─ sabe algo parecido?            → responde com a memória vetorial (ChromaDB)
  └─ nenhum dos anteriores          → pergunta ao Claude, revisa a resposta e guarda na memória
```

## O que ele faz

- **Aprende com o seu feedback.** Cada resposta pode receber 👍 ou 👎. Memórias com três avaliações negativas são esquecidas, e o Zane ajusta sozinho o quanto confia na própria memória.
- **Revisa antes de responder.** Por padrão, toda resposta do Claude passa por uma segunda chamada de revisão crítica antes de chegar até você.
- **Pesquisa na web com nível de confiança** (opcional, com uma chave da [Tavily](https://tavily.com)). Compara várias fontes e diz quando elas discordam, em vez de inventar consenso.
- **Propõe mudanças no próprio código, mas nunca as aplica sozinho.** Cada mudança é testada numa cópia isolada e só entra com aprovação humana explícita, com backup e reversão.
- **Controla custos.** Limite diário de chamadas à IA externa e cache de respostas repetidas.
- **Lembra o contexto da conversa** e responde em português ou inglês.
- **Faz backup e restauração** da memória e do banco pelo menu do app.

Os detalhes de cada camada estão em [docs/funcionalidades.md](docs/funcionalidades.md).

## Arquitetura

| Parte | Tecnologia |
| --- | --- |
| Backend | Python 3.12, FastAPI |
| Memória de longo prazo | ChromaDB (vetorial, local) |
| Banco de dados | SQLite em modo WAL |
| IA externa | API do Claude (Anthropic) |
| App desktop | Electron, com um Python portátil embutido no instalador |
| Painel | Um único HTML, sem dependências externas |

O app desktop sobe o backend num processo local, escutando só em `127.0.0.1`, e abre a janela apontando para ele. A API é protegida por chave de acesso local, limite de requisições por IP e verificação offline de licença com Ed25519 (veja [docs/seguranca.md](docs/seguranca.md)).

## Rodar e testar

```bash
# backend sozinho, para desenvolvimento (Python 3.12)
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # coloque sua ANTHROPIC_API_KEY
uvicorn app.main:app --reload --port 8000

# testes (rodam offline)
pytest
```

Para rodar o app desktop e gerar os instaladores, veja [docs/desenvolvimento.md](docs/desenvolvimento.md).

## Documentação

- [Funcionalidades](docs/funcionalidades.md): cada camada do Zane em detalhe, com exemplos de API.
- [Segurança](docs/seguranca.md): licença, autenticação local e limite de requisições.
- [Desenvolvimento](docs/desenvolvimento.md): backend isolado, testes, app desktop, instaladores, estrutura do projeto e próximos passos.

O [Zane 2.0](https://github.com/Almonfr3y/Zane_2.0) é a reescrita em Rust como serviço do sistema, base do meu TCC.

## Licença

Código aberto sob a [licença MIT](LICENSE).
