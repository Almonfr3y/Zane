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

### Resultado (29/12/2026, T4 grátis, 415 passos, 1h23)

**Não trocar.** O modelo treinado (`zane-4b`) piorou em conhecimento geral. Mesma
prova, mesma Wikipédia offline:

| Área | Atual (`qwen3:4b-instruct`) | Treinado |
|---|---|---|
| português | 13/22 | 13/22 |
| literatura | 21/22 | 21/22 |
| história | 20/22 | 16/22 |
| geografia | 19/22 | 18/22 |
| ciências | 21/22 | 18/22 |
| matemática | 22/22 | 21/22 |
| **total** | **116/132** | **107/132** |
| inventou nas impossíveis | 0/18 | 0/18 |
| pedidos de secretário | 99/100 | 100/100 |

Em 10 das 132 perguntas com resposta ele disse "não sei", até nas fáceis (maior
planeta, pirâmides de Gizé). Causa provável, ainda não testada: nos dados, toda
pergunta de conhecimento geral sem trecho da Wikipédia tem "não sei" como resposta
(80 exemplos); as respondidas sem trecho são só de língua portuguesa.

O erro de validação caiu de 0,024 para 0,012 e não mostrou o problema, porque a
validação sai dos mesmos dados. Só a prova mostrou.

Antes do próximo treino:

- manter os exemplos de ferramentas: os pedidos de secretário não pioraram;
- incluir perguntas gerais fáceis, sem trecho e com resposta, que não estejam na prova;
- reduzir os "não sei" e variar mais as perguntas (hoje são 20, repetidas 4 vezes);
- rever os exercícios de português: não melhoraram a nota.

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

Para usar o resultado no Ollama sem GPU, converta para GGUF com o
`convert_hf_to_gguf.py` do [llama.cpp](https://github.com/ggml-org/llama.cpp)
(`--outtype q8_0`) e crie o modelo com um `Modelfile` que aponte para o arquivo
(`FROM ./roteador-q8.gguf` e `PARAMETER stop "<|im_end|>"`). Depois:

```bash
python scripts/provar_roteador.py --modelo zane-roteador
```

### Resultado (28/12/2026, i3-1215U, 0,6 GB em disco)

| Ação certa | 1ª rodada (28 min) | 2ª rodada (+ 11 min) | 2ª com a trava |
|---|---|---|---|
| Pedidos da prova | 87/100 | 100/100 | 100/100 |
| Perguntas gerais (é só conversa) | 122/150 | 147/150 | 149/150 |
| Frases à mão | 49/60 | 56/60 | 56/60 |
| Teste cego | — | 35/40 | 35/40 |
| Conversa que virou ação | 33 | 9 | 5 |
| Tempo médio | 0,64 s | 0,52 s | 0,47 s |

Os dados da 2ª rodada foram corrigidos olhando os erros da 1ª ("quem escreveu
X?" virava e-mail). O **teste cego** foi escrito depois da 1ª rodada, sem entrar nos
dados, e é a melhor medida em frases novas: 35/40 (o mesmo modelo, sem treino, faz
6/40). A trava foi escrita depois de ver esses resultados, então a última coluna
não é cega. O modelo principal acerta 95/100
pedidos da prova, em uns 8 s; a comparação não é direta, porque ele também
precisa acertar data e hora.

Antes de usar no app, falta:

- **Conversa não pode virar ação.** A trava por código (`treino/regras.py`:
  escrever exige um endereço, marcar exige um dia, o título só usa palavras do
  pedido) baixou de 9 para 5 casos; faltam os outros.
- Decidir se vale carregar mais um modelo na memória.
