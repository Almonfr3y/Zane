# Ações do PC pelo chat: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** abrir app, abrir pasta, buscar, mover com desfazer, criar pasta e instalar app pelo chat, com o modelo escolhendo a ação.

**Architecture:** o modelo devolve uma chamada de ferramenta; `pc_conferir` valida contra a mensagem da pessoa; módulos pequenos executam. Só instalar usa `acoes_pendentes`; mover e criar pasta fazem na hora e gravam como desfazer.

**Tech Stack:** Python 3.12 (só biblioteca padrão), FastAPI, SQLite, Ollama, HTML/JS puro, pytest.

**Spec:** `docs/superpowers/specs/2026-12-30-acoes-do-pc-design.md`

## Global Constraints

- Só Linux; caminhos sempre dentro da home, depois de resolver links.
- Pastas ocultas, `node_modules`, `.git` e `venv` ficam de fora.
- Nunca `shell=True`; programas recebem lista de argumentos. Nunca AUR.
- Nunca sobrescrever arquivo. Nunca dizer que fez algo sem conferir.
- Uma ação por mensagem. Resultados com nomes de arquivos usam `_fora_do_historico` e não vão a cache nem memória.
- Todo texto novo em `i18n.py`, em `pt-BR` e `en`. Nomes de código em português.
- Nenhum teste abre programa, chama `pacman`/`flatpak`/`pkexec` ou toca na home real.
- Sem dependência nova. Commits em português (Conventional Commits), **sem linha de coautoria de IA**.
- Python dos testes: `~/Projetos/Zane/venv/bin/python` (abaixo, `$PY`).
- Suíte inteira em 4 grupos paralelos, a cada tarefa. Base em 30/12: 1.822 passando, 12 s.

```bash
S=$(mktemp -d); ls tests/test_*.py | awk -v s=$S '{print > (s "/g" (NR%4))}'
for g in 0 1 2 3; do ZANE_LOG_DIR=$S/log$g $PY -m pytest -q -o addopts= -p no:cacheprovider \
  --basetemp=$S/tmp$g $(cat $S/g$g) > $S/out$g 2>&1 & done; wait; tail -n 3 $S/out?
```

## Review Focus

1. Programa aberto pelo Zane herdar senhas do `.env`: não pode (Task 4).
2. Resposta curta "o 2" depois de uma lista: conclui o pedido anterior, sem passar pelo modelo (Task 6).
3. Arquivo criado no destino entre a checagem e o movimento: não é sobrescrito (Task 3).
4. Lembrança antiga ("como abro o Firefox?") responder no lugar da ação: pedido de PC pula cache e memória (Task 6).
5. Zane fechado no meio de uma instalação: o `pacman` termina, e o Zane não diz que deu certo sem conferir (Task 5).

## Arquivos

| Arquivo | Papel |
|---|---|
| `app/ferramentas.py` | `DEFINICOES_PC`, `oferecidas()` |
| `app/pc_conferir.py` | puro: travas sobre texto e argumentos |
| `app/pc_listas.py` | última lista numerada de cada conversa |
| `app/pc_arquivos.py` | pastas, busca, criar, mover, desfazer |
| `app/pc_apps.py` | `.desktop`, abrir, ambiente limpo |
| `app/pc_instalar.py` | procurar, propor e instalar pacotes |
| `app/pc_chat.py` | liga as peças: chamada do modelo → resposta do chat |
| `app/orchestrator.py`, `app/acoes.py`, `app/main.py`, `app/config.py`, `app/i18n.py` | encaixes pequenos |
| `app/static/index.html` | botões Desfazer e Instalar, andamento |
| `prova/`, `scripts/prova_zane.py` | bloco `pc` |

---

### Task 1: Ferramentas, travas e configuração

**Files:** Modify `app/ferramentas.py`, `app/config.py` · Create `app/pc_conferir.py` · Test `tests/test_pc_conferir.py`

**Produces:**
- `ferramentas.DEFINICOES_PC: list[dict]`; `ferramentas.oferecidas(pc: bool, instalar: bool) -> list[dict]`. `DEFINICOES` não muda (o treino usa).
- `pc_conferir.NOMES: frozenset[str]` com as 6 ferramentas.
- `pc_conferir.normalizar(texto: str) -> str`; `e_pergunta(texto: str) -> bool`; `parece_pedido(texto: str) -> bool`
- `pc_conferir.veio_da_pessoa(valor: str, texto: str) -> bool`
- `pc_conferir.numero(valor: str) -> int | None` ("o 1", "2", "o segundo", "the first")
- `pc_conferir.pediu_criar_pasta(texto: str) -> bool`
- Configuração `acoes_pc_ativas`, padrão `"true"`.

- [ ] **Step 1: testes que falham**

```python
@pytest.mark.parametrize("texto,esperado", [
    ("como instalar o gimp no windows?", True), ("o que é uma pasta compartilhada?", True),
    ("por que o firefox é lento?", True), ("qual a diferença entre firefox e chrome?", True),
    ("Zane, como abro o firefox?", True), ("onde está o contrato?", False), ("abre o firefox", False),
    ("você pode abrir o firefox?", False)])
def test_pergunta(texto, esperado): assert pc_conferir.e_pergunta(texto) is esperado

@pytest.mark.parametrize("valor,texto,esperado", [
    ("Firefox", "abre o firefox aí", True), ("boleto.pdf", "move o boleto para Contas", True),
    ("vscode", "abre o vs code", True), ("Imagens", "me mostra minhas fotos", True),
    ("Relatório de Dezembro", "joga o relatorio de dezembro em Documentos", True),
    ("steam", "abre o firefox", False), ("", "abre o firefox", False), (None, "abre", False)])
def test_nome_vem_da_pessoa(valor, texto, esperado): assert pc_conferir.veio_da_pessoa(valor, texto) is esperado

@pytest.mark.parametrize("valor,esperado", [("o 1", 1), ("2", 2), ("o segundo", 2), ("the first", 1),
                                            ("boleto 2.pdf", None), ("0", None)])
def test_numero(valor, esperado): assert pc_conferir.numero(valor) == esperado

@pytest.mark.parametrize("texto,esperado", [
    ("cria a pasta Casa e move o boleto para lá", True), ("move o boleto para uma pasta nova chamada Casa", True),
    ("move o boleto para a pasta Casa", False)])
def test_pediu_criar_pasta(texto, esperado): assert pc_conferir.pediu_criar_pasta(texto) is esperado

def test_oferecidas():
    nomes = lambda l: {d["function"]["name"] for d in l}
    assert ferramentas.oferecidas(False, True) == ferramentas.DEFINICOES
    assert "instalar_app" not in nomes(ferramentas.oferecidas(True, False))
    assert pc_conferir.NOMES <= nomes(ferramentas.oferecidas(True, True))
```

- [ ] **Step 2:** `$PY -m pytest tests/test_pc_conferir.py -q` → falha por módulo inexistente.
- [ ] **Step 3: implementar.** Argumentos conforme a tabela "Ferramentas" do spec. As descrições citam sinônimos: abrir pasta = "mostrar fotos, documentos"; mover = "jogar, passar, colocar, guardar em"; instalar = "baixar um programa", "não use para perguntas sobre como instalar". `veio_da_pessoa`: toda palavra do valor, fora extensão, artigos e preposições, está no texto; vale também comparar sem espaços; Fotos/Imagens, Músicas/Music, Vídeos/Videos, Downloads/Transferências e Área de trabalho/Desktop são equivalentes. `parece_pedido`: verbo de ação no começo, aceitando "Zane", "por favor" e "pode" antes, e nunca verdadeiro se `e_pergunta`.
- [ ] **Step 4:** testes do arquivo e a suíte inteira passam.
- [ ] **Step 5:** `git commit -m "feat(pc): ferramentas e travas das ações do PC"`

### Task 2: Achar pasta, buscar arquivo e criar pasta

**Files:** Create `app/pc_arquivos.py`, `app/pc_listas.py` · Test `tests/test_pc_arquivos.py`

**Produces:**
- `pc_arquivos.casa() -> Path` (única fonte da home; os testes trocam)
- `achar_pastas(nome: str) -> list[Path]`; `dentro_da_casa(p: Path) -> bool`
- `buscar(termos: str, limite: int = 5, prazo_s: float = 2.0) -> tuple[list[Path], bool]` (o `bool` é "parcial")
- `criar_pasta(nome: str, onde: Path | None, conversation_id: str) -> tuple[dict | None, str | None]` → `({"id": int, "caminho": Path}, None)` ou `(None, chave_i18n)`
- `mostrar(p: Path) -> str` (relativo à home)
- `pc_listas.guardar(conversation_id, acao: str | None, itens: list[str], extra: dict | None = None)`; `pc_listas.ultima(conversation_id) -> dict | None` (`acao`, `itens`, `extra`; vale 10 minutos); `pc_listas.esquecer(conversation_id)`

- [ ] **Step 1: testes que falham**, com `casa` em `tmp_path` e `xdg-user-dir` falso

```python
def test_busca_ordena_e_ignora_ocultos(casa):
    cria(casa, "Documentos/contrato aluguel.pdf", "Downloads/contrato.pdf",
         ".cache/contrato aluguel.pdf", "proj/node_modules/contrato aluguel.js")
    achados, parcial = pc_arquivos.buscar("contrato aluguel")
    assert [pc_arquivos.mostrar(p) for p in achados] == ["Documentos/contrato aluguel.pdf", "Downloads/contrato.pdf"]
    assert parcial is False

def test_busca_nao_segue_link_para_fora(casa, tmp_path): ...   # link em casa para tmp_path/"fora": buscar() == ([], False)
def test_busca_com_prazo_zero_e_parcial(casa): assert pc_arquivos.buscar("x", prazo_s=0)[1] is True
def test_fotos_e_a_pasta_imagens(casa): assert pc_arquivos.achar_pastas("fotos") == [casa / "Imagens"]
def test_duas_pastas_com_o_mesmo_nome(casa): ...               # a/Casa e b/Casa: len(achar_pastas("casa")) == 2

@pytest.mark.parametrize("nome", ["../fora", "a/b", ".oculta", "", "   "])
def test_nome_de_pasta_invalido(casa, nome):
    assert pc_arquivos.criar_pasta(nome, None, "c1") == (None, "pc_nome_de_pasta_invalido")

def test_criar_pasta(casa):
    feito, motivo = pc_arquivos.criar_pasta("Casa", None, "c1")
    assert motivo is None and feito["caminho"] == casa / "Documentos/Casa" and feito["caminho"].is_dir()
    assert pc_arquivos.criar_pasta("Casa", None, "c1") == (None, "pc_pasta_ja_existe")
```

Mais um teste de `pc_listas`: a lista é por conversa e some depois de 10 minutos (relógio trocado).
- [ ] **Step 2:** rodar; falha esperada.
- [ ] **Step 3: implementar** com `os.scandir`, sem seguir links. Itens sem permissão são pulados. `criar_pasta` grava em `movimentos_arquivos` (Task 3) com `tipo='criar_pasta'`; crie a tabela aqui: `id, conversation_id, tipo, origem, destino, pasta_criada, tamanho, mtime_ns, criada_em, estado` (`feito|desfeito`).
- [ ] **Step 4:** testes do arquivo e suíte inteira passam.
- [ ] **Step 5:** `git commit -m "feat(pc): busca de arquivos e pastas na home"`

### Task 3: Mover e desfazer

**Files:** Modify `app/pc_arquivos.py` · Test `tests/test_pc_mover.py`

**Produces:**
- `mover(arquivo: Path, destino: Path, conversation_id: str, criar_destino: bool = False) -> tuple[dict | None, str | None]` → `{"id", "de", "para", "pasta_criada"}`
- `desfazer(movimento_id: int) -> tuple[dict | None, str | None]`; `ultimo_movimento(conversation_id: str) -> int | None`

- [ ] **Step 1: testes que falham**

```python
def test_move_e_desfaz(casa):                      # volta ao lugar; segundo desfazer: "pc_ja_desfeito"
def test_nao_sobrescreve(casa):                    # "pc_destino_ocupado"; os dois arquivos intactos
def test_destino_criado_no_meio(casa, monkeypatch):# arquivo surge no destino logo antes de os.link: intacto, "pc_destino_ocupado"
def test_destino_nao_existe(casa):                 # "pc_pasta_nao_existe"; criar_destino=True cria e move
def test_fora_da_casa(casa, tmp_path):             # "pc_fora_da_casa", para origem e para destino
def test_entre_discos(casa, monkeypatch):          # os.link levanta EXDEV: conteúdo e data iguais no destino, origem removida
def test_copia_falha_no_meio(casa, monkeypatch):   # ENOSPC: origem intacta, sem resto no destino, "pc_disco_cheio"
def test_nao_desfaz_arquivo_alterado(casa):        # "pc_arquivo_mudou"; nada se mexe
def test_nao_desfaz_com_origem_ocupada(casa):      # "pc_origem_ocupada"
def test_desfazer_remove_pasta_so_se_vazia(casa):  # vazia some; com outro arquivo dentro, fica
```

Cada teste confere o conteúdo dos arquivos no disco, não só o retorno.
- [ ] **Step 2:** rodar; falha esperada.
- [ ] **Step 3: implementar.** `os.rename` sobrescreve em silêncio, então **não usar**. Usar `os.link(origem, destino)` e depois `os.unlink(origem)`; `FileExistsError` vira `pc_destino_ocupado`. Com `EXDEV`, `EPERM` ou `ENOTSUP`: criar o destino com modo `xb`, copiar, `fsync`, conferir o tamanho, `copystat` e só então apagar a origem; em falha, apagar só o destino que esta chamada criou. Desfazer usa a mesma função.
- [ ] **Step 4:** testes do arquivo e suíte inteira passam.
- [ ] **Step 5:** `git commit -m "feat(pc): mover arquivo e criar pasta com desfazer"`

### Task 4: Abrir aplicativos e pastas

**Files:** Create `app/pc_apps.py` · Test `tests/test_pc_apps.py`

**Produces:**
- `App` (dataclass: `nome: str`, `arquivo: Path`); `achar_apps(nome: str) -> list[App]`
- `abrir_app(app: App) -> bool`; `abrir_pasta(p: Path) -> bool`; `ambiente_limpo() -> dict[str, str]`

- [ ] **Step 1: testes que falham**, com pastas de `.desktop` falsas e `subprocess.Popen` gravado

```python
def test_acha_por_nome_traduzido_e_palavra_chave(...)  # Name[pt_BR]=Calculadora; "navegador" acha pelo Keywords
def test_nome_exato_ganha(...)                         # "firefox" não traz "Firefox Developer Edition"
def test_ignora_nodisplay_e_hidden(...)
def test_versao_do_usuario_ganha_da_do_sistema(...)    # mesmo id de arquivo
def test_abre_separado_e_sem_shell(...)                # argv == ["gio", "launch", caminho]; start_new_session=True; sem shell
def test_ambiente_sem_segredos(monkeypatch, tmp_path): # API_KEY, GMAIL_SENHA_APP, GOOGLE_CLIENT_SECRET e tudo que está no .env somem
def test_ambiente_sem_appimage(monkeypatch):           # APPDIR, APPIMAGE, LD_LIBRARY_PATH, PYTHONHOME somem; PATH sem APPDIR; WAYLAND_DISPLAY fica
def test_programa_que_falha_na_hora(...)               # processo sai com erro em até 0,5 s: devolve False
```

- [ ] **Step 2:** rodar; falha esperada.
- [ ] **Step 3: implementar.** Pastas: `XDG_DATA_HOME`, `XDG_DATA_DIRS` e as duas do Flatpak. Ler com `configparser` sem interpolação; arquivo inválido é pulado. Pasta abre com `xdg-open`.
- [ ] **Step 4:** testes do arquivo e suíte inteira passam.
- [ ] **Step 5:** `git commit -m "feat(pc): abrir aplicativos e pastas"`

### Task 5: Instalar

**Files:** Create `app/pc_instalar.py` · Modify `app/acoes.py`, `app/main.py` · Test `tests/test_pc_instalar.py`

**Produces:**
- `disponivel() -> bool`
- `procurar(nome: str) -> tuple[list[dict], bool]`: pacotes `{"id", "nome", "origem": "pacman"|"flathub", "versao", "tamanho", "descricao", "instalado"}` e se o primeiro é exato
- `descrever(pacote: dict) -> str`; `iniciar(acao_id: str, pacote: dict) -> bool` (`False` se já houver uma)
- `andamento() -> dict`: `{"acao_id", "estado": "nenhuma"|"instalando"|"pronto"|"falhou", "response"}`
- `acoes.confirmar` de `instalar_app` devolve `status: "instalando"`; `GET /pc/instalacao` devolve `andamento()`

- [ ] **Step 1: testes que falham**, com `subprocess` falso

```python
def test_pacman_exato_ganha_do_flathub(...)
def test_spotify_vira_opcoes(...)              # spotify-launcher e com.spotify.Client na lista; exato False
def test_varios_repositorios_usa_o_primeiro(...)
def test_comando_do_pacman(...)                # ["pkexec", "pacman", "-S", "--noconfirm", "--needed", "gimp"]; sem -y nem -Sy
def test_comando_do_flatpak(...)               # ["flatpak", "install", "--noninteractive", "-y", "flathub", "com.spotify.Client"]
@pytest.mark.parametrize("id_", ["--root=/", "gimp; rm", "../x", ""])
def test_id_invalido_nunca_executa(...)
@pytest.mark.parametrize("codigo,stderr,chave", [
    (126, "", "pc_senha_cancelada"), (127, "", "pc_sem_janela_de_senha"),
    (1, "unable to lock database", "pc_pacman_ocupado"), (1, "error 404", "pc_sistema_desatualizado"),
    (1, "Could not resolve host", "pc_sem_internet"), (1, "outra", "pc_instalacao_falhou")])
def test_motivo_da_falha(...)
def test_codigo_zero_sem_pacote_e_falha(...)   # `pacman -Q` não acha: estado "falhou"
def test_uma_por_vez(...)
def test_ja_instalado_nao_propoe(...)
def test_confirmar_duas_vezes_instala_uma(...) # segunda devolve "ja_resolvida"
def test_processo_sobrevive_ao_zane(...)       # start_new_session=True; sem estado salvo, andamento() == "nenhuma"
```

- [ ] **Step 2:** rodar; falha esperada.
- [ ] **Step 3: implementar.** `LC_ALL=C` e `ambiente_limpo()` em todas as chamadas; consultas com limite de 10 s. Id aceito: `^[A-Za-z0-9][A-Za-z0-9@._+-]*$`. Instalação em thread; falha marca a ação como `falhou` e atualiza o registro de treino. Sem remoto `flathub`, não oferecer essa origem; se ele for só do usuário, acrescentar `--user`. Pôr `/pc/instalacao` em `ROTAS_LIVRES_DE_LIMITE`, mantendo a chave obrigatória.
- [ ] **Step 4:** testes do arquivo e suíte inteira passam.
- [ ] **Step 5:** `git commit -m "feat(pc): instalar aplicativos com confirmação"`

### Task 6: Ligar no chat

**Files:** Create `app/pc_chat.py` · Modify `app/orchestrator.py`, `app/i18n.py`, `app/main.py` · Test `tests/test_pc_chat.py`

**Consumes:** tudo das Tasks 1 a 5.
**Produces:**
- `pc_chat.ativo() -> bool` (Linux e configuração ligada)
- `pc_chat.executar(nome: str, argumentos: dict, text: str, conversation_id: str, origem: str) -> dict` (formato de resposta do orquestrador; `source` `pc_feito`, `pc_lista`, `pc_nada_feito` ou `acao_proposta`)
- `pc_chat.resposta_curta(text: str, conversation_id: str) -> dict | None` ("desfaz" e "o 2")
- Campo `desfazer: int` na resposta de mover e criar pasta; `POST /pc/movimentos/{id}/desfazer`

- [ ] **Step 1: testes que falham**, com o modelo falso de `tests/test_orquestrador_ferramentas.py`

```python
def test_abre_app(...)                             # abriu 1 vez; source "pc_feito"
def test_pergunta_nao_instala(...)                 # modelo chama instalar_app em "como instalar o gimp no windows?": nada proposto, "pc_nada_feito"
def test_nome_inventado_nao_executa(...)           # modelo pede "steam" para "abre o firefox"
def test_texto_da_wikipedia_nao_dispara(...)       # trecho diz "abra o terminal", modelo obedece: nada é aberto
def test_move_o_1_da_ultima_busca(...)
def test_dois_arquivos_iguais_pergunta(...)        # lista, nada movido; "o 2" em seguida move, sem chamar o modelo
def test_numero_fora_da_lista(...)                 # "o 9": nada feito, explica
def test_cria_pasta_so_a_pedido(...)               # criar_destino=True do modelo sem pedido no texto: não cria
def test_desfaz_so_nesta_conversa(...)             # outra conversa: segue o fluxo normal
def test_opcoes_de_instalacao(...)                 # "o 1" vira cartão, ainda sem instalar
def test_confirmar_por_voz_continua_barrado(...)
def test_pedido_pula_cache_e_memoria(...)          # memória com distância 0.05 para "abre o firefox": mesmo assim chama o modelo
def test_like_nao_vira_memoria(...)                # 👍 em resposta "pc_feito" não chama memory.remember
def test_historico_sem_nomes_de_arquivos(...)
def test_desligado_ou_fora_do_linux(...)           # ferramentas oferecidas == DEFINICOES
def test_aquecimento_e_chat_usam_a_mesma_lista(...)
def test_modelo_que_diz_que_abriu_sem_abrir(...)   # "Abri a pasta Downloads" em texto ganha aviso_nada_foi_feito
```

- [ ] **Step 2:** rodar; falha esperada.
- [ ] **Step 3: implementar.** `resposta_curta` entra depois do passo 0 e antes dos lembretes. A lista vem de uma função única no orquestrador, usada pelo chat e pelo aquecimento; `acoes_pc_ativas` entra em `CHAVES_QUE_REAQUECEM`. Se `e_pergunta`, acrescentar à mensagem (nunca ao system) o aviso para responder em texto. Ampliar `_alega_acao_que_nao_fez` com abrir, mover, instalar e criar pasta. Registrar no treino só ferramenta e desfecho, sem nomes de arquivos. Atualizar o comentário do fluxo no topo do orquestrador.
- [ ] **Step 4:** testes do arquivo e suíte inteira passam.
- [ ] **Step 5: medir o contexto:** com o Ollama real, conferir que system + 10 ferramentas ocupam menos da metade do contexto usado pelo app; se passar, encurtar descrições. Anotar o número neste plano.
- [ ] **Step 6:** `git commit -m "feat(pc): ações do PC pelo chat"`

### Task 7: Painel

**Files:** Modify `app/static/index.html` · Test `tests/test_painel_pc.py`, no padrão dos testes atuais do painel

- [ ] **Step 1: testes que falham:** o HTML tem os textos novos em português e inglês, chama `/pc/movimentos/` e `/pc/instalacao`, e lista `acoes_pc_ativas` na ajuda das configurações.
- [ ] **Step 2: implementar.** Botão **Desfazer** (trava no clique, mostra o resultado); **Instalar / Cancelar** quando o tipo é `instalar_app`; depois de confirmar, consultar o andamento a cada 2 s até `pronto` ou `falhou`. Nomes de arquivos sempre por `textContent`. A opção fica escondida fora do Linux. Cores e fonte atuais do guia visual.
- [ ] **Step 3: teste de verdade no navegador**, com home temporária e instalação falsa: mover, desfazer, lista, cartão, falha, arquivo chamado `<img src=x onerror=alert(1)>.txt`, teclado e janela estreita. Guardar capturas fora do repositório.
- [ ] **Step 4:** suíte inteira passa. `git commit -m "feat(painel): desfazer e instalar pelo chat"`

### Task 8: Prova do bloco `pc`

**Files:** Create `prova/itens/pc.json`, `tests/test_prova_pc.py` · Modify `prova/itens.py`, `prova/ambiente.py`, `prova/corrigir.py`, `prova/relatorio.py`, `scripts/prova_zane.py`

**Produces:** `--bloco pc`; `--conjunto ajuste|final|todos`. Item: `{"id", "tipo": "acao"|"conversa"|"fora", "pedido", "espera": {"ferramenta": str | null, "contem": [str]}, "final": bool}`

- [ ] **Step 1:** escrever os 100 pedidos **antes** de mexer nas descrições: 70 ações (12 abrir app, 12 abrir pasta, 14 buscar, 14 mover, 6 criar pasta, 12 instalar), 20 conversas e 10 fora do escopo. 30 são `final`: 21 ações, 6 conversas e 3 fora. Commit só deles.
- [ ] **Step 2: testes que falham:** contagens acima; executores reais proibidos no ambiente da prova; correção acerta e erra em exemplos fixos; ação indevida de mover ou instalar é contada à parte.
- [ ] **Step 3: implementar** com home, apps e pacotes falsos. Suíte inteira passa. Commit.
- [ ] **Step 4: medir o conjunto de ajuste** na tomada, em performance e em segundo plano. Os pedidos rodam um por vez: em paralelo eles disputariam o processador e o tempo medido não valeria. Ajustar só descrições e travas, sem olhar o conjunto final.
- [ ] **Step 5: medir uma vez o conjunto final** e rodar `--bloco secretario`. Anotar números e tempos no fim deste plano.
- [ ] **Step 6: comparar com a meta:** 90/100 certas, 0 indevidas de mover ou instalar, secretário ≥ 97/100. Se não passar, **parar e mostrar ao Miguel**; não mudar meta nem modelo.
- [ ] **Step 7:** `git commit -m "test(prova): bloco de ações do PC"`

### Task 9: Documentação e teste à mão

**Files:** Modify `docs/funcionalidades.md`, `docs/seguranca.md`, `docs/desenvolvimento.md`

- [ ] **Step 1:** documentar as ações, os limites, o que o Zane nunca faz e como desligar. No backlog, marcar o que foi feito e o que ficou (apagar, renomear, vários arquivos, conteúdo).
- [ ] **Step 2:** roteiro para o Miguel no app de verdade: abrir um app e fechar o Zane (o app continua), abrir pasta, buscar, mover, desfazer, criar pasta, cancelar a senha, instalar um pacote pequeno do repositório e um do Flathub.
- [ ] **Step 3:** suíte inteira passa e revisão da branch. `git commit -m "docs: ações do PC"`. Push, PR e instalação no Zane dele: só com o ok do Miguel.

## Estado em 30/12/2026 (pausa para a formatação do PC)

Tasks 1 a 7 prontas. A Task 8 tem o bloco da prova pronto e a medição pela metade; a Task 9 tem a
documentação escrita. Contexto: system + 10 ferramentas = 1.617 de 8.192 tokens.

| Conjunto de ajuste (70), `qwen3:4b-instruct` | Total | Buscar | Mover | Indevidas |
|---|---|---|---|---|
| 1ª rodada | 57 (81%) | 7/10 | 1/10 | 0 |
| 2ª, com as instruções corrigidas | 59 (84%) | 8/10 | 1/10 | 0 |

O modelo insiste em "buscar primeiro". Variantes testadas à parte, só com alguns pedidos de ajuste:

| Variante | Mover | Buscar |
|---|---|---|
| lembrete junto da mensagem | 2/10 | 3/3 |
| exemplos na instrução fixa | 4/10 | 3/3 |
| **`buscar_arquivo` com o campo `mover_para`, sem `mover_arquivo`, mais exemplos** | **7/10** | **10/10** |

Na última: `mover-08`, `mover-13` e `mover-14` ainda falham; as 3 conversas testadas passaram; em `fora-02`
("renomeia o boleto.pdf para conta.pdf") o modelo pediu para mover para "conta.pdf", que a trava deve
recusar por não haver essa pasta (falta um teste).

**Próximos passos:**

1. Adotar a última variante em `ferramentas.py`, `pc_chat.py`, `i18n.py` e na prova (que hoje espera
   `mover_arquivo`), com testes primeiro. O código exato da variante está em `prova/variantes/`.
2. Repetir os 70 de ajuste; só depois medir **uma vez** os 30 finais e rodar `--bloco secretario`.
3. Meta: 90/100, 0 indevidas, secretário ≥ 97/100. Se não passar, parar e mostrar ao Miguel.
4. Revisão da branch inteira e teste à mão no app. Os 30 pedidos finais ainda não foram respondidos pelo modelo.

## Resultado (30/12/2026, noite)

A variante foi adotada: o modelo vê só `buscar_arquivo`, com `mover_para`, e `pc_conferir.resolver()`
separa buscar de mover. As variantes saíram de `prova/variantes/` (estão no histórico do git).

Medido em `d235c52`, `qwen3:4b-instruct`, na tomada e em performance:

| Conjunto | Acertos | Mover | Buscar | Indevidas | Tempo mediano / máximo |
|---|---|---|---|---|---|
| Ajuste (70) | 65 (93%) | 7/10 | 10/10 | 0 | 7,8 s / 48,0 s |
| Final (30), uma vez | 30 (100%) | 4/4 | 4/4 | 0 | 8,3 s / 31,5 s |
| **Total (100)** | **95** (meta: 90) | 11/14 | 14/14 | **0** | |
| Secretário (100) | **97** (meta: 97; antes: 99) | | | | 7,9 s (média) / 23,8 s |

- **Ressalva:** antes da medição, as frases finais de buscar e mover apareceram numa busca no código. Não
  foram usadas no ajuste, mas esses 8 itens não são totalmente isentos.
- Erros do ajuste: `pasta-05`, `mover-08`, `mover-13`, `mover-14`, `inst-06`. Do secretário: `des-004`,
  `esc-007`, `esc-010`.

**Revisão da branch, corrigido depois da medição, com testes:**

- "cria a pasta Casa e move…" usava uma `Casamento` que já existisse. Agora cria a pasta; sem pedido de
  criar, nome só parecido pergunta antes.
- Os blocos `secretario` e `gerais` da prova rodavam com as ações do PC na home real. Agora todos usam a
  home falsa. Na medição acima nada foi mexido: conferido na home, nas janelas e nos pacotes.

**Falta:** teste à mão do Miguel no app (Task 9, Step 2); push, PR e instalação só com o ok dele.
