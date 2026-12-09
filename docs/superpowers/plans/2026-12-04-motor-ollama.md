# Motor de IA local com Ollama: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** O Zane responde com um modelo local via Ollama por padrão, com o Claude como opção, e guia o usuário na instalação do Ollama e no download do modelo.

**Architecture:** `app/ia_local.py` fala HTTP com o Ollama (`requests`). `app/motor_ia.py` escolhe entre esse cliente e o `app/external_ai.py` (Claude), lendo a configuração `motor_ia`. Todo código que hoje chama `external_ai.ask_external_ai` passa a chamar `motor_ia.perguntar`. A API e o painel ganham o estado do Ollama e o download do modelo.

**Tech Stack:** Python 3.12, FastAPI, requests, SQLite, pytest; painel em HTML único com JS puro.

**Spec:** `docs/superpowers/specs/2026-12-04-motor-ollama-design.md`

## Global Constraints

- Com `motor_ia=ollama`, o código **nunca** chama a Anthropic, nem como reserva depois de um erro.
- Nenhuma dependência nova no `requirements.txt`.
- Modelo padrão: `qwen2.5:3b`. Endereço: variável `OLLAMA_URL`, padrão `http://localhost:11434`.
- Chamada de chat: `POST /api/chat`, `stream: false`, `options.num_predict = 1024`, `options.num_ctx = 8192`. Timeouts: 5 s para conectar, 300 s para a resposta.
- Os testes rodam 100% offline: o Ollama e o Claude são sempre simulados.
- Todo texto visível ao usuário passa pelo i18n (`app/i18n.py`), em pt-BR e en.
- Commits no padrão Conventional Commits em português, **sem** linha de coautoria.
- Rodar a suíte inteira (`venv/bin/python -m pytest -q`) ao fim de cada tarefa, e não só no fim do plano.

## Review Focus

1. **`motor_ia` com valor inválido ou capitalização diferente por comando** ("configure motor_ia para Claude", "… para gpt"). O esperado é normalizar para minúsculas e, se o valor for inválido, responder no chat com uma mensagem clara, sem erro 500. Hoje um `ValueError` de `set_setting` no orquestrador vira 500. Teste na Tarefa 4.
2. **`modelo_ollama` trocado para um modelo não baixado.** O chat deve responder "modelo não baixado: abra o painel", e o status deve mostrar `modelo_baixado: false` para esse modelo. Testes nas Tarefas 1 e 4.
3. **O Ollama cai no meio do download.** O status deve mostrar o erro com `ativo: false`, e um novo pedido de download deve recomeçar. Teste na Tarefa 1.
4. **O modelo devolve resposta vazia.** Não pode virar memória vazia. Deve ser tratado como erro do motor. Teste na Tarefa 1.
5. **Nome de modelo sem tag** (por exemplo `llama3`, que o Ollama lista como `llama3:latest`). O status deve reconhecer o modelo como baixado. Teste na Tarefa 1.

---

### Task 0: Ambiente de desenvolvimento

O PC não tem `python3.12` no sistema (o sistema usa 3.14, sem wheels para o chromadb). Use o Python 3.12 portátil que já existe em `desktop/vendor/`.

- [ ] **Passo 1: Criar o venv e instalar as dependências**

Run: `desktop/vendor/linux-x64/python/bin/python3 -m venv venv && venv/bin/pip install -r requirements-dev.txt`
Expected: termina sem erro. `venv/` já está no `.gitignore`.

- [ ] **Passo 2: Rodar a suíte como linha de base**

Run: `venv/bin/python -m pytest -q`
Expected: todos passam. Anote o número de testes: as tarefas seguintes só podem aumentá-lo.

---

### Task 1: Cliente do Ollama (`app/ia_local.py`)

**Files:**
- Create: `app/ia_local.py`
- Test: `tests/test_ia_local.py`

**Interfaces:**
- Produces:
  - `class ErroMotorIA(Exception)` e as subclasses `OllamaIndisponivel`, `ModeloNaoBaixado`, `TempoEsgotado`.
  - `url_base() -> str`: `OLLAMA_URL` sem `/` no fim.
  - `modelo() -> str`: `config.get_setting("modelo_ollama", "qwen2.5:3b")`.
  - `perguntar(prompt: str, system: str) -> str`: recebe o prompt já com o contexto montado.
  - `status() -> dict`, no formato `{"rodando": bool, "modelo": str, "modelo_baixado": bool, "versao": str | None, "download": {"ativo": bool, "baixado": int, "total": int, "erro": str | None}}`.
  - `baixar_modelo() -> dict`, que retorna `{"iniciado": bool}`.

- [ ] **Passo 1: Escrever os testes que falham**

Simule `requests.post` e `requests.get` com `monkeypatch` (objetos falsos com `status_code`, `json()`, `text` e `iter_lines()`). Use a fixture `banco_temporario`.

```python
def test_perguntar_envia_chat_com_opcoes_e_devolve_conteudo(...):
    # captura url, json e timeout passados a requests.post
    assert url == "http://localhost:11434/api/chat"
    assert corpo["model"] == "qwen2.5:3b"
    assert corpo["stream"] is False
    assert corpo["messages"] == [{"role": "system", "content": "S"}, {"role": "user", "content": "P"}]
    assert corpo["options"] == {"num_predict": 1024, "num_ctx": 8192}
    assert timeout == (5, 300)
    assert ia_local.perguntar("P", "S") == "resposta"   # corpo {"message": {"content": " resposta "}}

def test_ollama_url_customizada_sem_barra_final(monkeypatch, ...):  # OLLAMA_URL="http://x:1/" -> url "http://x:1/api/chat"
def test_conexao_recusada_vira_ollama_indisponivel(...):       # requests.ConnectionError -> OllamaIndisponivel
def test_tempo_esgotado_vira_tempo_esgotado(...):              # requests.Timeout -> TempoEsgotado
def test_404_modelo_ausente_vira_modelo_nao_baixado(...):      # status 404, {"error": "model 'x' not found"} -> ModeloNaoBaixado
def test_corpo_inesperado_vira_erro_motor(...):                # {"foo": 1} -> ErroMotorIA
def test_resposta_vazia_vira_erro_motor(...):                  # {"message": {"content": "  "}} -> ErroMotorIA   [Review Focus 4]
def test_status_com_modelo_baixado(...):                       # /api/tags lista "qwen2.5:3b"; /api/version {"version": "0.5.0"}
    assert ia_local.status() == {"rodando": True, "modelo": "qwen2.5:3b", "modelo_baixado": True, "versao": "0.5.0",
                                 "download": {"ativo": False, "baixado": 0, "total": 0, "erro": None}}
def test_status_modelo_sem_tag_casa_com_latest(...):           # modelo_ollama="llama3", tags ["llama3:latest"] -> modelo_baixado True   [Review Focus 5]
def test_status_modelo_trocado_nao_baixado(...):               # modelo_ollama="qwen2.5:1.5b", tags só "qwen2.5:3b" -> False   [Review Focus 2]
def test_status_ollama_fora_do_ar(...):                        # ConnectionError -> rodando False, modelo_baixado False, versao None, sem exceção
def test_download_reporta_progresso_e_termina(...):            # iter_lines: {"total":100,"completed":40}, {"total":100,"completed":100}, {"status":"success"}
    # roda _executar_download() direto (sem thread) e confere status()["download"] == {"ativo": False, "baixado": 100, "total": 100, "erro": None}
def test_download_duplicado_nao_inicia_outro(...):             # com ativo=True, baixar_modelo() == {"iniciado": False} e nenhuma thread nova
def test_download_cai_no_meio_registra_erro_e_permite_recomecar(...):  # iter_lines levanta ConnectionError depois da 1ª linha [Review Focus 3]
    # status()["download"]["ativo"] is False e ["erro"] não é None; depois baixar_modelo() == {"iniciado": True}
def test_download_com_linha_de_erro_do_ollama(...):            # linha {"error": "pull model manifest: file does not exist"} -> erro preenchido
```

- [ ] **Passo 2: Rodar e confirmar que falham**

Run: `venv/bin/python -m pytest tests/test_ia_local.py -v`
Expected: FAIL (`ModuleNotFoundError: app.ia_local`).

- [ ] **Passo 3: Implementar `app/ia_local.py`**

- `status()` usa timeout curto, `(2, 2)`, porque `/setup-info` chama essa função a cada consulta do painel.
- Para comparar nomes de modelo, normalize os dois lados: um nome sem `:` ganha `:latest`.
- O estado do download fica num dicionário do módulo, protegido por `threading.Lock`.
- `baixar_modelo()` inicia `threading.Thread(target=_executar_download, daemon=True)`.
- `_executar_download()` faz `requests.post(url_base() + "/api/pull", json={"model": modelo(), "stream": True}, stream=True, timeout=(5, None))`. Em seguida percorre `iter_lines()` com `json.loads` em cada linha, atualizando `baixado` (campo `completed`) e `total`. Uma linha com `error` vira erro. Qualquer exceção vira `erro = str(e)`. No fim, sempre marca `ativo = False`.

- [ ] **Passo 4: Rodar e confirmar que passam**

Run: `venv/bin/python -m pytest tests/test_ia_local.py -v`, depois `venv/bin/python -m pytest -q`
Expected: PASS em tudo.

- [ ] **Passo 5: Commit**

```bash
git add app/ia_local.py tests/test_ia_local.py
git commit -m "feat(ia): cliente do Ollama com status e download do modelo"
```

---

### Task 2: Configurações novas e o seletor de motor (`app/motor_ia.py`)

**Files:**
- Create: `app/motor_ia.py`
- Modify: `app/config.py` (`DEFAULT_SETTINGS`, `ensure_defaults`, `set_setting`)
- Test: `tests/test_motor_ia.py`

**Interfaces:**
- Consumes: `ia_local.perguntar(prompt, system)` (Tarefa 1); `external_ai.ask_external_ai(prompt, system=None, context="")`, que fica como está.
- Produces:
  - `config.MOTORES_VALIDOS = ("ollama", "claude")`.
  - `motor_ia.motor_atual() -> str`.
  - `motor_ia.perguntar(prompt: str, system: str | None = None, context: str = "") -> str`.

- [ ] **Passo 1: Escrever os testes que falham**

```python
def test_padrao_de_instalacao_nova_e_ollama(banco_temporario):
    assert config.get_setting("motor_ia") == "ollama"
    assert config.get_setting("modelo_ollama") == "qwen2.5:3b"

def test_instalacao_antiga_com_chave_anthropic_fica_no_claude(tmp_path, monkeypatch):
    # banco com settings antigas (ex: "nome") e SEM motor_ia; ANTHROPIC_API_KEY="sk-x" -> ensure_defaults() grava "claude"
def test_instalacao_antiga_sem_chave_vai_para_ollama(tmp_path, monkeypatch):     # ANTHROPIC_API_KEY="" -> "ollama"
def test_instalacao_nova_com_chave_no_env_vai_para_ollama(tmp_path, monkeypatch): # banco vazio + chave -> "ollama"
def test_set_motor_normaliza_maiusculas_e_espacos(banco_temporario):
    assert config.set_setting("motor_ia", " Claude ")["value"] == "claude"
def test_set_motor_invalido_levanta_value_error(banco_temporario):
    with pytest.raises(ValueError):
        config.set_setting("motor_ia", "gpt")
def test_perguntar_com_ollama_nao_toca_no_claude(banco_temporario, monkeypatch):
    # ia_local.perguntar simulado; external_ai.ask_external_ai simulado para levantar AssertionError se chamado
    # perguntar("P", context="C") chega ao ia_local com o prompt montado com os rótulos i18n
    # external_ai_contexto_label e external_ai_tarefa_label, e com system = i18n.t("external_ai_system_padrao")
def test_perguntar_com_claude_usa_external_ai(banco_temporario, monkeypatch):    # motor_ia=claude
def test_erro_do_ollama_propaga_sem_cair_no_claude(banco_temporario, monkeypatch):
    # ia_local.perguntar levanta OllamaIndisponivel -> motor_ia.perguntar levanta OllamaIndisponivel, e o Claude nunca é chamado
```

- [ ] **Passo 2: Rodar e confirmar que falham**

Run: `venv/bin/python -m pytest tests/test_motor_ia.py -v`
Expected: FAIL.

- [ ] **Passo 3: Implementar**

- `DEFAULT_SETTINGS` ganha `"motor_ia": "ollama"` e `"modelo_ollama": "qwen2.5:3b"`, com um comentário de uma linha cada.
- Migração em `ensure_defaults`: **antes** de inserir os padrões, se `motor_ia` não existe no banco, o banco já tem outras configurações (instalação antiga) e `os.getenv("ANTHROPIC_API_KEY", "").strip()` não está vazio, grave `motor_ia=claude`.
- `set_setting`: para `motor_ia`, use `strip().lower()` e levante `ValueError` com a lista de valores aceitos se o valor não estiver em `MOTORES_VALIDOS`.
- `motor_ia.perguntar` monta o prompt com contexto do mesmo jeito que `external_ai.ask_external_ai` faz hoje e usa `system or i18n.t("external_ai_system_padrao")`. Depois chama `ia_local.perguntar(prompt_montado, system)` ou `external_ai.ask_external_ai(prompt_montado, system=system)`.

- [ ] **Passo 4: Rodar e confirmar que passam**

Run: `venv/bin/python -m pytest tests/test_motor_ia.py -v`, depois `venv/bin/python -m pytest -q`
Expected: PASS em tudo.

- [ ] **Passo 5: Commit**

```bash
git add app/config.py app/motor_ia.py tests/test_motor_ia.py
git commit -m "feat(ia): configuração motor_ia com Ollama por padrão"
```

---

### Task 3: Trocar as chamadas para o seletor de motor

**Files:**
- Modify: `app/self_critique.py`, `app/intent_router.py`, `app/web_research.py`, `app/orchestrator.py:194-196` (só a troca da chamada), `app/self_modification.py:136-153`, `app/main.py` (`/self-modify/generate`), `app/i18n.py`
- Modify (testes): `tests/test_intent_router.py`, `tests/test_conversation.py`, `tests/test_i18n.py` e qualquer outro arquivo que faça monkeypatch em `external_ai.ask_external_ai`
- Test: `tests/test_motor_ia.py` (acrescentar)

**Interfaces:**
- Consumes: `motor_ia.perguntar`, `motor_ia.motor_atual` (Tarefa 2).
- Produces:
  - `intent_router.CHAVES_PROTEGIDAS = {"motor_ia"}`.
  - `self_modification.RequerClaude(Exception)`.
  - Chave i18n `auto_modificacao_requer_claude`.

- [ ] **Passo 1: Escrever os testes que falham**

```python
def test_nenhum_modulo_chama_external_ai_direto():
    # varre app/*.py (menos external_ai.py e motor_ia.py) e confirma que "ask_external_ai(" não aparece
def test_roteador_nao_oferece_nem_aceita_motor_ia(banco_temporario, monkeypatch):
    # o prompt capturado não contém "motor_ia"; e se o modelo responder
    # {"intencao": "config_set", "chave": "motor_ia", "valor": "claude"}, o resultado é "pergunta"
def test_auto_modificacao_com_ollama_levanta_requer_claude(banco_temporario):
    with pytest.raises(self_modification.RequerClaude):
        self_modification.generate_change_proposal("app/relogio.py", "qualquer coisa")
def test_endpoint_generate_com_ollama_responde_409_com_mensagem(cliente):
    # detail == i18n.t("auto_modificacao_requer_claude")
```

Atualize os testes existentes de `monkeypatch.setattr(external_ai, "ask_external_ai", ...)` para `monkeypatch.setattr(motor_ia, "perguntar", ...)`, com a mesma assinatura `(prompt, system=None, context="")`.

- [ ] **Passo 2: Rodar e confirmar que os novos falham**

Run: `venv/bin/python -m pytest tests/test_motor_ia.py -v`
Expected: os 4 testes novos falham.

- [ ] **Passo 3: Implementar**

- Troque as 5 chamadas para `motor_ia.perguntar` com os mesmos argumentos.
- No `intent_router`, `chaves_validas` exclui `CHAVES_PROTEGIDAS`.
- Em `generate_change_proposal`, verifique `motor_atual() != "claude"` **antes** de ler o arquivo e levante `RequerClaude`. O endpoint converte isso em `HTTPException(409, detail=i18n.t("auto_modificacao_requer_claude"))`.
- Texto pt-BR: "Gerar mudanças de código exige o Claude. Ative em Configurações (motor_ia = claude)." Escreva também a versão em inglês.

- [ ] **Passo 4: Rodar e confirmar que passam**

Run: `venv/bin/python -m pytest -q`
Expected: PASS em tudo.

- [ ] **Passo 5: Commit**

```bash
git add app tests
git commit -m "refactor(ia): todo o Zane passa pelo seletor de motor"
```

---

### Task 4: Orquestrador com o motor local

**Files:**
- Modify: `app/orchestrator.py`, `app/i18n.py`
- Test: `tests/test_orquestrador_motor.py`

**Interfaces:**
- Consumes: as exceções de `ia_local` (Tarefa 1); `motor_ia.motor_atual` e `motor_ia.perguntar` (Tarefa 2); `self_critique.review_response`.
- Produces:
  - `source` novos: `"ia_local"` e `"erro_motor"`, com `route="local"`.
  - `origem` da memória: `"ia_local"` ou `"ia_externa"`.
  - Chaves i18n `erro_motor_ollama_indisponivel`, `erro_motor_modelo_nao_baixado`, `erro_motor_tempo_esgotado`, `erro_motor_generico` e `config_valor_invalido`.

- [ ] **Passo 1: Escrever os testes que falham**

Simule `memory.recall` e `memory.remember`, `response_cache` e `motor_ia.perguntar`.

```python
def test_resposta_do_ollama_e_local_com_source_ia_local(...):
    r = orchestrator.handle_command("quem descobriu o brasil?")
    assert (r["route"], r["source"]) == ("local", "ia_local")
    # memory.remember recebeu metadata["origem"] == "ia_local"
def test_resposta_do_claude_continua_external(...):            # motor_ia=claude -> ("external", "external"), origem "ia_externa"
def test_limite_diario_nao_bloqueia_ollama(...):               # limite_chamadas_externas_dia=1, já há 1 'external' hoje -> o Ollama responde normalmente
def test_limite_diario_continua_bloqueando_claude(...):        # mesmo cenário com motor_ia=claude -> "limite_custo_atingido"
def test_ollama_fora_do_ar_responde_erro_motor_sem_chamar_claude(...):
    # perguntar levanta OllamaIndisponivel; external_ai.ask_external_ai levantaria AssertionError se chamado
    assert r["source"] == "erro_motor"
    assert r["response"] == i18n.t("erro_motor_ollama_indisponivel")
def test_modelo_nao_baixado_tem_mensagem_propria(...):         # [Review Focus 2]
def test_tempo_esgotado_tem_mensagem_propria(...):
def test_falha_na_autocritica_entrega_rascunho(...):
    # review_response levanta ErroMotorIA -> r["response"] == rascunho, revisado False, e um registro novo em error_log
def test_roteador_so_roda_depois_do_cache_e_da_memoria(...):
    # memory.recall devolve um acerto abaixo do limiar; intent_router.classificar_intencao levantaria AssertionError se chamado
    assert r["source"] == "memory_hit"
def test_regex_de_config_continua_antes_de_tudo(...):          # "configure nome para Jarvis" -> config_set, sem chamar o motor
def test_comando_motor_ia_invalido_responde_sem_500(...):      # "configure motor_ia para gpt" -> source "config_invalida",
                                                               # a resposta contém "ollama" e "claude"   [Review Focus 1]
def test_comando_motor_ia_maiusculo_funciona(...):             # "configure motor_ia para Claude" -> o valor gravado é "claude"
```

- [ ] **Passo 2: Rodar e confirmar que falham**

Run: `venv/bin/python -m pytest tests/test_orquestrador_motor.py -v`
Expected: FAIL.

- [ ] **Passo 3: Implementar em `app/orchestrator.py`**

- Nova ordem em `_resolver`:
  1. regex de configuração;
  2. cache;
  3. memória;
  4. roteador inteligente;
  5. `usar_ia_externa`;
  6. limite diário, que só se aplica com `motor_atual() == "claude"`;
  7. pesquisa ou motor;
  8. auto-crítica;
  9. gravar.
- `ValueError` de `config.set_setting` (no caminho da regex e no do roteador) vira a resposta `config_valor_invalido` com `source="config_invalida"`. O texto inclui a mensagem do erro.
- Ao chamar o motor e a pesquisa, capture `ErroMotorIA` **antes** do `except Exception` genérico. Ele vira `erro_motor`, com mensagem escolhida pela subclasse, e `log_error("orchestrator.motor", ...)`.
- A auto-crítica fica num `try`. Em caso de falha, use o rascunho e chame `log_error("orchestrator.autocritica", ...)`.
- `source` e `route` saem de `motor_atual()`: `ollama` dá `("local", "ia_local")` e `claude` dá `("external", "external")`. A mesma decisão define `metadata["origem"]`.
- Textos pt-BR, com a versão em inglês na mesma chave:
  - `erro_motor_ollama_indisponivel`: "O Ollama não está rodando. Instale em https://ollama.com/download ou abra o app do Ollama, e tente de novo."
  - `erro_motor_modelo_nao_baixado`: "O modelo de IA ainda não foi baixado. Abra o painel do Zane para baixar."
  - `erro_motor_tempo_esgotado`: "O modelo local demorou demais para responder. Tente uma pergunta mais curta ou um modelo menor (configuração modelo_ollama)."
  - `erro_motor_generico`: "O modelo local falhou ao responder. Veja os detalhes em Diagnóstico."
  - `config_valor_invalido`: "Não consegui mudar essa configuração: {erro}"

- [ ] **Passo 4: Rodar e confirmar que passam**

Run: `venv/bin/python -m pytest -q`
Expected: PASS em tudo.

- [ ] **Passo 5: Commit**

```bash
git add app/orchestrator.py app/i18n.py tests/test_orquestrador_motor.py
git commit -m "feat(orquestrador): respostas pelo motor local, sem recorrer ao Claude"
```

---

### Task 5: API (primeira abertura, Ollama, chave e diagnóstico)

**Files:**
- Modify: `app/main.py`, `app/models.py` (se precisar de um modelo de corpo novo)
- Test: `tests/test_api_motor.py`, com `TestClient` como em `tests/test_auth_e_licenca.py`

**Interfaces:**
- Consumes: `ia_local.status()`, `ia_local.baixar_modelo()` (Tarefa 1); `motor_ia.motor_atual()` (Tarefa 2).
- Produces (o painel, na Tarefa 6, depende exatamente destes formatos):
  - `GET /setup-info`, sem autenticação, devolve `{"motor_ia": str, "motor_pronto": bool, "primeiro_start": bool, "ollama": <ia_local.status()>, "anthropic_configurada": bool, "api_key_gerada": str | None}`. Regras: `motor_pronto` vale `anthropic_configurada` com Claude e `rodando and modelo_baixado` com Ollama; `primeiro_start` é `not motor_pronto`.
  - `GET /ollama/status`, com `X-API-Key`, devolve `ia_local.status()` e fica fora do limite de requisições por IP.
  - `POST /ollama/baixar-modelo`, com `X-API-Key`, devolve `ia_local.baixar_modelo()`.
  - `POST /setup` com `{"anthropic_api_key": "sk-..."}`. A primeira chave entra sem autenticação. Trocar uma chave existente exige um `X-API-Key` válido (senão 401) e grava a nova.
  - `GET /diagnostics` ganha `"ollama": ia_local.status()`.

- [ ] **Passo 1: Escrever os testes que falham**

```python
def test_setup_info_ollama_pronto(cliente, monkeypatch):     # status simulado rodando+baixado -> motor_pronto True, primeiro_start False
def test_setup_info_ollama_fora_do_ar(cliente, monkeypatch): # motor_pronto False, primeiro_start True
def test_setup_info_claude_com_chave_esta_pronto(cliente, monkeypatch)
def test_setup_info_nao_expoe_a_chave_anthropic(cliente, monkeypatch):   # o valor "sk-segredo" não aparece no corpo
def test_ollama_status_exige_api_key(cliente)                            # sem header -> 401
def test_ollama_status_fica_fora_do_limite_de_requisicoes(cliente, monkeypatch):
    # RATE_LIMIT_PER_MINUTE=2; 5 chamadas seguidas a /ollama/status -> todas 200
def test_baixar_modelo_dispara_download(cliente, monkeypatch)            # ia_local.baixar_modelo simulado é chamado uma vez
def test_trocar_chave_existente_sem_api_key_da_401(cliente, monkeypatch)
def test_trocar_chave_existente_com_api_key_grava(cliente, monkeypatch, tmp_path)   # .env no tmp_path
def test_diagnostics_inclui_ollama(cliente, monkeypatch)
```

- [ ] **Passo 2: Rodar e confirmar que falham**

Run: `venv/bin/python -m pytest tests/test_api_motor.py -v`
Expected: FAIL.

- [ ] **Passo 3: Implementar em `app/main.py`**

- Exceção no rate limit: inclua `request.url.path == "/ollama/status"` na condição de saída antecipada de `aplicar_limite_de_uso`.
- Em `/setup`, quando já existe chave, reutilize a verificação de `auth.exigir_api_key` chamando-a com o header recebido, em vez de duplicar a comparação.
- Para testar o `.env`, permita trocar o caminho por uma variável de módulo (`ENV_PATH`) que o teste possa substituir.

- [ ] **Passo 4: Rodar e confirmar que passam**

Run: `venv/bin/python -m pytest -q`
Expected: PASS em tudo.

- [ ] **Passo 5: Commit**

```bash
git add app/main.py app/models.py tests/test_api_motor.py
git commit -m "feat(api): estado do Ollama, download do modelo e troca da chave da Anthropic"
```

---

### Task 6: Painel (tela de boas-vindas, configurações e origens)

**Files:**
- Modify: `app/static/index.html` (fluxo de primeiro uso em torno das linhas 570-640, textos de ajuda em torno das linhas 375 e 483, mapa `ORIGENS` na linha 749, aba Configurações)

**Interfaces:**
- Consumes: os formatos da Tarefa 5, exatamente como estão lá.

- [ ] **Passo 1: Tela de boas-vindas**

`verificarPrimeiroUso()` passa a decidir por `info.primeiro_start`:
- **Ollama não está rodando:** instruções por sistema (use `navigator.userAgent`).
  - Linux: `sudo pacman -S ollama` e `sudo systemctl enable --now ollama`, mais o link https://ollama.com/download/linux para outras distros.
  - Windows e Mac: link https://ollama.com/download.
  - Botão "Verificar de novo", que chama `/setup-info` outra vez.
- **Rodando, sem o modelo:** botão "Baixar modelo (~1,9 GB)". Ele chama `POST /ollama/baixar-modelo` e consulta `GET /ollama/status` a cada 2 s, mostrando uma barra com `baixado/total` em MB. Quando termina, entra no painel. Se houver erro, mostra a mensagem e reativa o botão.
- **Claude sem chave:** o formulário de chave atual.
- Um link "Continuar sem configurar" leva ao painel.
- Todo texto novo vai nos dois dicionários da UI (pt-BR e en).

- [ ] **Passo 2: Aviso discreto e origens**

- Com o painel aberto e `motor_pronto` falso, mostre uma faixa não bloqueante no topo ("A IA local não está pronta: abrir assistente") que reabre a tela de boas-vindas.
- `ORIGENS` ganha `ia_local: "IA local"`, `erro_motor` (reutilize `origem_erro`) e `config_invalida`.

- [ ] **Passo 3: Configurações**

- Textos de ajuda novos:
  - `motor_ia`: "ollama (IA local, padrão) ou claude (precisa de chave da Anthropic)".
  - `modelo_ollama`: "modelo do Ollama, por exemplo qwen2.5:3b ou qwen2.5:1.5b (mais leve)".
- O texto de `usar_ia_externa` muda para "true/false: permite recorrer ao motor de IA quando a memória não tem resposta".
- Um campo "Chave da Anthropic" com botão Salvar chama `POST /setup` com `X-API-Key` e mostra "salva" ou o erro. O campo nunca é preenchido com a chave atual.

- [ ] **Passo 4: Testar à mão**

Run: `venv/bin/python -m uvicorn app.main:app --port 8000`, com o Ollama parado. Abra `http://localhost:8000` no navegador (pode usar a skill webapp-testing).
Expected:
- A tela mostra as instruções do Linux.
- "Continuar sem configurar" abre o painel com a faixa de aviso.
- A aba Configurações mostra `motor_ia` e `modelo_ollama` com ajuda.
- Trocar o idioma da UI traduz a tela nova.
- Rode também `venv/bin/python -m pytest -q`: tudo passa.

- [ ] **Passo 5: Commit**

```bash
git add app/static/index.html
git commit -m "feat(painel): assistente do Ollama, download do modelo e motor nas configurações"
```

---

### Task 7: Documentação e versão

**Files:**
- Modify: `README.md`, `docs/funcionalidades.md`, `docs/desenvolvimento.md`, `app/main.py` (`VERSAO`), `desktop/package.json` (`version`)
- Create: `docs/notas-de-versao/v1.1.0.md`

- [ ] **Passo 1: Atualizar os textos**

- **README:**
  - o Zane responde com IA local (Ollama) por padrão;
  - o Ollama é requisito;
  - a chave da Anthropic é opcional;
  - o diagrama "Como ele decide" ganha o motor local e mostra o roteador depois da memória;
  - a tabela de arquitetura ganha a linha "IA local: Ollama (qwen2.5:3b)".
- **funcionalidades.md:** `motor_ia`, `modelo_ollama`, `/ollama/status`, `/ollama/baixar-modelo` e o novo formato de `/setup-info`.
- **desenvolvimento.md:**
  - criar o venv com o Python de `desktop/vendor` quando não houver 3.12;
  - instalar o Ollama e baixar o modelo (`ollama pull qwen2.5:3b`);
  - variável `OLLAMA_URL`.
- **Notas da v1.1.0:**
  - a IA local passa a ser o padrão;
  - quem já tinha chave da Anthropic continua no Claude e pode trocar com `motor_ia`;
  - para receber esta versão num Zane já instalado, faça backup pelo menu, apague a pasta do backend (no Linux, `~/.config/Zane/ZaneBackend`) e abra o app. Isso apaga também memória e configurações.
- `VERSAO` e `version` passam para `1.1.0`.

- [ ] **Passo 2: Conferir**

Run: `venv/bin/python -m pytest -q && grep -rn "ANTHROPIC_API_KEY" README.md`
Expected: os testes passam, e o README não diz mais que a chave é obrigatória.

- [ ] **Passo 3: Commit**

```bash
git add README.md docs app/main.py desktop/package.json
git commit -m "docs: IA local com Ollama e notas da versão 1.1.0"
```

---

### Task 8: Teste de ponta a ponta com o Ollama de verdade

Esta tarefa precisa do dono do PC: instalar o Ollama pede `sudo`.

- [ ] **Passo 1: Instalar o Ollama.** O dono roda `! sudo pacman -S ollama && sudo systemctl enable --now ollama`.
- [ ] **Passo 2: Começar do zero.** Rode o backend com um banco novo (`ZANE_DB_PATH` e `ZANE_MEMORY_PATH` apontando para uma pasta temporária) e `ANTHROPIC_API_KEY` vazia. Abra o painel. Expected: a tela pede para baixar o modelo. Baixe e confira o progresso até o fim.
- [ ] **Passo 3: Medir o tempo.** Faça 3 perguntas novas e cronometre o caminho inteiro (roteador, resposta e auto-crítica). Repita com `autocritica_ativa=false`. **Critério do spec:** se a média com auto-crítica passar de 30 s, a auto-crítica passa a vir desligada por padrão quando `motor_ia=ollama`. Leve os números ao dono antes de mudar.
- [ ] **Passo 4: Simular falha.** Rode `sudo systemctl stop ollama` e faça uma pergunta. Expected: a mensagem `erro_motor_ollama_indisponivel`, sem erro 500 e sem chamada ao Claude (confira o `command_log`).
- [ ] **Passo 5: Testar offline.** Com o Ollama de volta, desligue a rede (`nmcli networking off`) e faça uma pergunta nova. Expected: resposta normal. Religue com `nmcli networking on`.
- [ ] **Passo 6: Trocar de motor.** Rode "configure motor_ia para claude" sem chave e veja o comportamento. Depois "configure motor_ia para ollama". Expected: as respostas voltam pelo Ollama.
- [ ] **Passo 7: Registrar.** Anote os tempos e o que foi observado numa seção "Resultados do teste manual" no fim deste plano e faça commit (`docs: resultados do teste manual do motor Ollama`).

---

## Resultados do teste manual (2026-12-04, parcial)

Ollama 0.40.19 instalado pelo pacman, `qwen2.5:3b`, PC sem GPU (8 núcleos, 11 GB de RAM).

**Feito:**
- Primeira abertura com `.env` copiado do `.env.example`: a chave de acesso gerada vai para `API_KEY`, e `ANTHROPIC_API_KEY` continua vazia. Ao reiniciar o backend, as duas chaves não mudam, `anthropic_configurada` continua `false` e nenhuma chave nova é gerada.
- Download do modelo pela tela do painel: ~33 min (~1 MB/s), barra de progresso atualizando, entrada automática no painel ao terminar, sem erros de JS.
- Todas as respostas vieram com `source = ia_local`. O modelo de embeddings (241 MB) baixou do Hugging Face desta vez.

**Tempo por pergunta nova** (caminho inteiro, com o roteador inteligente ligado):

| Auto-crítica | Perguntas | Tempos | Média |
| --- | --- | --- | --- |
| ligada | 3 | 42 s, 119 s, 126 s | 96 s |
| desligada | 3 | 38 s, 62 s, 104 s | 68 s |

O critério do spec (30 s) foi ultrapassado mesmo **sem** auto-crítica. A decisão sobre os padrões fica com o dono: nada foi mudado.

**Problema de qualidade encontrado:** com a auto-crítica ligada, "Qual a diferença entre clima e tempo?" e "Como faço arroz soltinho?" foram respondidas com texto sobre "lista diária de tarefas", o assunto de uma pergunta anterior. Hipótese, ainda não verificada: o orquestrador envia ao motor as `memoria_contexto_qtd` (3) memórias mais próximas mesmo quando não são relevantes, e o modelo de 3B responde ao contexto em vez da pergunta. Com o Claude isso não aparecia. Investigar antes de liberar a versão.

**Falta:** parar o Ollama no meio (`sudo systemctl stop ollama`), testar sem internet (`nmcli networking off`) e trocar entre `ollama` e `claude` por comando.

## Resultados do teste manual (2026-12-09, conclusão)

Ollama 0.40.21, `qwen2.5:3b`, mesmo PC. Cada correção abaixo foi feita com teste automático antes (RED → GREEN) e conferida de novo com o Ollama de verdade.

**Contaminação de contexto: causa confirmada e corrigida** (commit `013a824`). O orquestrador mandava ao motor todas as memórias devolvidas pela busca, sem filtro de relevância. Distâncias medidas com o modelo de embeddings: memórias relacionadas de 0,04 a 0,29, sem relação de 0,84 a 0,93. Nova configuração `limiar_contexto_memoria` (padrão 0,4). Repetindo a sequência "lista de tarefas → arroz → clima e tempo", as respostas ficaram no assunto.

**Troca de motor por comando** (commit `4f3ad3f`). Valor inválido é recusado e a volta para o Ollama funciona. Dois problemas encontrados e corrigidos:
- Com `motor_ia=claude` e sem chave, a resposta mandava "tentar de novo em alguns instantes"; agora diz que falta a chave e como voltar ao Ollama (`source = claude_sem_chave`).
- "configure MOTOR_IA para ollama" criava a chave `MOTOR_IA` e respondia como sucesso (era um item "minor (deferred)" da revisão final); as chaves agora são normalizadas para minúsculas.

**Ollama parado:** sem bugs.
- Parado no meio de uma resposta: mensagem "O Ollama não está rodando…", HTTP 200, sem 500 e sem chamar o Claude.
- Já parado: a mesma mensagem em 57 ms; `/ollama/status` e `/setup-info` com `rodando: false`; falha registrada em `error_log` como `OllamaIndisponivel`; nada gravado na memória.
- Religado: o Zane volta a responder sem reiniciar o backend (a primeira resposta leva ~30 s para o Ollama recarregar o modelo).

**Sem internet:** sem bugs. Backend sobe em 3 s, sem avisos no log (modelo de embeddings já salvo). Pergunta repetida: `cache_hit` na hora; parecida: `memory_hit` em 2 s; nova: `ia_local` em 95 s, resposta certa.

**Decisão sobre os padrões (decisão 8 do spec), tomada pelo dono:** `autocritica_ativa` e `roteamento_inteligente_ativo` ganham o valor `auto`, o novo padrão: ligados com o Claude, desligados com o Ollama. `true` força ligado (ex.: Ollama com GPU) e `false` desliga sempre. Na atualização, um `true` gravado vira `auto` uma única vez; `false` é mantido. Com o `auto`: 11 s numa resposta curta e 53 s numa receita longa (antes, 52 a 95 s com os dois ligados). O critério de 30 s não fica garantido sem GPU: o tempo agora depende do tamanho da resposta, que o modelo gera devagar no processador.

**Limite de qualidade do modelo de 3B:** erros de fato ditos com segurança ("Dom Casmurro" atribuído a "José Assis de Abreu Machado, conhecido como João Guimarães Rosa"; "vírus são entidades morais"; receita de arroz com passos errados). A resposta errada vai para o cache e para a memória e é devolvida de novo; só o 👎 do usuário a remove. Fica para o projeto 4 (ajuste fino) ou para um modelo maior.

**Pendências que continuam da revisão final:** cache da classificação que falhou, barra de progresso nas camadas pequenas, `api_key_gerada` em `/setup-info`, timeout do download, `.env.example` desatualizado, mensagem de `motor_ia` inválido só em português.
