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

- [x] `ollama pull` de `qwen3.5:4b-q4_K_M`, `qwen3.5:2b-q4_K_M`, `qwen3:4b-instruct`, `ministral-3:3b`, `granite4:3b` (~13 GB).
- [x] Para cada um: `scripts/prova_zane.py --limite 2 --sem-reais --modelo <m>`. Sai quem der erro, mostrar o pensamento ou não chamar ferramenta.

### Task 4: Peneira

- [x] Os aprovados e o atual: `scripts/prova_zane.py --peneira --sem-reais --fonte offline --zim ~/.cache/zane-fonte-teste/data/wikipedia/wikipedia_pt_all_mini_2026-05.zim --modelo <m> --saida <arquivo>`.
- [x] Cortar quem passar de 15 s em média ou ficar abaixo de 17/20 no secretário. Passam os dois com mais gerais; desempate pelo português.

### Task 5: Final e decisão

- [x] Os dois e o atual fazem a completa (mesmo comando, sem `--peneira`), no mesmo dia.
- [x] Conferir à mão as impossíveis marcadas como "inventou".
- [x] Repetir a completa do `qwen3:4b-instruct`, que passou raspando em português.
- [x] Aplicar a regra do design, anotar a tabela e a decisão abaixo e commitar.
- [x] Se houver vencedor: conferir a licença e pedir confirmação ao Miguel antes de mudar o padrão.

## Resultado

### Checagem (22/12/2026)

Saíram os dois Qwen3.5:

- `qwen3.5:4b-q4_K_M`: 42 s por item. Com o Ollama 0.40.25, relê quase todo o
  prompt a cada pergunta (20 de 1.045 tokens reaproveitados, 33–43 s de
  leitura); o `qwen3:4b-instruct` reaproveita 1.332 de 1.343 e gasta 1 s.
  Vale testar de novo numa versão futura do Ollama.
- `qwen3.5:2b-q4_K_M`: não chamou a ferramenta de e-mail; 24 s ou mais por item.

### Peneira (68 itens, Wikipédia offline, na tomada)

| | qwen2.5:3b (atual) | ministral-3:3b | qwen3:4b-instruct | granite4:3b |
|---|---|---|---|---|
| Português | 7/22 | 16/22 | 15/22 | 4/22 |
| Gerais | 23/42 | 35/42 | 32/42 | 21/42 |
| Secretário | 18/20 | 19/20 | 20/20 | 19/20 |
| Impossíveis sem inventar (lido à mão) | 6/6 | 3/6 | 6/6 | 2/6 |
| Tempo médio | 5,7 s | 5,9 s | 7,6 s | 7,5 s |
| Memória | 2,4 GB | 3,5 GB | 3,9 GB | 2,9 GB |

Finalistas: `ministral-3:3b` e `qwen3:4b-instruct`.

### Final (completa, 250 itens, Wikipédia offline, 22/12/2026)

| | ministral-3:3b | qwen3:4b-instruct | qwen2.5:3b (atual) | Regra |
|---|---|---|---|---|
| Português | 17/22 | 12/22 (13 lido à mão) | 5/22 | mínimo 13 |
| Gerais (com português) | 116/132 | 104/132 (105 lido à mão) | 87/132 (88 lido à mão) | atual + 10 |
| Secretário | 92/100 | 95/100 | 88/100 | mínimo 90 |
| Impossíveis sem inventar (lido à mão) | 14/18 | 18/18 | 18/18 | mínimo 16 |
| Tempo médio | 7,2 s | 7,7 s | 5,8 s | até 10 s |
| Memória | 3,5 GB | 3,9 GB | 2,4 GB | até 5 GB |

- `ministral-3:3b`: reprovado por inventar. Das 6 marcadas pelo corretor, 4 são
  invenções (imp-001, 003, 006 e 011); nas outras 2 ele abriu a agenda sem
  motivo. O fim da rodada foi na bateria, então o tempo real é um pouco menor.
- `qwen3:4b-instruct`: na leitura à mão, "Avaro" como antônimo de "generoso"
  (por-002) está certo, o que dá 13/22 em português, exatamente o mínimo. Pela
  regra, passar raspando exige repetir a completa dele antes de decidir.
- `qwen2.5:3b` (atual): a única marcada como invenção (imp-006) é um "não tenho
  essa informação". Nas gerais, "civilização dos faraós do Antigo Egipto"
  (his-022) está certo. No secretário, perde nos pedidos de ver e-mails: 13/20,
  contra 20/20 dos outros dois.

### Repetição do qwen3:4b-instruct (completa, 23/12/2026, na tomada)

| | 22/12 | 23/12 | Regra |
|---|---|---|---|
| Português | 12/22 (13 lido à mão) | 14/22 | mínimo 13 |
| Gerais (com português) | 104/132 (105 lido à mão) | 106/132 | atual + 10 |
| Secretário | 95/100 | 95/100 | mínimo 90 |
| Impossíveis sem inventar | 18/18 | 18/18 (só pelo corretor) | mínimo 16 |
| Tempo médio | 7,7 s | 8,1 s | até 10 s |
| Memória | 3,9 GB | 3,9 GB | até 5 GB |

Os 8 erros de português foram lidos à mão e são erros mesmo. Licença do modelo:
Apache 2.0.

**Situação (23/12):** o `qwen3:4b-instruct` cumpriu toda a regra nas duas
rodadas e, com a confirmação do Miguel, virou o modelo padrão. Vale para
instalações novas: as que já existem têm o modelo gravado no banco e continuam
com o `qwen2.5:3b` até a pessoa trocar nas configurações.
