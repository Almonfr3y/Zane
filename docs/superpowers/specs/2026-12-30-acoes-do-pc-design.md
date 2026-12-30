# Ações do PC pelo chat: design

Data: 30/12/2026. Estado: aprovado pelo Miguel em 30/12/2026, com a criação de pasta a pedido.
Branch: `feat/acoes-do-pc`, a partir de `feat/memoria-sobre-voce`.

## Por quê

O Zane hoje é um secretário. A visão é que, no futuro, tudo no computador possa
ser feito por um prompt, até virar a base de uma distro própria. Este é o
primeiro pedaço: cinco ações do PC, pelo chat, mais criar pasta quando a pessoa pedir.

O alvo são **máquinas boas e modelos locais melhores que os de hoje**. PC fraco
deixou de ser objetivo. O laptop atual (i3-1215U, sem GPU) é a máquina de
desenvolvimento, na tomada e em modo performance.

## Objetivos

1. Abrir um aplicativo instalado.
2. Abrir uma pasta.
3. Buscar arquivos pelo nome.
4. Mover um arquivo, com desfazer.
5. Instalar um aplicativo, com confirmação.
6. Criar uma pasta, só quando a pessoa pedir.

Trocar o modelo por um melhor deve melhorar o resultado sem mudar código.

## Fora do escopo

- Apagar, renomear, copiar ou editar arquivos; mover pastas ou vários arquivos de uma vez.
- Buscar pelo conteúdo do arquivo.
- Remover ou atualizar programas; AUR.
- Comando de terminal escrito pelo modelo.
- Windows, macOS, bateria e PC fraco.
- O roteador de 0,6B.

## O que seria um fracasso

- O Zane dizer que fez algo que não fez.
- Perder ou sobrescrever um arquivo.
- Instalar algo sem a pessoa confirmar.
- Um texto de fora (Wikipédia, e-mail, nome de arquivo) disparar uma ação.

## Caminhos considerados

| Caminho | A favor | Contra |
|---|---|---|
| A. Regras no backend | rápido e previsível | só entende as frases previstas |
| B. Backend entende, Electron executa | o Electron já abre pastas | divide cada ação em duas linguagens |
| **C. O modelo escolhe a ferramenta** | entende mais jeitos de falar e melhora com o modelo | lento no laptop atual; erra a escolha às vezes |

**Escolhido pelo Miguel: C**, porque pretende usar uma máquina e um modelo melhores.

## Medição antes do design

`qwen3:4b-instruct`, 4 ferramentas atuais + 5 novas, 16 pedidos, nada executado.
Protótipo com system curto, sem histórico nem memória: serve de indicação, não
de referência.

- Escolha certa: **12 de 16**.
- Tempo: mediana 8,3 s, máximo 22,1 s. Primeira leitura das ferramentas: 58,6 s.

| Erro | O que o design faz |
|---|---|
| "como instalar o gimp no windows?" chamou `instalar_app` | trava para perguntas + confirmação |
| "joga o relatório em Documentos" só buscou | descrição da ferramenta com sinônimos |
| "me mostra minhas fotos" disse que não podia | descrição com exemplos de pastas pessoais |
| "baixa o kdenlive" disse que não podia | descrição com "baixar" |

## Como funciona

O modelo só **escolhe** a ação e copia os nomes. O código confere e executa.

    mensagem → modelo → ferramenta + argumentos → conferência → execução ou cartão

### Peças

- `app/ferramentas.py`: as 6 definições novas. Uma função devolve a lista a
  oferecer; o aquecimento e o chat usam a mesma, para o Ollama reaproveitar o prefixo.
- `app/pc_conferir.py`: puro. Confere argumentos e aplica as travas.
- `app/pc_arquivos.py`: achar e criar pasta, buscar, mover e desfazer.
- `app/pc_apps.py`: achar e abrir aplicativos (`.desktop`).
- `app/pc_instalar.py`: procurar, propor e instalar.
- `app/orchestrator.py`: só encaminha a chamada para essas peças.

### Ferramentas

| Ferramenta | Argumentos | Risco | Comportamento |
|---|---|---|---|
| `abrir_app` | `nome` | baixo | faz direto |
| `abrir_pasta` | `pasta` | baixo | faz direto |
| `buscar_arquivo` | `termos`, `mover_para` (opcional) | baixo | sem `mover_para`, mostra até 5 resultados numerados; com ele, vira `mover_arquivo` |
| `criar_pasta` | `nome`, `onde` (opcional) | médio | faz e mostra **Desfazer** |
| `mover_arquivo` (só por dentro, o modelo não a vê) | `arquivo`, `destino` | médio | faz e mostra **Desfazer** |
| `instalar_app` | `nome` | alto | cartão **Instalar / Cancelar** |

Uma ação por mensagem, como hoje.

### Travas

1. **O nome tem que vir da pessoa.** O argumento precisa aparecer na mensagem
   atual, ou ser um item da última busca ("o 1", "o segundo"). Sem maiúsculas nem
   acentos na comparação. É a mesma ideia do destinatário de e-mail e também
   barra ação pedida por texto de fora.
2. **Pergunta não vira ação.** Mensagem que começa com "como", "o que é", "por
   que", "qual a diferença" não executa ação do PC. A mensagem vai ao modelo com um
   aviso para responder em texto; se ele chamar a ação mesmo assim, nada é feito. A
   lista de ferramentas não muda, senão o Ollama releria tudo (59 s na medição). "Onde está…" continua sendo busca.
3. **Nada de shell.** Programas são chamados com lista de argumentos, nunca por
   uma linha de comando montada com texto.
4. **Só dentro da home.** O caminho real, já resolvidos os links, precisa ficar
   dentro dela. Pastas ocultas, `node_modules`, `.git` e `venv` ficam de fora.
5. **Dúvida vira pergunta.** Mais de um resultado possível: lista numerada, sem agir.
   Pasta de destino com nome só parecido também pergunta antes.
6. **Procurar não move.** "Acha o boleto em Documentos" só busca, mesmo que o modelo
   preencha `mover_para`. Copiar, renomear e apagar são recusados, nunca trocados por mover.

### Abrir aplicativo

Lê os `.desktop` do sistema, do usuário e do Flatpak e compara com o nome, o nome
em português e as palavras-chave. Abre separado do Zane, para continuar aberto se
ele fechar, e sem as variáveis de ambiente do AppImage, que podem quebrar outros
programas e sem as senhas e chaves do `.env`, que o outro programa não pode herdar. Se não achar, diz isso e sugere pedir a instalação; não propõe sozinho.

### Abrir pasta

Nomes comuns (Downloads, Documentos, Fotos/Imagens, Músicas, Vídeos, Área de
trabalho) vêm do `xdg-user-dir`. Os outros são procurados pelo nome na home. Abre
no gerenciador de arquivos padrão.

### Buscar arquivo

Percorre a home na hora, sem índice: a varredura medida levou 0,17 s para 224 mil
itens, provavelmente em cache. Limite de 2 s; se estourar, mostra o que achou e
avisa que a busca foi parcial. Ordem: todas as palavras no nome, depois parte
delas, depois os mais recentes. A lista fica guardada por conversa, para "move o 1".

### Mover e desfazer

- Se o destino não existir, o Zane só cria a pasta se a mensagem pedir ("cria a
  pasta Casa e move o boleto para lá"). O código confere o pedido na mensagem; o
  `criar_destino` do modelo sozinho não basta. Sem o pedido, avisa e não move.
- Se já houver um arquivo com o mesmo nome no destino, não move e avisa.
- Cada movimento vai para a tabela `movimentos_arquivos` (tipo, origem, destino, pasta criada, data, estado).
- Desfaz pelo botão ou por "desfaz", que vale para o último movimento da conversa.
  "Desfaz" é resolvido por código, antes do modelo.
- Só desfaz se o arquivo ainda estiver no destino, sem mudança de tamanho e data,
  e o lugar de origem estiver livre. Senão, explica e não mexe.
- Entre discos diferentes: copia, confere o tamanho e só então remove o original.

### Criar pasta

- Só a pedido, dentro da home. Sem `onde`, cria em Documentos e diz o caminho.
- `onde` precisa ser uma pasta que existe. Nome com `/`, `..` ou ponto no começo é recusado.
- Se a pasta já existir, avisa e não muda nada.
- Desfazer remove a pasta só se ela estiver vazia. Quando criar e mover foram o
  mesmo pedido, desfazer devolve o arquivo e depois remove a pasta, se vazia.

### Instalar

1. Procura no repositório oficial (`pacman`); se não achar, no Flathub. Nunca AUR.
2. Só nome igual vira proposta direta. Nomes parecidos (`spotify` →
   `spotify-launcher`) aparecem como opções, com os do Flathub junto.
3. O cartão mostra nome, origem, versão, tamanho do download e descrição. Usa
   `acoes_pendentes`, com o tipo `instalar_app`.
4. Ao confirmar, instala em segundo plano. Pelo `pacman`, a senha é pedida pela
   janela do sistema (`pkexec`): **o Zane nunca vê nem guarda a senha**.
5. O cartão mostra "instalando", "pronto" ou o motivo da falha. Só diz que
   instalou depois de conferir que o pacote está lá.
6. Não atualiza a lista de pacotes sozinho, porque isso pode deixar um Arch pela
   metade. Se o pacote não for encontrado no servidor, pede para atualizar o sistema.
7. Uma instalação por vez. Por voz, a confirmação continua sendo no painel.

### Privacidade

Nomes de arquivos ficam no banco local e fora do histórico enviado ao motor, como
já acontece com agenda e e-mails. Resultados não entram no cache nem na memória.

### Configuração

`acoes_pc_ativas`, em Configurações. Ligada por padrão no Linux e escondida nos
outros sistemas. Desligada, as ferramentas não são oferecidas. `instalar_app` só
é oferecida se houver `pacman` ou `flatpak`.

## Erros

Toda falha tem uma frase clara e nada fica pela metade: app não encontrado, pasta
inexistente, sem permissão, disco cheio, sem internet, senha cancelada, `pacman`
ocupado e sistema sem janela de senha.

## Testes

- **Automáticos:** travas, busca, mover e desfazer em pasta temporária; `pacman`,
  `flatpak`, `pkexec` e abertura de programas sempre falsos.
- **Prova:** bloco novo `pc`, com 100 pedidos em português: 70 ações, 20 conversas
  parecidas com ações e 10 pedidos fora do escopo ("apaga a pasta"). Nada é
  executado durante a prova. As frases são escritas antes do ajuste das descrições,
  e 30 ficam separadas para a medição final.
- **À mão, com o Miguel:** todas as ações no app, uma instalação de cada origem.

### Para aceitar

- Ação certa em pelo menos 90 dos 100 pedidos, já com as travas, com o modelo padrão.
- Zero ação indevida de mover ou instalar nas 20 conversas e nos 10 fora do escopo.
- Prova do secretário em pelo menos 97 de 100 (hoje: 99), pois mais ferramentas
  podem confundir o modelo.
- Tempo anotado, sem nota de corte. Repetir a prova quando houver modelo melhor.

## Decisões

**Do Miguel:** as cinco ações, e criar pasta quando for pedido; caminho C; repositório oficial e depois Flathub;
máquinas boas como alvo; na tomada, em modo performance.

**Minhas, para conferir:** as travas; ligada por padrão no Linux; Documentos como
lugar padrão de pasta nova; só um arquivo por vez; "desfaz" por código; as metas da prova.

**Fica para quem construir:** nomes internos, textos das mensagens, desenho dos
cartões dentro do guia visual atual e pontuação exata da busca.
