"""
Grava os exemplos de treino em JSONL (feitos por código; nada pessoal, nada da prova).

    python scripts/gerar_treino.py roteador --saida roteador.jsonl
    python scripts/gerar_treino.py chat --saida chat.jsonl [--zim wikipedia.zim]

`chat` também grava ferramentas.json ao lado, para o notebook do Colab.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prova import ambiente  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("alvo", choices=("roteador", "chat"))
    p.add_argument("--saida", required=True)
    p.add_argument("--quantos", type=int, default=4000, help="pedidos de secretário")
    p.add_argument("--zim", help="Wikipédia offline: acrescenta perguntas para responder com um trecho")
    p.add_argument("--trechos", type=int, default=1200)
    args = p.parse_args()
    pasta = ambiente.isolar_banco()
    try:
        from app import config, database, ferramentas
        database.init_db()
        config.ensure_defaults()
        from treino import gerar, wikipedia
        if args.alvo == "roteador":
            linhas = [{"system": gerar.SYSTEM_ROTEADOR, **x} for x in gerar.roteador(args.quantos)]
        else:
            trechos = wikipedia.perguntas(args.zim, args.trechos) if args.zim else []
            linhas = gerar.chat(args.quantos, trechos)
            with open(os.path.join(os.path.dirname(os.path.abspath(args.saida)), "ferramentas.json"), "w", encoding="utf-8") as f:
                json.dump(ferramentas.DEFINICOES, f, ensure_ascii=False)
        with open(args.saida, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in linhas)
        print(f"{len(linhas)} exemplos em {args.saida}")
        return 0
    finally:
        ambiente.limpar(pasta)


if __name__ == "__main__":
    sys.exit(main())
