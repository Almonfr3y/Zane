#!/usr/bin/env python3
"""
Mede a busca na Wikipédia offline sem chamar o modelo: o trecho que iria para
ele traz a resposta?

- certo: a resposta está no trecho;
- enganoso: há trecho, mas sem a resposta;
- sem trecho: nada foi entregue (o modelo responde com o que sabe).

As perguntas de prova/itens/busca.json têm dois grupos. As regras só podem ser
ajustadas olhando o grupo "ajuste"; do grupo "reserva" o script mostra só os
totais, a não ser com --abrir-reserva (depois disso ela não serve mais como
medida isenta).

    python scripts/medir_busca.py --zim wikipedia_pt_all_mini.zim
"""
import argparse
import json
import os
import sys
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from app import config, fonte_consulta  # noqa: E402
from prova.corrigir import _contem, normalizar  # noqa: E402

RESULTADOS = ("certo", "enganoso", "sem trecho")


def medir(itens: list[dict], zim: str) -> list[tuple[dict, str, str]]:
    """(item, resultado, trecho) de cada pergunta."""
    ajustes = {"fonte_consulta": "wikipedia_offline", "fonte_zim_arquivo": zim, "pesquisa_web_ativa": "false"}
    medidos = []
    with mock.patch.object(config, "get_setting", lambda chave, padrao=None: ajustes.get(chave, padrao)):
        for item in itens:
            bloco = fonte_consulta.bloco_contexto(fonte_consulta.consultar(item["pergunta"]), item["pergunta"])
            trecho = bloco.partition("\n")[2]
            if not trecho:
                resultado = "sem trecho"
            else:
                norm = normalizar(trecho)
                resultado = "certo" if any(_contem(norm, a) for a in item["aceitas"]) else "enganoso"
            medidos.append((item, resultado, trecho))
    return medidos


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--zim", required=True)
    p.add_argument("--itens", default=os.path.join(RAIZ, "prova", "itens", "busca.json"))
    p.add_argument("--erros", action="store_true", help="mostra os erros do grupo de ajuste")
    p.add_argument("--tudo", action="store_true", help="mostra também os acertos do grupo de ajuste")
    p.add_argument("--abrir-reserva", action="store_true", help="mostra os erros da reserva (só no fim)")
    args = p.parse_args()
    if not os.path.isfile(args.zim):
        p.error(f"arquivo não encontrado: {args.zim}")
    with open(args.itens, encoding="utf-8") as f:
        medidos = medir(json.load(f), args.zim)
    for grupo in sorted({i.get("grupo", "ajuste") for i, _, _ in medidos}):
        do_grupo = [m for m in medidos if m[0].get("grupo", "ajuste") == grupo]
        contas = " / ".join(f"{r} {sum(m[1] == r for m in do_grupo)}" for r in RESULTADOS)
        print(f"{grupo} ({len(do_grupo)}): {contas}")
        visivel = args.abrir_reserva if grupo == "reserva" else args.erros or args.tudo
        for item, resultado, trecho in do_grupo:
            if visivel and (args.tudo or resultado != "certo"):
                print(f"  [{resultado}] {item['id']} {item['pergunta']}\n      " + trecho.replace("\n", "\n      "))


if __name__ == "__main__":
    main()
