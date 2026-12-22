# Comparação de modelos base — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Escolher, com a prova, se algum modelo local substitui o `qwen2.5:3b`.

**Architecture:** O Zane passa a desligar o "pensar" em toda chamada ao Ollama. A prova ganha uma versão "peneira" e mostra a memória do modelo. Depois, os modelos rodam um por vez: peneira para todos, completa para os dois melhores e o atual.

**Tech Stack:** Python 3, `requests`, pytest, Ollama 0.40.25.

**Spec:** `docs/superpowers/specs/2026-12-22-modelos-base-design.md`

## Global Constraints

- Nenhum modelo é baixado ou apagado sem ok do Miguel.
- Perguntas da prova não mudam; o corretor corrigido vale para todos os modelos.
- Provas na tomada, um modelo por vez.
- `MODELO_PADRAO` só muda com confirmação do Miguel.
- Testes: `venv/bin/python -m pytest -q` ao fim de cada task (hoje 1165).

## Review Focus

1. Modelo que não pensa recebe `think: false` → responde normalmente (testado ao vivo em 22/12; repetir na Task 3).
2. Ollama para no fim da prova → o relatório sai mesmo assim, com memória "não medida" (teste na Task 2).
3. Resposta certa com "não tenho esse tipo de..." no meio → continua contando como acerto (teste na Task 2).
4. `--curta` e `--peneira` juntas → erro claro, não uma escolha silenciosa (teste na Task 2).
5. Modelo mostra o "pensamento" no texto mesmo com `think: false` → sai na checagem inicial (Task 3).

---

### Task 1: Desligar o "pensar"

**Files:** Modify `app/ia_local.py` (`_corpo`); Test `tests/test_ia_local.py`

- [x] Teste: o corpo enviado por `perguntar`, `perguntar_json`, `conversar_stream` e `aquecer` tem `think` igual a `False`. Rodar → FAIL.
- [x] Implementar em `_corpo`, por onde passam todas as chamadas. Suíte → PASS.
- [x] Commit `feat(ia-local): desligar o "pensar" dos modelos`

### Task 2: Prova — "não sei", peneira e memória

**Files:** Modify `prova/corrigir.py`, `prova/itens.py`, `prova/ambiente.py`, `prova/relatorio.py`, `scripts/prova_zane.py`; Test `tests/test_prova_*.py`

**Interfaces:**
- `itens.carregar(curta: bool = False, pasta: str = PASTA, peneira: bool = False)`
- `ambiente.memoria_modelo_gb(nome: str) -> float | None` (lê `/api/ps`; `None` se não der)
- `info["memoria_gb"]` no relatório: "Memória do modelo: 2.2 GB" ou "não medida"

- [x] Testes: variações de "não tenho esse tipo de informação" contam como `nao_sei`; resposta certa continua `acertou`; peneira tem 48 gerais (22 de português) e 20 de secretário; memória com Ollama parado é `None`; `--curta --peneira` dá erro. Rodar → FAIL.
- [x] Implementar. Suíte → PASS.
- [x] Commit `feat(prova): peneira de modelos e memória no relatório`

### Task 3: Baixar e checar os modelos (precisa do ok do Miguel)

- [ ] `ollama pull` de `qwen3.5:4b-q4_K_M`, `qwen3.5:2b-q4_K_M`, `qwen3:4b-instruct`, `ministral-3:3b`, `granite4:3b` (~13 GB).
- [ ] Para cada um: `scripts/prova_zane.py --limite 2 --sem-reais --modelo <m>`. Sai quem der erro, mostrar o pensamento ou não chamar ferramenta.

### Task 4: Peneira

- [ ] Os aprovados e o atual: `scripts/prova_zane.py --peneira --sem-reais --fonte offline --zim ~/.cache/zane-fonte-teste/data/wikipedia/wikipedia_pt_all_mini_2026-05.zim --modelo <m> --saida <arquivo>`.
- [ ] Cortar quem passar de 15 s em média ou ficar abaixo de 17/20 no secretário. Passam os dois com mais gerais; desempate pelo português.

### Task 5: Final e decisão

- [ ] Os dois e o atual fazem a completa (mesmo comando, sem `--peneira`), no mesmo dia.
- [ ] Conferir à mão as impossíveis marcadas como "inventou".
- [ ] Aplicar a regra do design, anotar a tabela e a decisão abaixo e commitar.
- [ ] Se houver vencedor: conferir a licença e pedir confirmação ao Miguel antes de mudar o padrão.

## Resultado

(preencher na Task 5)
