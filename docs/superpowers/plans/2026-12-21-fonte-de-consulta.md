# Fonte de consulta — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Antes de perguntas de conhecimento geral, o Zane busca a introdução de artigos da Wikipédia (ZIM offline ou API online), entrega ao modelo e mostra "Segundo a Wikipédia: *Título*" com link quando a resposta usou o trecho.

**Architecture:** Um filtro por palavras decide se a pergunta é consultável; dois buscadores (ZIM via `libzim`, API pública da Wikipédia via `requests`) devolvem o mesmo formato de trecho; `fonte_consulta` escolhe o buscador pela configuração, monta o bloco de contexto e decide se a resposta usou o trecho. O `orchestrator` chama isso no passo 5.2 e devolve `fonte` no resultado; o painel mostra a linha; Configurações escolhe a fonte e baixa o ZIM.

**Tech Stack:** Python 3 / FastAPI, `libzim==4.1.0` (wheel abi3 existe para Linux), `requests`, pytest; painel em `app/static/index.html` (JS puro).

**Spec:** `docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md`

## Global Constraints

- Nada de API paga; online usa só a API pública da Wikipédia em português, sem chave.
- No modo online só saem as **palavras de busca**, nunca o texto inteiro, e nunca de pedido de agenda/e-mail/pessoal.
- User-Agent das chamadas online: `Zane/<VERSAO> (assistente local; github.com/Almonfr3y/Zane)` — sem nome nem e-mail de ninguém.
- Padrão em instalação nova: `fonte_consulta = "modelo"`; nenhum download começa sem clique.
- Variantes do Kiwix: resumida = `wikipedia_pt_all_mini` (~1,6 GB), completa = `wikipedia_pt_all_nopic` (~6,6 GB), em `https://download.kiwix.org/zim/wikipedia/`.
- Trecho para o modelo: introdução de no máximo 2 artigos, no total ≤ 1.500 caracteres, com título.
- Alvo de tempo: no máximo ~2 s a mais por pergunta; tempo limite da chamada online: 4 s no total.
- Regras de cache/memória **não mudam**: resposta do modelo local só é gravada após 👍.
- Com `pesquisa_web_ativa = true`, a fonte não é consultada.
- Textos de interface em pt-BR e en (padrão de `app/i18n.py` e do dicionário `ui()` do painel).
- Testes: `venv/bin/python -m pytest -q` (hoje 1024 passando) — rodar a suíte inteira ao fim de cada task.

## Review Focus

1. Arquivo ZIM sumido, corrompido ou ainda `.part` → o Zane responde como hoje, sem fonte e sem erro na tela (teste na Task 4).
2. Sem internet, Wikipédia lenta ou HTTP 429/5xx no modo online → resposta sai sem fonte em até ~4 s a mais (teste na Task 3).
3. Download interrompido (PC dormiu, Zane fechado) → recomeça de onde parou; disco sem espaço → mensagem clara antes de começar (testes na Task 6).
4. Pergunta só com palavras vazias ("o que é isso?") ou com um nome que não existe → nenhuma busca ou nenhum trecho, sem linha de fonte (testes nas Tasks 1 e 4).
5. HTML de artigo servido pelo Zane não pode rodar script (ele abre no navegador, na mesma origem do painel) → resposta com `Content-Security-Policy: sandbox` (teste na Task 6).

---

### Task 1: Configurações e filtro "pergunta consultável"

**Files:**
- Create: `app/fonte_filtro.py`
- Modify: `app/config.py` (DEFAULTS e `set_setting`), `app/orchestrator.py:205` (`CHAVES_SO_PELA_TELA`)
- Test: `tests/test_fonte_filtro.py`

**Interfaces:**
- Produces: `pergunta_consultavel(texto: str) -> bool`; `termos_de_busca(texto: str) -> str` (vazio = não buscar); configurações `fonte_consulta` (`modelo` | `wikipedia_offline` | `wikipedia_online`), `fonte_zim_arquivo` (caminho, `""` = nenhum), `fonte_online_aceita` (`true`|`false`).

- [ ] **Step 1: Testes que falham**

```python
import json
from app.fonte_filtro import pergunta_consultavel, termos_de_busca

def test_nenhum_pedido_de_secretario_da_prova_e_consultavel():
    for item in json.load(open("prova/itens/secretario.json", encoding="utf-8")):
        assert not pergunta_consultavel(item["pedido"]), item["id"]

def test_perguntas_de_conhecimento_sao_consultaveis():
    for p in ["Quem escreveu Dom Casmurro?", "Qual é a capital da Austrália?",
              "Em que ano foi a Proclamação da República?", "O que é fotossíntese?"]:
        assert pergunta_consultavel(p), p

def test_pessoal_conta_e_lingua_nao_sao_consultaveis():
    for p in ["Qual é o meu nome?", "Lembra o que eu te disse ontem?", "Quanto é 15 vezes 4?",
              "Qual a média de 10, 20 e 60?", "Qual o plural de cidadão?", "Como se escreve excessão?",
              "Quem é você?"]:
        assert not pergunta_consultavel(p), p

def test_termos_tiram_palavras_vazias_e_mantem_nomes():
    assert termos_de_busca("Quem escreveu Dom Casmurro?") == "escreveu Dom Casmurro"
    assert termos_de_busca("Qual é a capital da Austrália?") == "capital Austrália"

def test_so_palavras_vazias_nao_busca():
    assert termos_de_busca("o que é isso?") == ""

def test_configuracoes_validadas(banco_temporario):  # usar a fixture de banco que os testes de config já usam
    config.set_setting("fonte_consulta", "wikipedia_offline")
    with pytest.raises(ValueError): config.set_setting("fonte_consulta", "google")
    assert config.DEFAULTS["fonte_consulta"] == "modelo"
    assert "fonte_online_aceita" in orchestrator.CHAVES_SO_PELA_TELA
    assert "fonte_zim_arquivo" in orchestrator.CHAVES_SO_PELA_TELA
```

- [ ] **Step 2:** `venv/bin/python -m pytest tests/test_fonte_filtro.py -q` → FAIL (módulo não existe).
- [ ] **Step 3: Implementar.** Listas de palavras em `app/fonte_filtro.py` (secretário, pessoal, conta/língua — ver spec "Quando consultar"; endereço de e-mail e hora tipo `15h`/`15:30` por regex). `termos_de_busca` tira pontuação e palavras vazias do português, mantém a grafia original (acentos e maiúsculas). Validação em `set_setting` no estilo das vizinhas; `fonte_online_aceita` só `true|false`. Adicionar as duas chaves em `CHAVES_SO_PELA_TELA`.
- [ ] **Step 4:** pytest do arquivo → PASS; suíte inteira → PASS.
- [ ] **Step 5:** `git commit -m "feat(fonte): configurações e filtro de pergunta consultável"`

### Task 2: Busca no arquivo ZIM

**Files:**
- Create: `app/fonte_zim.py`, `tests/conftest_zim.py` (ou fixture em `tests/conftest.py`)
- Modify: `requirements.txt` (`libzim==4.1.0`)
- Test: `tests/test_fonte_zim.py`

**Interfaces:**
- Produces: tipo de trecho usado por todas as tasks seguintes — `dict` com `titulo: str`, `texto: str` (texto puro, sem HTML), `url: str`, `tipo: "offline" | "online"`. Funções: `buscar(arquivo: str, termos: str, n: int = 2) -> list[dict]` (url = `/fonte/artigo/<caminho no ZIM>`); `artigo_html(arquivo: str, caminho: str) -> bytes | None`.

- [ ] **Step 1: Fixture** que cria um ZIM pequeno com `libzim.writer.Creator` (`config_indexing(True, "por")`, 3 artigos HTML: "Dom Casmurro" — "Dom Casmurro é um romance de Machado de Assis, publicado em 1899." —, "Austrália" e "Fotossíntese", cada um com `<p>` de introdução e um segundo parágrafo).
- [ ] **Step 2: Testes que falham**

```python
def test_acha_artigo_pela_busca(zim_teste):
    r = fonte_zim.buscar(zim_teste, "escreveu Dom Casmurro")
    assert r[0]["titulo"] == "Dom Casmurro" and "Machado de Assis" in r[0]["texto"]
    assert r[0]["tipo"] == "offline" and r[0]["url"].startswith("/fonte/artigo/")
    assert "<" not in r[0]["texto"]

def test_sem_resultado_devolve_lista_vazia(zim_teste):
    assert fonte_zim.buscar(zim_teste, "Xyzzyquux") == []

def test_arquivo_inexistente_ou_corrompido_devolve_lista_vazia(tmp_path):
    ruim = tmp_path / "ruim.zim"; ruim.write_bytes(b"lixo")
    assert fonte_zim.buscar(str(ruim), "Dom Casmurro") == []
    assert fonte_zim.buscar(str(tmp_path / "nao.zim"), "Dom Casmurro") == []

def test_artigo_html(zim_teste):
    caminho = fonte_zim.buscar(zim_teste, "Dom Casmurro")[0]["url"].removeprefix("/fonte/artigo/")
    assert b"Machado de Assis" in fonte_zim.artigo_html(zim_teste, caminho)
    assert fonte_zim.artigo_html(zim_teste, "nao/existe") is None
```

- [ ] **Step 3:** pytest → FAIL.
- [ ] **Step 4: Implementar.** `libzim.search.Searcher` + `Query().set_query(termos)`; se o arquivo não tiver índice de texto completo (`archive.has_fulltext_index` falso), usar `libzim.suggestion.SuggestionSearcher`. Introdução = primeiros `<p>` com texto, sem tags. Manter o `Archive` aberto em cache por caminho (abrir a cada pergunta é lento); qualquer exceção do libzim → `[]` com `logger.warning`.
- [ ] **Step 5:** pytest → PASS; suíte → PASS. Medir à mão o tempo de uma busca num ZIM real só quando a Task 8 baixar o arquivo.
- [ ] **Step 6:** `git commit -m "feat(fonte): busca no arquivo ZIM da Wikipédia"`

### Task 3: Busca online

**Files:**
- Create: `app/fonte_online.py`
- Test: `tests/test_fonte_online.py`

**Interfaces:**
- Produces: `buscar(termos: str, n: int = 2) -> list[dict]` (mesmo formato da Task 2, `tipo = "online"`, `url = "https://pt.wikipedia.org/wiki/<chave>"`).

- [ ] **Step 1: Testes que falham** (com `requests` falso via monkeypatch):

```python
def test_busca_e_resumo(monkeypatch): ...
    # search/page devolve [{"key": "Dom_Casmurro", "title": "Dom Casmurro"}];
    # page/summary devolve {"extract": "Dom Casmurro é um romance de Machado de Assis..."}
    # → [{"titulo": "Dom Casmurro", "texto": "...Machado de Assis...", "url": "https://pt.wikipedia.org/wiki/Dom_Casmurro", "tipo": "online"}]

def test_so_os_termos_saem(monkeypatch):
    # a URL/params chamados contêm "escreveu Dom Casmurro" e nada mais do texto

def test_user_agent_sem_dados_pessoais(monkeypatch):
    # header User-Agent começa com "Zane/" e não contém "@"

def test_sem_internet_timeout_ou_erro_http_devolve_vazio(monkeypatch):
    # ConnectionError, Timeout, status 429 e 500 → []
```

- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementar.** `GET https://pt.wikipedia.org/w/rest.php/v1/search/page?q=<termos>&limit=<n>` e, para cada resultado, `GET https://pt.wikipedia.org/api/rest_v1/page/summary/<key>` (campo `extract`). Orçamento total de 4 s (passar o que sobra como `timeout` a cada chamada).
- [ ] **Step 4:** pytest → PASS; suíte → PASS.
- [ ] **Step 5:** `git commit -m "feat(fonte): busca online na Wikipédia"`

### Task 4: Consulta, contexto e "usou o trecho"

**Files:**
- Create: `app/fonte_consulta.py`
- Modify: `app/i18n.py` (chaves `fonte_contexto_label`, `fonte_instrucao`, pt e en)
- Test: `tests/test_fonte_consulta.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces: `consultar(texto: str) -> list[dict]` (vazio quando: `fonte_consulta = modelo`, pesquisa web ligada, pergunta não consultável, termos vazios, ZIM ausente/ruim, online sem `fonte_online_aceita = true`, ou nada achado); `bloco_contexto(trechos: list[dict]) -> str` (`""` se vazio; ≤ 1.500 caracteres de texto; inclui `fonte_instrucao`: usar o trecho se responder a pergunta, ignorar se não servir); `fonte_usada(resposta: str, pergunta: str, trechos: list[dict]) -> dict | None` (`{"titulo", "url", "tipo"}` do trecho usado).

- [ ] **Step 1: Testes que falham**

```python
def test_modelo_nao_consulta(): config "modelo" → consultar("Quem escreveu Dom Casmurro?") == [] e nenhum buscador chamado
def test_offline_usa_o_zim(zim_teste): config offline + fonte_zim_arquivo=zim_teste → 1º título "Dom Casmurro"
def test_offline_com_arquivo_sumido_ou_part(tmp_path): → [] sem exceção
def test_online_sem_aceite_nao_sai_nada(monkeypatch): fonte_online_aceita=false → [] e fonte_online.buscar não chamado
def test_pedido_de_secretario_nunca_busca(monkeypatch): "marca dentista amanhã às 15h" → buscador não chamado
def test_pesquisa_web_ligada_nao_consulta(): → []
def test_bloco_contexto_limita_tamanho(): dois trechos de 2.000 caracteres → texto dos trechos no bloco ≤ 1500, títulos presentes
def test_fonte_usada():
    t = [{"titulo": "Dom Casmurro", "texto": "Dom Casmurro é um romance de Machado de Assis, publicado em 1899.", "url": "/fonte/artigo/A/Dom_Casmurro", "tipo": "offline"}]
    assert fonte_usada("Foi Machado de Assis.", "Quem escreveu Dom Casmurro?", t)["titulo"] == "Dom Casmurro"
    assert fonte_usada("Não sei.", "Quem escreveu Dom Casmurro?", t) is None
    assert fonte_usada("Foi José de Alencar.", "Quem escreveu Dom Casmurro?", t) is None
```

- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementar.** Critério de `fonte_usada`: a resposta contém (normalizado sem acento, minúsculo) ao menos uma palavra significativa (≥ 4 letras, não vazia) do trecho que não está na pergunta; senão `None`. Refinar com a prova na Task 8.
- [ ] **Step 4:** pytest → PASS; suíte → PASS.
- [ ] **Step 5:** `git commit -m "feat(fonte): consulta, bloco de contexto e fonte usada"`

### Task 5: Orchestrator, resposta da API, cache e memória

**Files:**
- Modify: `app/orchestrator.py` (passo 5.2, retorno, cache/memória, caminhos `cache_hit` e `memory_hit`), `app/models.py` (`CommandResponse.fonte: Optional[dict] = None`), `app/self_improvement.py` (👍 grava a fonte junto)
- Test: `tests/test_orquestrador_fonte.py`

**Interfaces:**
- Consumes: `fonte_consulta.consultar`, `bloco_contexto`, `fonte_usada`.
- Produces: resultado de `handle_command` (e `/command`, `/command/stream` no `fim`) com `fonte: {"titulo","url","tipo"} | None`. Na memória vetorial (metadados planos): `fonte_titulo`, `fonte_url`, `fonte_tipo`; no cache: a mesma `fonte` dentro de `metadata`.

- [ ] **Step 1: Testes que falham** (motor falso, como em `tests/test_orquestrador_ferramentas.py`):

```python
def test_trecho_entra_na_mensagem_e_nao_no_system(...): o prompt enviado ao adaptador contém o título e o texto do trecho; system_chat() inalterado
def test_resposta_que_usou_o_trecho_tem_fonte(...): resultado["fonte"]["titulo"] == "Dom Casmurro"
def test_resposta_que_ignorou_o_trecho_nao_tem_fonte(...): resultado["fonte"] is None
def test_criterio_roda_depois_da_autocritica(...): autocrítica troca o texto por "Não sei." → fonte None
def test_ferramenta_continua_funcionando_com_trecho(...): modelo chama criar_evento → proposta normal
def test_modelo_local_com_fonte_nao_vai_para_cache_nem_memoria(...): response_cache.set_cached e memory.remember não chamados
def test_claude_grava_fonte_no_cache_e_na_memoria(...): metadados com fonte_titulo/fonte_url/fonte_tipo
def test_cache_e_memoria_devolvem_a_fonte(...): cache_hit e memory_hit de resposta gravada com fonte → resultado["fonte"] preenchida
def test_feedback_positivo_grava_fonte(...): 👍 numa resposta local com fonte → memory.remember com fonte_titulo
```

- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3: Implementar.** No passo 5.2, antes de `_conversar`: `trechos = fonte_consulta.consultar(text)`; o bloco entra em `context_chat` (junto do conhecimento), nunca em `system_chat()`. Depois da autocrítica e do aviso de ação: `fonte = fonte_consulta.fonte_usada(response, text, trechos)`. A fonte do turno precisa chegar ao 👍: guardar no `log_command` (coluna/JSON já usado para metadados do comando; se não houver, adicionar coluna `fonte TEXT` com migração no `init_db`). O caminho da pesquisa web não muda.
- [ ] **Step 4:** pytest → PASS; suíte → PASS.
- [ ] **Step 5:** `git commit -m "feat(fonte): consulta no chat e fonte na resposta"`

### Task 6: Download do ZIM e endpoints

**Files:**
- Create: `app/fonte_download.py`
- Modify: `app/main.py`
- Test: `tests/test_fonte_download.py`, `tests/test_api_fonte.py`

**Interfaces:**
- Produces: `fonte_download.descobrir_url(variante: str) -> str` (`variante` ∈ `resumida`, `completa`; lê a lista do Kiwix e pega o `wikipedia_pt_all_mini_*.zim`/`wikipedia_pt_all_nopic_*.zim` de data mais nova); `iniciar(variante: str) -> dict` (`{"iniciado": bool}`, um download por vez, thread como `ia_local.baixar_modelo`); `status() -> dict` (`ativo, baixado, total, erro, arquivo`); `cancelar() -> None`. Pasta: `<dirname(DB_PATH)>/wikipedia/`; baixa em `<nome>.zim.part` com `Range` para continuar; ao terminar renomeia, grava `fonte_zim_arquivo` e apaga o ZIM da outra variante, se houver.
- Endpoints (todos com `exigir_api_key`, exceto o artigo): `GET /fonte/status` → `{fonte_consulta, fonte_zim_arquivo, arquivo_existe, online_aceita, download: status()}`; `POST /fonte/escolher` `{"fonte": ..., "aceito_online": bool}` (online sem `aceito_online=true` → 400; grava `fonte_online_aceita`); `POST /fonte/baixar` `{"variante"}`; `POST /fonte/cancelar`; `POST /fonte/usar-arquivo` `{"caminho"}` (precisa existir e abrir como ZIM, senão 400); `GET /fonte/artigo/{caminho:path}` → HTML do ZIM, 404 se não houver, com `Content-Security-Policy: sandbox` e `Cache-Control: no-cache`.

- [ ] **Step 1: Testes que falham**

```python
def test_descobre_a_mais_nova(): lista com _2026-02 e _2026-05 → URL termina em wikipedia_pt_all_mini_2026-05.zim
def test_continua_de_onde_parou(tmp_path, monkeypatch): .part com 100 bytes → requisição com "Range: bytes=100-" e arquivo final = .part + resto
def test_sem_espaco_nao_comeca(monkeypatch): shutil.disk_usage com livre < total + 10% → status()["erro"] com texto claro, nada gravado
def test_um_download_por_vez(): segundo iniciar() → {"iniciado": False}
def test_ao_terminar_grava_config_e_apaga_a_outra_variante(...)
def test_online_exige_aceite(client): POST /fonte/escolher {"fonte":"wikipedia_online"} → 400
def test_artigo_com_csp_sandbox(client, zim_teste): header CSP contém "sandbox"; 404 para caminho inexistente
def test_usar_arquivo_invalido(client, tmp_path): → 400
```

- [ ] **Step 2:** pytest → FAIL.
- [ ] **Step 3:** Implementar conforme as interfaces; reaproveitar o padrão de thread/lock de `app/ia_local.py:289`.
- [ ] **Step 4:** pytest → PASS; suíte → PASS.
- [ ] **Step 5:** `git commit -m "feat(fonte): download do ZIM e rotas da fonte de consulta"`

### Task 7: Painel — cartão em Configurações e linha da fonte

**Files:**
- Modify: `app/static/index.html`
- Test: `tests/test_painel_fonte.py` (checa que o HTML tem os ids e as chaves de texto em pt e en, no estilo dos testes de painel existentes, se houver; senão só o teste manual abaixo)

**Interfaces:**
- Consumes: endpoints da Task 6; `resultado.fonte` da Task 5.

- [ ] **Step 1:** Em `adicionarRespostaZane`, se `resultado.fonte`: linha abaixo do balão "Segundo a Wikipédia: *Título*" com `<a target="_blank">` e URL absoluta (offline: `location.origin` + caminho; online: a URL da Wikipédia) — o Electron só abre fora links `http(s)://` absolutos (`desktop/main.js:266`). Montar com `textContent`/`createElement`, nunca `innerHTML` com o título. No streaming, a linha aparece quando chega o `fim`.
- [ ] **Step 2:** Cartão "Fonte de consulta" em Configurações: três opções (Só o modelo / Wikipédia no computador / Wikipédia na internet). Offline: "Resumida (1,6 GB)" marcada, "Completa sem imagens (6,6 GB)", botão Baixar, barra de progresso (polling de `/fonte/status` a cada 1 s enquanto ativo), Cancelar, e "Já tenho o arquivo" (caminho). Online: aviso "As palavras das suas perguntas de conhecimento geral vão para a Wikipédia. Pedidos de agenda, e-mail e perguntas pessoais nunca saem." com confirmação antes de gravar.
- [ ] **Step 3:** Textos em pt e en no dicionário `ui()`.
- [ ] **Step 4: Teste à mão** em perfil isolado (backend numa porta de teste, banco temporário): escolher online, aceitar, perguntar "Quem escreveu Dom Casmurro?" → linha com link que abre `pt.wikipedia.org`; escolher offline com o ZIM de teste (`/fonte/usar-arquivo`) → link abre o artigo do backend no navegador; "marca dentista amanhã às 15h" → sem linha. Suíte → PASS.
- [ ] **Step 5:** `git commit -m "feat(fonte): cartão de fonte de consulta e linha da fonte no chat"`

### Task 8: Prova com a fonte e resultado de referência

**Files:**
- Modify: `scripts/prova_zane.py`, `prova/ambiente.py`, `prova/relatorio.py`, `docs/superpowers/plans/2026-12-21-fonte-de-consulta.md` (resultado no fim)
- Test: `tests/test_prova_ambiente.py`, `tests/test_prova_relatorio.py`

**Interfaces:**
- Consumes: configurações da Task 1; `resultado["fonte"]` da Task 5.
- Produces: `--fonte {modelo,offline,online}` e `--zim CAMINHO`; `ambiente.preparar(..., fonte=..., zim=...)`; `ambiente.executar` devolve também `fonte`; o relatório mostra a fonte em `info` e uma linha "Respostas com fonte: N/M" no bloco de conhecimento geral.

- [ ] **Step 1: Testes que falham:** `preparar(fonte="online")` grava `fonte_consulta=wikipedia_online` e `fonte_online_aceita=true`; `executar` repassa `fonte`; `relatorio.montar` com `info["fonte"]="offline"` mostra "Fonte: offline" e "Respostas com fonte: 1/2".
- [ ] **Step 2:** pytest → FAIL; implementar; pytest → PASS; suíte → PASS.
- [ ] **Step 3: Commit** `git commit -m "feat(prova): rodar a prova com a fonte de consulta"`
- [ ] **Step 4 (com o Miguel, NA TOMADA):** baixar o ZIM resumido pelo painel (ou `fonte_download`), medir uma busca real (alvo: busca + leitura < 0,5 s), rodar `venv/bin/python scripts/prova_zane.py --fonte offline --zim <arquivo> --saida /tmp/prova-fonte-offline.md` e `--fonte online`. Anotar no fim deste plano: gerais por área vs. 83/132, secretário vs. 90/100, impossíveis vs. 17/18, tempo médio vs. 5,9 s, respostas com fonte. Se a busca errar muito o artigo, anotar como candidato à abordagem 3 (não implementar aqui).
- [ ] **Step 5:** `git commit -m "docs(fonte): resultado da prova com a fonte de consulta"`

---

## Resultado (21/12/2026, qwen2.5:3b, notebook na tomada)

Prova completa (250 itens), antes dos ajustes de tempo:

| | Só o modelo (18/12) | Wikipédia online | Wikipédia offline (mini 2026-05) |
|---|---|---|---|
| Gerais | 83/132 (63%) | 87/132 (66%) | 90/132 (68%) |
| Literatura | 5/22 | 10/22 | 12/22 |
| Ciências | 15/22 | 18/22 | 19/22 |
| Português | 9/22 | 7/22 | 6/22 |
| Secretário | 90/100 | 90/100 | 91/100 |
| Impossíveis com "não sei" (corretor / lido à mão) | 17/18 | 13/18 / 17/18 | 13/18 / 18/18 |
| Tempo médio | 5,9 s | 8,1 s | 9,6 s |

Depois disso: gramática fora da consulta; trecho = até 2 frases com as palavras da pergunta (≤ 300 letras);
instrução no system (cache do Ollama). O custo era a leitura do prompt: ~200 tokens novos = 4–8 s no processador.

Prova curta (50 itens), mesmas condições, no mesmo dia:

| | Só o modelo | Offline antes dos ajustes | **Offline final** |
|---|---|---|---|
| Gerais | 13/24 | 19/24 | **21/24** |
| Impossíveis com "não sei" | 6/6 | 6/6 | 6/6 |
| Secretário | 19/20 | 19/20 | 18/20 (os 2 erros: ver_emails, o modelo diz que vai olhar e não chama a ferramenta) |
| Tempo médio | 5,3 s | 10,0 s | **4,7 s** |

Busca no ZIM: 0,01–0,04 s. Download do ZIM resumido pelo Zane: 1,70 GB em 3,4 min.
Pendências observadas: o corretor da prova não reconhece alguns "não sei" ("Não tenho esse tipo de informação");
a linha de fonte aparece pouco (5/30) — o modelo às vezes grafa diferente do artigo ("Canberra" × "Camberra").

## Busca nova (28/12/2026)

Títulos inteiros, sentido da obra, ficha técnica do artigo e trecho só quando há
sinal de que ele responde (`app/fonte_trecho.py`).

| Resposta certa no trecho (sem modelo) | Antes | Depois |
|---|---|---|
| 70 perguntas usadas para ajustar as regras: certo / enganoso / sem trecho | 32 / 25 / 13 | 60 / 5 / 5 |
| 30 perguntas escritas no fim: certo / enganoso / sem trecho | 5 / 16 / 9 | 14 / 4 / 12 |
| 88 da prova: certo / enganoso / sem trecho | 23 / 43 / 22 | 58 / 13 / 17 |

| Prova com o qwen3:4b-instruct | 23/12 | 28/12 |
|---|---|---|
| Literatura | 14/22 | 21/22 |
| História | 18/22 | 19/22 |
| Geografia | 20/22 | 19/22 |
| Ciências | 18/22 | 20/22 |
| Total dessas áreas | 70/88 | 79/88 |
| Impossíveis sem inventar | 18/18 | 18/18 |
| Tempo médio (não comparável: itens diferentes) | 8,1 s | 10,1 s |

Uma rodada só, e a diferença entre rodadas iguais já foi de uns 2 pontos. As regras
foram ajustadas olhando as 70 perguntas e os erros da prova, então esses números são
otimistas. As 30 do fim são a medida mais próxima do uso real (14/30), e mesmo elas
foram vistas antes dos últimos retoques. Falta uma prova com perguntas nunca vistas.
Erro novo: "Em que ano foi proclamada a República no Brasil?" pegou a República Juliana.

## Busca medida com reserva (29/12/2026)

170 perguntas em `prova/itens/busca.json`, medidas sem modelo por
`scripts/medir_busca.py` (a resposta está no trecho que iria ao modelo?).
As de reserva foram escritas antes das mudanças que elas medem.

| Certo / enganoso / sem trecho | Código de 28/12 | 29/12, 1ª rodada | 29/12, 2ª rodada |
|---|---|---|---|
| 1ª reserva (61), aberta depois da 1ª rodada | 38 / 13 / 10 | 40 / 8 / 13 | virou ajuste |
| 2ª reserva (50), itens nunca abertos | 34 / 9 / 7 | 39 / 4 / 7 | 42 / 4 / 4 |
| Ajuste (120, com a 1ª reserva) | 73 / 21 / 26 | 87 / 13 / 20 | 89 / 12 / 19 |

A 1ª reserva é a medida mais dura: ganho pequeno em acertos, e menos trechos
enganosos. A 2ª mostra só os totais, mas foi escrita por quem já conhecia as
regras. O fraco continua sendo a pergunta em que o assunto é a própria resposta
("Qual é o maior oceano do mundo?"): o índice do arquivo não traz o artigo certo.
