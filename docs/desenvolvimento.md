# Desenvolvimento

Como rodar, testar e empacotar o Zane. Visão geral no [README](../README.md).

## Rodando o backend isoladamente (desenvolvimento)

Você não precisa do Electron pra mexer no backend - ele continua sendo um
FastAPI comum:

```bash
# 1. Criar ambiente virtual (Python 3.12)
python3.12 -m venv venv
source venv/bin/activate   # no Windows: venv\Scripts\activate

# 2. Instalar dependências
pip install -r requirements.txt
# (para trabalhar com comando de voz também: pip install -r requirements-voice.txt)

# 3. Configurar variáveis de ambiente
cp .env.example .env
# a ANTHROPIC_API_KEY é opcional: só é usada com motor_ia = claude

# 4. Instalar o Ollama e baixar o modelo (motor padrão)
sudo pacman -S ollama && sudo systemctl enable --now ollama   # Arch/CachyOS
ollama pull qwen3:4b-instruct

# 5. Rodar o servidor
uvicorn app.main:app --reload --port 8000
```

**Sem Python 3.12 no sistema** (ex.: só 3.14, que ainda não tem wheels do
chromadb): use o Python portátil que o build do app baixa em
`desktop/vendor/`. Instalar com as mesmas versões do instalador também evita
surpresas de dependências transitivas (o `requirements.txt` não fixa todas):

```bash
desktop/vendor/linux-x64/python/bin/python3 -m venv venv
desktop/vendor/linux-x64/python/bin/python3 -m pip freeze > /tmp/versoes-do-instalador.txt
venv/bin/pip install -r /tmp/versoes-do-instalador.txt pytest httpx
```

O Ollama é procurado em `http://localhost:11434`. Para usar outro endereço,
defina `OLLAMA_URL` no `.env`.

Para rodar o app desktop de verdade em cima disso (janela nativa + gestão
do processo Python), veja a seção "App desktop e instaladores" abaixo.

## Testando a API com curl

> Defina `API_KEY` no seu `.env` e inclua o header `X-API-Key` em toda
> chamada abaixo (exceto `/health` e `/license-status`). A licença
> não é exigida por padrão (veja [segurança](seguranca.md)).

```bash
# Verifica se está de pé (não exige licença nem API key)
curl http://localhost:8000/health

# Manda um comando de configuração (resolvido localmente, sem IA externa)
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"text": "configure idioma para ingles"}'

# Manda uma pergunta que exige raciocínio (vai recorrer à IA externa)
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"text": "explique o que é fotossíntese em 2 frases"}'

# Avalia a última resposta (use o command_id retornado acima)
curl -X POST http://localhost:8000/feedback \
  -H "Content-Type: application/json" \
  -H "X-API-Key: SEU_API_KEY" \
  -d '{"command_id": 1, "rating": 1}'

# Vê as configurações atuais
curl http://localhost:8000/settings -H "X-API-Key: SEU_API_KEY"
```

## Testes automatizados

A suíte cobre as camadas onde um bug silencioso seria mais caro:
licenciamento (criptografia), autenticação local, rate limit, e os gates
de aprovação/reversão de auto-modificação de código. Roda 100% offline -
nenhum teste depende de internet (os testes da memória vetorial usam o
ChromaDB de verdade, mas com um embedding falso no lugar do modelo que
precisaria ser baixado), pra continuar confiável mesmo em
ambientes restritos.

```bash
# Instala as dependências de teste (pytest, httpx) - não vão no instalador do app
pip install -r requirements-dev.txt

# Roda tudo
pytest

# Só um arquivo
pytest tests/test_self_modification.py

# Com mais detalhe
pytest -v
```

O que está coberto:

| Arquivo | O que testa |
|---|---|
| `test_licensing.py` | Licença válida, vitalícia, perto de expirar, expirada, assinatura inválida, payload adulterado, assinada por outra chave - usando um par de chaves gerado só para o teste, nunca a chave privada real |
| `test_auth_e_licenca.py` | 401 sem/com API key errada, 200 com a certa, 402 com licença inválida, `/health` e o painel sempre acessíveis |
| `test_rate_limit.py` | Limite por IP, contadores independentes por origem, bloqueio via API real, `/health` isento |
| `test_self_modification.py` | Sandbox de sintaxe, aprovação exige `approved_by`, só reverte a mudança mais recente, backup automático na aplicação E na reversão, bloqueio de path traversal/fora de `app/` |
| `test_database_concorrencia.py` | Modo WAL ativo, 20 escritas simultâneas sem erro, `busy_timeout` configurável |
| `test_conversation.py` | Contexto entre mensagens da mesma conversa, isolamento entre conversas diferentes, limite configurável, desativação |
| `test_i18n.py` | Normalização de locale, tradução de mensagens, comandos de configuração reconhecidos em português E inglês, prompts de sistema no idioma certo |
| `test_memory.py` | Pergunta indexada e resposta devolvida, distância de cosseno, IDs únicos depois de esquecer, migração da coleção antiga (uma vez só), limiar resetado na migração, chaves internas protegidas, idioma normalizado ao salvar |
| `test_pc_*.py`, `test_painel_pc.py` | Ações no computador: travas, busca, mover sem sobrescrever, desfazer, abrir sem herdar segredos, instalar com `pacman`/`flatpak`/`pkexec` sempre falsos |
| `test_intent_router.py` | Classificação cacheada, chave inexistente/resposta inválida tratadas como pergunta segura, fallback nunca quebra, desativação |

**Prova com o modelo real** (precisa do Ollama; nada é aberto, movido ou instalado de verdade):

```bash
python scripts/prova_zane.py --bloco pc --conjunto ajuste   # 70 pedidos, para melhorar descrições e travas
python scripts/prova_zane.py --bloco pc --conjunto final    # 30 pedidos, só para a medição final
```

Os testes de auto-modificação rodam contra um projeto **falso e
temporário** criado a cada teste - nunca tocam no código real do Zane.

## App desktop e instaladores

O Zane é distribuído como app desktop nativo (Windows, macOS e Linux),
construído com Electron. Quem usa baixa o instalador (`.exe`/`.dmg`/`.AppImage`/`.deb`) na página de
[Releases](https://github.com/Almonfr3y/Zane/releases), instala e abre o
Zane como qualquer outro programa - sem Docker, sem terminal, sem editar
arquivo nenhum na mão.

No primeiro start, o app confere se o Ollama está rodando (e explica como
instalar, se não estiver) e baixa o modelo de IA mostrando o progresso. A
chave da Anthropic só é pedida se o usuário escolher `motor_ia = claude`. O
app não exige licença. Os dados do usuário (banco SQLite, memória vetorial, backups,
logs) ficam numa pasta própria por usuário do sistema operacional -
acessível pelo menu "Zane" → "Abrir pasta de dados" dentro do app:

- Windows: `%APPDATA%/Zane/ZaneBackend`
- macOS: `~/Library/Application Support/Zane/ZaneBackend`
- Linux: `~/.config/Zane/ZaneBackend`

Internamente, o app sobe o mesmo backend FastAPI de sempre (via um Python
portátil embutido no instalador - quem usa não precisa ter Python
instalado) escutando só em `127.0.0.1`, numa porta local escolhida
automaticamente, e abre a janela do app apontando pra ele. Para gerar os instaladores localmente:

```bash
cd desktop
npm install
bash build-scripts/fetch-python.sh x86_64-unknown-linux-gnu   # ou outro triple
bash build-scripts/vendor-python.sh x86_64-unknown-linux-gnu
npm start          # roda em modo desenvolvimento
npm run dist:linux # gera o instalador (AppImage/deb) - mac/win têm scripts equivalentes
```

No GitHub, o workflow [`release.yml`](../.github/workflows/release.yml) faz isso nas três plataformas: ao enviar uma tag `v*` (ex.: `git tag v1.0.3 && git push origin v1.0.3`), ele gera os instaladores de Linux, Windows e macOS (Apple Silicon) e os publica numa Release. As notas da Release vêm de `docs/notas-de-versao/<tag>.md`, que precisa existir antes de a tag ser enviada.

Antes de gerar cada instalador, o hook `build-scripts/afterPack.js` confere que nenhum link simbólico do Python empacotado aponta para fora do pacote e executa esse Python importando as dependências do backend. Se algo estiver errado, o build falha em vez de publicar um instalador que não abre.

Como o app só escuta em `127.0.0.1` (nunca exposto à rede), não existe
tráfego para proteger com TLS - é sempre um processo local conversando
consigo mesmo, como qualquer app desktop.

## Estrutura do projeto

```
zane/
├── app/                     # backend Python - também o "seed" copiado pelo app desktop
│   ├── main.py              # servidor FastAPI (API HTTP, middlewares de licença/rate-limit)
│   ├── orchestrator.py      # decide: configuração, cache, memória ou motor de IA
│   ├── config.py            # configurações (editáveis por comando/voz)
│   ├── database.py          # SQLite - banco próprio do Zane
│   ├── memory.py            # memória de conhecimento (ChromaDB)
│   ├── motor_ia.py          # escolhe o motor de IA (Ollama ou Claude) pela configuração motor_ia
│   ├── ia_local.py          # cliente do Ollama: chat, status e download do modelo
│   ├── external_ai.py       # chamada ao Claude (opcional)
│   ├── self_improvement.py  # feedback -> ajuste de confiança e esquecimento
│   ├── self_critique.py     # auto-crítica antes de entregar resposta externa
│   ├── strategy.py          # ajuste automático de estratégia geral
│   ├── self_modification.py # auto-modificação de código (aprovação humana obrigatória)
│   ├── licensing.py         # validação offline de licença (Ed25519)
│   ├── auth.py              # autenticação local via API key
│   ├── rate_limit.py        # limite de requisições por IP
│   ├── web_research.py      # pesquisa na web + síntese de múltiplas fontes
│   ├── response_cache.py    # cache de respostas exatas repetidas
│   ├── conversation.py      # memória de curto prazo (contexto de conversa)
│   ├── i18n.py              # internacionalização (pt-BR / en)
│   ├── intent_router.py     # roteamento de intenção (fallback via IA, cacheado)
│   ├── pc_chat.py           # ações no computador: confere o pedido e responde
│   ├── pc_conferir.py       # travas das ações (só lê texto)
│   ├── pc_arquivos.py       # achar, criar pasta, mover e desfazer
│   ├── pc_apps.py           # abrir aplicativos e pastas
│   ├── pc_instalar.py       # instalar do repositório oficial ou do Flathub
│   ├── pc_listas.py         # última lista numerada de cada conversa
│   ├── logging_config.py    # logging estruturado (observabilidade)
│   ├── static/index.html    # painel web (carregado dentro da janela do app desktop)
│   ├── voice.py              # STT via Whisper local + TTS via Web Speech API do navegador
│   └── models.py            # esquemas da API
├── desktop/                  # app desktop (Electron)
│   ├── main.js                # processo principal: sobe o backend, abre a janela
│   ├── preload.js              # ponte segura window.zaneDesktop.* pro painel
│   ├── backend-manager.js      # spawn/health-check/restart/kill do processo Python
│   ├── first-run-copy.js       # copia app/ pro diretório de dados do usuário e troca quando VERSAO aumenta
│   ├── backup-manager.js       # backup/restore nativo (zip)
│   ├── menu.js                 # menu nativo: backup, reiniciar backend, pasta de dados
│   ├── package.json            # config do electron-builder (instaladores win/mac/linux)
│   ├── build-scripts/          # baixa/valida/instala o Python portátil (não entra no pacote)
│   ├── icons/icon.png          # ícone do app (convertido para .ico/.icns no build)
│   └── vendor/                 # Python portátil + dependências por plataforma (gitignored)
├── docs/                      # documentação detalhada
├── .github/workflows/         # CI (testes) e release (instaladores)
├── tests/                     # suíte pytest (licença, auth, rate limit, auto-modificação)
├── pytest.ini
├── requirements.txt
├── requirements-dev.txt       # + pytest, httpx (rodar a suíte de testes)
├── requirements-voice.txt     # + openai-whisper (instalado sob demanda no app desktop)
├── .env.example                # vira o .env inicial de cada instalação
└── README.md

zane_vendor_tools/           # fora do repositório: ferramentas para emitir novas licenças
├── generate_license.py      # gera licenças assinadas (usa a chave privada)
├── private_key.b64          # chave privada - nunca vai para o Git
├── public_key.b64           # mesma chave já embutida em app/licensing.py
└── README.md
```

## O que falta plugar (próximas fases)

- Próximas camadas de auto-aprimoramento possíveis: consolidação automática
  de memórias parecidas, e (com mais cautela ainda) aplicar auto-modificações
  de código automaticamente para uma classe restrita de mudanças de baixo
  risco, sempre mantendo a aprovação humana como padrão.
- Voz (`app/voice.py`, Whisper) já funciona, mas fica de fora do
  instalador base do app desktop por padrão (ver "Comando de voz" abaixo)
  - instalável com um clique dentro do próprio app quando a pessoa quiser.
- Assinatura de código dos instaladores Windows/macOS (hoje pendente -
  sem ela, SmartScreen/Gatekeeper pedem confirmação antes de abrir).

## Próximos passos sugeridos

1. Assinar os instaladores Windows (certificado de code signing) e macOS
   (Developer ID + notarização), pra evitar avisos de SmartScreen/Gatekeeper.
2. Refinar a regra de decisão "local vs IA externa" em `orchestrator.py`
   (hoje é por padrão de frase + similaridade de memória; pode evoluir
   para o próprio Zane classificar a complexidade do pedido).
3. Decidir uma estratégia de merge/aviso para quando o instalador atualiza
   `app/` e o usuário já tem auto-modificações de código aprovadas
   localmente (hoje o app nunca sobrescreve automaticamente - ver
   "Auto-modificação de código" acima).

## Backlog (ideias para o futuro, sem data)

- **Efetuar compras.** O Zane pesquisar, montar e concluir uma compra a pedido.
  Antes de começar, definir: confirmação explícita com loja, item e valor
  final; limite de gasto; como pagar sem o Zane guardar dados do cartão; e
  proteção contra instruções escondidas em páginas e e-mails.
- **Teste rápido do modelo no PC.** Na escolha do motor de IA, o Zane rodar um
  teste curto com o modelo escolhido (tempo de resposta, se chama ferramentas
  certo) para a pessoa ver como ele se sai na máquina dela antes de decidir.
  Por enquanto a escolha é só por uma lista.
- **Alarmes e temporizador no celular.** Pedir ao Zane ("me acorda às 6h",
  "timer de 10 minutos") e o alarme ou temporizador tocar no celular. Antes de
  começar, definir: como o Zane chega ao celular (app próprio, notificação por
  um serviço como ntfy, ou integração com o relógio do Android/iPhone); se
  funciona com o PC desligado; e confirmação antes de criar.
- **Integração opcional com o WhatsApp.** Ligada só por quem quiser, para o
  Zane ler e resumir conversas e, talvez, responder. Antes de começar, definir:
  se é para ler as conversas da pessoa ou para falar com o Zane pelo WhatsApp;
  como conectar (não há API oficial para número pessoal, e os caminhos não
  oficiais têm risco de banimento; a API oficial é para empresas); quais
  conversas ele pode ver; confirmação antes de enviar qualquer mensagem; e
  proteção contra instruções escondidas nas mensagens recebidas.
- **Ações no computador: o que ficou de fora.** Abrir, buscar, mover, criar pasta e
  instalar já existem (Linux). Faltam: apagar (na lixeira) e renomear; mover vários
  arquivos ou pastas; buscar pelo conteúdo; abrir um arquivo; remover e atualizar
  programas; Windows e macOS.
- **Configurar o computador pelo chat.** A pessoa pede em português ("deixa a
  barra embaixo", "troca o wallpaper") e o Zane faz, tudo local e privado, sem
  ela precisar saber como. Três níveis, nesta ordem:
  1. **Guias locais (por onde começar).** O Zane consulta um guia offline do
     programa, o modelo escolhe só a opção e o valor, e o código confere se a
     opção existe, faz backup, mostra a mudança, aplica com confirmação e sabe
     desfazer. Primeiro o Noctalia (barra e wallpaper), depois o Hyprland.
  2. **Terminal com aprovação**, para o que não tiver guia: um comando por vez,
     mostrado e explicado antes, sem `sudo`.
  3. **Agente livre**, que investiga, edita e corrige sozinho: só com modelos
     locais ou hardware melhores que os de hoje.

  Antes de começar: testar uns 10 pedidos reais no modelo padrão, com um trecho
  de guia e sem aplicar nada, para ver se ele acerta a opção. Definir também
  como as ações só aparecem onde funcionam (Linux, Windows, macOS) e a proteção
  contra instruções escondidas em e-mails e páginas.
