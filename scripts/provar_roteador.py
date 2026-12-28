"""
Prova do roteador: os 100 pedidos e as perguntas gerais da prova do Zane, mais
as frases escritas à mão de treino/teste_roteador.json. Nada disso entra no treino.

    python scripts/provar_roteador.py --modelo zane-roteador
"""
import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import date

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from prova.temperatura import Monitor  # noqa: E402
from treino.gerar import SYSTEM_ROTEADOR, normalizar  # noqa: E402
from treino.regras import conferir  # noqa: E402

URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
TIPOS = {"criar_evento": "evento", "desmarcar": "desmarcar", "ver_emails": "emails", "escrever_email": "escrever", "agenda": "agenda"}


def carregar() -> list[dict]:
    def ler(*partes):
        with open(os.path.join(RAIZ, *partes), encoding="utf-8") as f:
            return json.load(f)
    # Desmarcar o que não está na agenda também é "desmarcar": aí não há título esperado.
    return ([{"bloco": "prova", "pedido": i["pedido"], "tipo": TIPOS[i["tipo"]], "titulo_contem": i["espera"].get("titulo_contem", "")}
             for i in ler("prova", "itens", "secretario.json")]
            + [{"bloco": "gerais", "pedido": i["pergunta"], "tipo": "conversa", "titulo_contem": ""}
               for i in ler("prova", "itens", "gerais.json")]
            + [{"bloco": "à mão", **i} for i in ler("treino", "teste_roteador.json")]
            + [{"bloco": "cego", **i} for i in ler("treino", "teste_cego.json")])


def perguntar(modelo: str, pedido: str) -> tuple[str, float]:
    inicio = time.time()
    r = requests.post(f"{URL}/api/chat", timeout=60, json={
        "model": modelo, "stream": False, "think": False, "keep_alive": "2m",
        "messages": [{"role": "system", "content": SYSTEM_ROTEADOR}, {"role": "user", "content": pedido}],
        "options": {"temperature": 0, "num_predict": 40, "num_ctx": 1024}})
    r.raise_for_status()
    return r.json()["message"]["content"].strip(), time.time() - inicio


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--modelo", required=True)
    p.add_argument("--regras", action="store_true", help="passa a resposta pela trava de treino/regras.py")
    args = p.parse_args()
    total, tipo_certo, certo, tempos, confusoes = Counter(), Counter(), Counter(), [], Counter()
    perguntar(args.modelo, "oi")  # carregar o modelo não conta no tempo
    monitor = Monitor()
    monitor.iniciar()
    try:
        for i in carregar():
            monitor.esperar()
            resposta, segundos = perguntar(args.modelo, i["pedido"])
            tempos.append(segundos)
            if args.regras:
                resposta = conferir(resposta, i["pedido"], date.today())
            tipo, _, titulo = resposta.partition(":")
            total[i["bloco"]] += 1
            if tipo.strip() != i["tipo"]:
                confusoes[(i["tipo"], tipo.strip()[:20])] += 1
                print(f"✗ [{i['bloco']}] {i['pedido']} → {resposta[:60]!r} (era {i['tipo']})")
                continue
            tipo_certo[i["bloco"]] += 1
            if normalizar(i["titulo_contem"]) in normalizar(titulo):
                certo[i["bloco"]] += 1
            else:
                print(f"~ [{i['bloco']}] {i['pedido']} → {resposta[:60]!r} (título sem {i['titulo_contem']!r})")
    finally:
        monitor.parar()
    print("\n| Bloco | Ação certa | Ação e título certos |\n|---|---|---|")
    for bloco, n in total.items():
        print(f"| {bloco} | {tipo_certo[bloco]}/{n} | {certo[bloco]}/{n} |")
    # O pior erro: mexer na agenda ou no e-mail quando a pessoa só estava conversando.
    print(f"\nConversa que virou ação: {sum(n for (era, foi), n in confusoes.items() if era == 'conversa')}")
    print(f"Tempo: médio {sum(tempos) / len(tempos):.2f} s, máximo {max(tempos):.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
