# Camada de motor de IA — Plano de implementação (parte 1 de 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Todo o Zane fala com uma camada única de motor, e o chat, as ferramentas, a escrita e o resumo de e-mails funcionam com Ollama, com qualquer servidor compatível com OpenAI e com o Claude.

**Architecture:** Cada motor é um módulo com as mesmas funções (`perguntar`, `perguntar_json`, `conversar`, `conversar_stream`, `aquecer`, `estado`, `listar_modelos`). `app/ia_local.py` já é o módulo do Ollama e não muda de comportamento; entram `app/motor_openai.py` e `app/motor_claude.py`. `app/motor_ia.py` escolhe o módulo (`adaptador()`) e o resto do código só chama `motor_ia`.

**Tech Stack:** Python 3.12, FastAPI, `requests` (Ollama e compatível com OpenAI, sem SDK novo), `anthropic` 2.17 (Claude), pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-instalador-grafico-design.md`

## Global Constraints

- Com o Ollama e o qwen2.5:3b, nada muda: mesmos corpos de requisição, `keep_alive`, `OPCOES_CHAT`, aquecimento, histórico em turnos e atalhos por código (agenda, desmarcar). `tests/test_ia_local.py` passa sem edição.
- Valores de `motor_ia`: `ollama`, `openai_compativel`, `claude`. Padrão continua `ollama`.
- Motor "local" = `ollama` ou `openai_compativel`. Com motor local, nada é enviado ao Claude, nem em falha.
- E-mails (resumo e redator) só vão para o Claude quando `motor_ia = claude` **e** `privacidade_claude_aceita = true`. Nesta parte ninguém liga essa configuração (a janela da parte 2 liga); sem ela, e-mails usam o motor local (o escolhido, ou o Ollama se o motor for Claude).
- Resumo e rascunho de e-mail são sempre gerados **sem ferramentas**, em qualquer motor.
- Claude: modelo padrão `claude-opus-5-5` (sobrescrito por `ANTHROPIC_MODEL`), `client.beta.messages` com `betas=["server-side-fallback-2026-07-01"]` e `fallbacks="default"`, nunca `tool_choice` forçado, JSON por `output_config={"format": {"type": "json_schema", "schema": ...}}`, `stop_reason == "refusal"` vira `ErroMotorIA`.
- Compatível com OpenAI: endereço padrão `http://localhost:1234/v1` (configuração `openai_url`), chave opcional `OPENAI_COMPAT_API_KEY` no `.env`.
- Textos novos em pt-BR e en (`app/i18n.py`). Commits em português (Conventional Commits), sem linha de coautoria.

## Review Focus

1. Servidor local devolve `arguments` como texto JSON inválido: a chamada vale com `{}` (como `ia_local._argumentos`), sem exceção. → teste na Task 3.
2. Servidor aceita `tools` mas ignora: com `openai_ferramentas = nao` o adaptador conversa **sem** mandar `tools` e o chat responde normalmente. → teste na Task 3.
3. `openai_url` digitado com ou sem `/v1`, com barra no fim ou espaços: sempre vira a mesma base. → teste na Task 2.
4. Motor `claude` sem chave: resposta `claude_sem_chave_resposta` como hoje, sem traceback, também no caminho com ferramentas. → teste na Task 5.
5. Trocar de motor com uma conversa aberta: o histórico (`user`/`assistant`) chega ao motor novo no formato dele (no Claude, sem mensagem `system` dentro de `messages`). → teste na Task 4.

---

### Task 1: Erros comuns a todos os motores

**Files:**
- Create: `app/erros_motor.py`
- Modify: `app/ia_local.py:26-47` (as classes passam a vir de `erros_motor`; `OllamaIndisponivel = MotorIndisponivel` como alias)
- Modify: `app/orchestrator.py:139-152` (`mensagem_erro_motor`)
- Modify: `app/i18n.py` (chaves novas)
- Test: `tests/test_erros_motor.py`

**Interfaces:**
- Produces: `ErroMotorIA(Exception)`, `MotorIndisponivel`, `ModeloNaoBaixado`, `RespostaVazia`, `TempoEsgotado`, `ChaveInvalida` (todas filhas de `ErroMotorIA`) em `app.erros_motor`; `ia_local` reexporta todas, mais `OllamaIndisponivel` (alias) e `_ModeloSemTools`.
- Produces: `orchestrator.mensagem_erro_motor(erro, motor: str | None = None) -> str` (motor `None` = `motor_ia.motor_atual()`).

- [ ] **Step 1: Testes que falham** — `test_alias_ollama_indisponivel_e_a_mesma_classe` (`ia_local.OllamaIndisponivel is erros_motor.MotorIndisponivel`); `test_mensagem_indisponivel_por_motor`: `MotorIndisponivel()` dá `t("erro_motor_ollama_indisponivel")` com `motor="ollama"`, `t("erro_motor_servidor_indisponivel")` com `"openai_compativel"`, `t("erro_motor_claude_indisponivel")` com `"claude"`; `test_mensagem_chave_invalida` dá `t("erro_motor_chave_invalida")`.
- [ ] **Step 2:** `pytest tests/test_erros_motor.py -v` → FAIL (módulo não existe).
- [ ] **Step 3:** Criar `app/erros_motor.py`, trocar as classes em `ia_local` por imports + alias, reescrever `mensagem_erro_motor` com a tabela por motor; chaves i18n novas (pt-BR/en): `erro_motor_servidor_indisponivel` ("O servidor de IA local não respondeu. Confira se o LM Studio, llama.cpp ou Jan está aberto e o endereço em Configurações."), `erro_motor_claude_indisponivel` ("Não consegui falar com o Claude. Confira a internet e tente de novo."), `erro_motor_chave_invalida` ("A chave do motor de IA foi recusada. Confira a chave em Configurações.").
- [ ] **Step 4:** `pytest tests/test_erros_motor.py tests/test_ia_local.py tests/test_orquestrador_motor.py -v` → PASS.
- [ ] **Step 5:** Commit `refactor(motor): erros comuns a todos os motores de IA`.

### Task 2: Configurações e escolha do adaptador

**Files:**
- Modify: `app/config.py:32-40` (padrões e `MOTORES_VALIDOS`), `app/config.py:130-170` (validações)
- Modify: `app/motor_ia.py`
- Test: `tests/test_motor_ia.py`

**Interfaces:**
- Produces (config): `MOTORES_VALIDOS = ("ollama", "openai_compativel", "claude")`; padrões novos `openai_url="http://localhost:1234/v1"`, `openai_modelo=""`, `openai_ferramentas=""` (`""` = não testado, `sim`, `nao`), `privacidade_claude_aceita="false"`.
- Produces (config): `normalizar_url_openai(valor: str) -> str` — tira espaços e barra final, acrescenta `/v1` se faltar; aceita só `http://` ou `https://` (senão `ValueError`). `set_setting("openai_url", ...)` usa ela; `openai_ferramentas` aceita `""|sim|nao`; `privacidade_claude_aceita` aceita `true|false`.
- Produces (motor_ia): `adaptador(motor: str | None = None)` → módulo `ia_local`, `motor_openai` ou `motor_claude`; `e_local(motor: str | None = None) -> bool`; `adaptador_para_emails()` → regra da Global Constraints; `perguntar(...)` mantém a assinatura de hoje e passa a usar `adaptador()`.

- [ ] **Step 1: Testes que falham** — `test_motor_openai_compativel_e_valido`; `test_url_openai_normalizada` com os pares `" http://localhost:1234 "→"http://localhost:1234/v1"`, `"http://127.0.0.1:8080/v1/"→"http://127.0.0.1:8080/v1"`; `test_url_openai_sem_http_e_recusada` (`"localhost:1234"` → `ValueError`); `test_adaptador_por_motor` (os três motores → os três módulos); `test_e_local` (ollama e openai_compativel True, claude False); `test_emails_com_claude_sem_aceite_usam_ollama`; `test_emails_com_claude_e_aceite_usam_claude`; `test_emails_com_openai_usam_openai`.
- [ ] **Step 2:** `pytest tests/test_motor_ia.py -v` → FAIL.
- [ ] **Step 3:** Implementar em `config.py` e `motor_ia.py` (os módulos `motor_openai`/`motor_claude` podem existir vazios até as Tasks 3 e 4; `adaptador` importa os três no topo).
- [ ] **Step 4:** `pytest tests/test_motor_ia.py -v` → PASS.
- [ ] **Step 5:** Commit `feat(motor): escolha do motor por adaptador e motor compatível com OpenAI nas configurações`.

### Task 3: Adaptador compatível com OpenAI

**Files:**
- Create: `app/motor_openai.py`
- Test: `tests/test_motor_openai.py` (mesmo estilo de `tests/test_ia_local.py`: `requests.post`/`requests.get` simulados, nada de rede)

**Interfaces:**
- Consumes: `config.get_setting("openai_url"|"openai_modelo"|"openai_ferramentas")`, erros da Task 1.
- Produces: as mesmas assinaturas de `ia_local`: `perguntar(prompt, system, historico=None) -> str`, `perguntar_json(prompt, system, esquema, opcoes, historico=None) -> dict`, `conversar(prompt, system, tools, historico=None) -> dict`, `conversar_stream(prompt, system, tools, ao_receber, historico=None) -> dict`, `aquecer(system, tools) -> bool` (devolve `False` sem fazer nada), `estado() -> dict` com `{"pronto": bool, "rodando": bool, "modelo": str, "ferramentas": str}`, `listar_modelos() -> list[str]`, mais `testar_ferramentas() -> bool` (grava `openai_ferramentas`).
- Formato: `POST {openai_url}/chat/completions` com `model`, `messages` (system + histórico + user, como o Ollama), `max_tokens: 1024`; `tools` no formato de `ferramentas.DEFINICOES` (já é o da OpenAI), omitido quando `openai_ferramentas == "nao"`; JSON por `response_format={"type": "json_schema", "json_schema": {"name": "resposta", "schema": esquema}}`; streaming SSE (`data: {...}`, fim em `data: [DONE]`, texto em `choices[0].delta.content`, chamadas em `delta.tool_calls` acumuladas por `index`, `function.arguments` em pedaços de texto). `Authorization: Bearer <OPENAI_COMPAT_API_KEY>` só se a chave existir. `listar_modelos` = `GET {openai_url}/models` → `data[].id`. Timeouts iguais aos do Ollama (`TIMEOUT_CHAT`, `TIMEOUT_STATUS`).
- Erros: `ConnectionError` → `MotorIndisponivel`; `Timeout` → `TempoEsgotado`; 401/403 → `ChaveInvalida`; 404 → `ModeloNaoBaixado`; outro status ≠ 200 → `ErroMotorIA`; texto e chamadas vazios → `RespostaVazia`.
- `testar_ferramentas`: uma chamada com a ferramenta `{"name": "teste_zane", "description": "Ferramenta de teste. Chame-a agora.", "parameters": {"type": "object", "properties": {}}}` e o pedido "Chame a ferramenta teste_zane."; `True` se voltar uma chamada `teste_zane`.

- [ ] **Step 1: Testes que falham** — `test_perguntar_devolve_texto`; `test_perguntar_json_manda_response_format_e_le_json`; `test_conversar_le_tool_calls_com_argumentos_em_texto` (`'{"titulo": "Dentista"}'` → `{"titulo": "Dentista"}`); `test_argumentos_invalidos_viram_dict_vazio` (Review Focus 1); `test_sem_ferramentas_nao_manda_tools` (Review Focus 2: `openai_ferramentas="nao"` → corpo sem `"tools"`); `test_stream_entrega_texto_e_junta_tool_call_em_pedacos`; `test_chave_vai_no_cabecalho_so_se_existir`; `test_erros_mapeados` (parametrizado: ConnectionError, Timeout, 401, 404, 500); `test_listar_modelos`; `test_testar_ferramentas_grava_sim_e_nao`; `test_estado_nunca_lanca` (servidor fora → `{"pronto": False, "rodando": False, ...}`).
- [ ] **Step 2:** `pytest tests/test_motor_openai.py -v` → FAIL.
- [ ] **Step 3:** Implementar `app/motor_openai.py`.
- [ ] **Step 4:** `pytest tests/test_motor_openai.py -v` → PASS.
- [ ] **Step 5:** Commit `feat(motor): adaptador para servidores locais compatíveis com OpenAI`.

### Task 4: Adaptador do Claude com ferramentas, JSON e streaming

**Files:**
- Create: `app/motor_claude.py`
- Modify: `app/external_ai.py` (fica só `chave_configurada`, `get_client` e `ask_external_ai`, que passa a chamar `motor_claude.perguntar`)
- Test: `tests/test_motor_claude.py` (cliente falso no lugar de `external_ai.get_client`)

**Interfaces:**
- Consumes: `external_ai.get_client()`, erros da Task 1.
- Produces: as mesmas assinaturas da Task 3 (sem `testar_ferramentas`); `estado()` = `{"pronto": external_ai.chave_configurada(), "modelo": <modelo>, "ferramentas": "sim"}`; `listar_modelos()` = `[<modelo>]`; `aquecer` → `False`.
- Conversão: `converter_ferramentas(tools: list[dict]) -> list[dict]` de `{"type": "function", "function": {name, description, parameters}}` para `{"name", "description", "input_schema"}`; no streaming, cada ferramenta ganha `"eager_input_streaming": True`. Histórico em `messages` só com `user`/`assistant`; `system` no parâmetro `system`.
- Chamada: `client.beta.messages.create(model=..., max_tokens=16000, system=..., messages=..., tools=..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`; streaming com `client.beta.messages.stream(..., max_tokens=64000)`, texto por `text_delta` até começar um bloco `tool_use`, chamadas lidas de `get_final_message()`. Blocos `tool_use` → `{"nome": block.name, "argumentos": block.input}`; o input é validado como dict (senão `{}`). JSON: `output_config={"format": {"type": "json_schema", "schema": esquema}}` e `json.loads` do primeiro bloco de texto. `opcoes` do Ollama é ignorado.
- Erros: `anthropic.APIConnectionError` → `MotorIndisponivel`; `APITimeoutError` → `TempoEsgotado`; `AuthenticationError`/`PermissionDeniedError` → `ChaveInvalida`; `NotFoundError` → `ModeloNaoBaixado`; `APIStatusError` → `ErroMotorIA`; `stop_reason == "refusal"` → `ErroMotorIA("O Claude recusou o pedido.")`. Capturar do mais específico ao mais geral.

- [ ] **Step 1: Testes que falham** — `test_converter_ferramentas`; `test_conversar_devolve_chamada_de_ferramenta`; `test_conversar_sem_tool_choice_forcado` (o corpo não tem `tool_choice`); `test_manda_fallbacks_default`; `test_historico_vai_sem_system_em_messages` (Review Focus 5); `test_perguntar_json_usa_output_config`; `test_stream_para_de_entregar_texto_quando_chega_ferramenta`; `test_recusa_vira_erro`; `test_erros_mapeados` (parametrizado nas classes acima); `test_modelo_padrao_e_opus_5_5_e_respeita_env`.
- [ ] **Step 2:** `pytest tests/test_motor_claude.py -v` → FAIL.
- [ ] **Step 3:** Implementar `app/motor_claude.py` e enxugar `external_ai.py`.
- [ ] **Step 4:** `pytest tests/test_motor_claude.py tests/test_motor_ia.py -v` → PASS.
- [ ] **Step 5:** Commit `feat(motor): Claude com ferramentas, JSON e streaming`.

### Task 5: Orquestrador fala só com a camada

**Files:**
- Modify: `app/orchestrator.py` (linhas 186-198 aquecimento, 457-466 atalhos, 543-700 caminho do motor)
- Modify: `app/i18n.py` (remover `ferramentas_exigem_ollama_system`)
- Test: `tests/test_orquestrador_motor.py`, `tests/test_orquestrador_ferramentas.py`

**Interfaces:**
- Consumes: `motor_ia.adaptador()`, `motor_ia.e_local()`, `mensagem_erro_motor` (Task 1).
- Mudanças: aquecimento chama `motor_ia.adaptador().aquecer(...)` (só o Ollama faz algo); atalhos de agenda/desmarcar por código continuam só com `e_local()`; `usa_claude` vira `not motor_ia.e_local()` nos lugares onde significa "motor confiável" (guardar na memória/cache, limite diário de custo, `route`/`source`); o caminho com ferramentas (`com_ferramentas`) vale para **qualquer** motor quando a pesquisa web está desligada, com `motor_ia.adaptador().conversar(_stream)`; `system_claude`/`ferramentas_exigem_ollama_system` saem; `log_command(modelo=...)` usa `adaptador().estado()["modelo"]`; `except ErroMotorIA` cobre todos os motores. Nome `system_ollama()` vira `system_chat()` (mesmo texto).

- [ ] **Step 1: Testes que falham** — `test_claude_usa_ferramentas_e_propoe_evento` (adaptador falso devolve chamada `criar_evento` → resposta de proposta, como no Ollama); `test_openai_compativel_usa_ferramentas`; `test_claude_sem_chave_no_caminho_com_ferramentas` (Review Focus 4); `test_motor_local_nunca_chama_claude_em_falha` (openai_compativel com `MotorIndisponivel` → mensagem `erro_motor_servidor_indisponivel`, `motor_claude` não é chamado); `test_resposta_de_motor_local_nao_vai_para_memoria_sem_joinha` (vale para openai_compativel).
- [ ] **Step 2:** `pytest tests/test_orquestrador_motor.py tests/test_orquestrador_ferramentas.py -v` → FAIL nos novos.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Suíte inteira: `venv/bin/python -m pytest -q` → todos passam (eram 804 + os novos).
- [ ] **Step 5:** Commit `feat(motor): chat com ferramentas em qualquer motor`.

### Task 6: E-mails pela camada, presos ao motor local até o aceite

**Files:**
- Modify: `app/redator_email.py:150,214`, `app/resumo_email.py:14,118-119`
- Test: `tests/test_enviar_email.py`, `tests/test_resumo_email.py`

**Interfaces:**
- Consumes: `motor_ia.adaptador_para_emails()` (Task 2).
- Mudanças: `ia_local.perguntar_json(...)` → `motor_ia.adaptador_para_emails().perguntar_json(...)`; `ia_local.perguntar(...)` → `motor_ia.adaptador_para_emails().perguntar(...)`; o `except` do resumo passa a `(MotorIndisponivel, ModeloNaoBaixado)` de `erros_motor`. Nenhuma das duas chamadas recebe ferramentas.

- [ ] **Step 1: Testes que falham** — `test_resumo_com_claude_sem_aceite_usa_motor_local`; `test_resumo_com_openai_usa_openai`; `test_redator_com_claude_e_aceite_usa_claude`; `test_resumo_e_redator_nunca_mandam_ferramentas`.
- [ ] **Step 2:** rodar os dois arquivos → FAIL nos novos.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `venv/bin/python -m pytest -q` → todos passam.
- [ ] **Step 5:** Commit `feat(email): resumo e redator pela camada de motor`.

### Task 7: Estado, lista de modelos e teste pela API; documentação

**Files:**
- Modify: `app/main.py:189-212` (`/setup-info`) e rotas novas
- Modify: `docs/funcionalidades.md` (motores, ferramentas com o Claude, servidor local; privacidade dos e-mails **sem mudar** nesta parte), `README.md` (linha dos motores)
- Test: `tests/test_api_motor.py`

**Interfaces:**
- Consumes: `motor_ia.adaptador()`, `motor_openai.testar_ferramentas()`.
- Produces: `/setup-info` com `motor_pronto = adaptador().estado()["pronto"]` (campos atuais mantidos); `GET /motor/modelos?motor=<m>` → `{"modelos": [...]}` (Ollama: modelos já baixados de `/api/tags`; precisa de `ia_local.listar_modelos()`); `POST /motor/testar` → `{"conectou": bool, "ferramentas": "sim"|"nao", "modelos": [...]}` para `openai_compativel`. As duas rotas exigem a API key como as outras.

- [ ] **Step 1: Testes que falham** — `test_setup_info_pronto_com_openai`; `test_modelos_por_motor`; `test_testar_servidor_grava_ferramentas`; `test_rotas_novas_exigem_chave`.
- [ ] **Step 2:** `pytest tests/test_api_motor.py -v` → FAIL.
- [ ] **Step 3:** Implementar rotas e `ia_local.listar_modelos()`; atualizar a documentação.
- [ ] **Step 4:** `venv/bin/python -m pytest -q` → todos passam.
- [ ] **Step 5: Teste à mão no PC do Miguel** — backend com o Ollama: chat, "o que tenho amanhã?", marcar e desmarcar evento, resumo da manhã: tudo igual a antes. Depois `motor_ia=openai_compativel` com `openai_url=http://localhost:11434/v1` (o próprio Ollama fala OpenAI) e `openai_modelo=qwen2.5:3b`: `POST /motor/testar`, chat e um pedido de evento. Claude só se houver chave.
- [ ] **Step 6:** Commit `feat(api): estado, modelos e teste do motor de IA`.
