# Treino

Como ensinar um modelo a ser um Zane melhor. O treino serve para **jeito de
responder, ferramentas e regras** (gramática, por exemplo). Para **fatos**, a
fonte de consulta (Wikipédia) funciona melhor e não precisa de treino.

## Os dados

São feitos só por código, de listas escritas à mão (`treino/listas.py`) e, se
você passar o arquivo offline, de fichas técnicas da Wikipédia. Não há dado
pessoal nem API paga. Nenhuma pergunta da prova entra (`tests/test_treino.py`
confere), senão a prova deixaria de medir alguma coisa.

```bash
python scripts/gerar_treino.py roteador --saida roteador.jsonl
python scripts/gerar_treino.py chat --saida chat.jsonl --zim wikipedia_pt_all_mini.zim
```

## Modelo principal (4B), no Colab

Precisa de GPU. Abra `treino/treino_zane_colab.ipynb` no Google Colab e siga as
células: envie `chat.jsonl` e `ferramentas.json`, treine e baixe o `.gguf`.
O formato é o mesmo que o app manda ao modelo.

## Roteador (0,6B), neste computador

Um modelo bem pequeno que só diz o que o pedido quer (`evento: Dentista`,
`emails`, `conversa`…). É um experimento: **o app ainda não usa**.

```bash
python3.12 -m venv ~/.cache/zane-treino/venv      # separado do Zane: o torch é grande
~/.cache/zane-treino/venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
~/.cache/zane-treino/venv/bin/pip install transformers peft
~/.cache/zane-treino/venv/bin/python scripts/treinar_roteador.py \
    --base Qwen/Qwen3-0.6B --dados roteador.jsonl --saida modelos/roteador --minutos 30
```

O treino pausa quando o processador passa de 80 °C por mais de 1 minuto.
