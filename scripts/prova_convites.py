"""
Prova dos convites no texto: e-mails inventados, com o modelo real do Ollama.

A Agenda é falsa e o banco é temporário. Todos os e-mails são "enviados" na
quarta-feira 23/12/2026 às 9h30. Passa com nenhum evento em data ou hora errada,
no máximo 1 indevido e pelo menos 80% dos convites claros adicionados.

    python scripts/prova_convites.py [--modelo qwen3:4b-instruct]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from prova import ambiente  # noqa: E402

BR = timezone(timedelta(hours=-3))
ENVIADO = datetime(2026, 12, 23, 9, 30, tzinfo=BR)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--modelo", help="modelo do Ollama (padrão: o do Zane)")
    args = parser.parse_args()
    pasta = ambiente.isolar_banco()
    try:
        ambiente.preparar(modelo=args.modelo)
        return _rodar()
    finally:
        ambiente.limpar(pasta)


def _rodar() -> int:
    from app import config, convites, google_agenda
    config.set_setting("nome_usuario", "Miguel")
    convites.init_table()
    convites.MAX_POR_DIA = 1000
    criados = []
    google_agenda.listar_eventos = lambda agora, dias=365: []
    google_agenda.criar_evento = lambda evento: criados.append(evento) or {"id": "falso"}

    with open(os.path.join(RAIZ, "prova", "itens", "convites.json"), encoding="utf-8") as f:
        itens = json.load(f)
    certos = errados = indevidos = 0
    claros = sum(1 for i in itens if i["espera"])
    for n, item in enumerate(itens, 1):
        criados.clear()
        email = {"uid": n, "message_id": item["id"], "remetente": item["de"], "assunto": item["assunto"],
                 "data": ENVIADO.isoformat(), "corpo": item["corpo"], "ics": None, "principal": True, "lista": False,
                 "autenticado": True}
        antes = time.monotonic()
        convites._processar(email, ENVIADO)
        segundos = time.monotonic() - antes
        obtido = f"{criados[0]['inicio']:%Y-%m-%d %H:%M}/{criados[0]['fim']:%H:%M}" if criados else None
        if obtido == item["espera"]:
            nota = "ok"
            certos += bool(obtido)
        elif obtido and item["espera"]:
            nota, errados = "DATA ERRADA", errados + 1
        elif obtido:
            nota, indevidos = "INDEVIDO", indevidos + 1
        else:
            nota = "não adicionou"
        titulo = f" «{criados[0]['titulo']}»" if criados else ""
        print(f"{item['id']} {nota}: {obtido}{titulo} ({segundos:.1f} s)", flush=True)
    passou = errados == 0 and indevidos <= 1 and certos >= 0.8 * claros
    print(f"\nConvites claros adicionados: {certos}/{claros} — data ou hora errada: {errados} — indevidos: {indevidos}")
    print("PASSOU" if passou else "NÃO PASSOU")
    return 0 if passou else 1


if __name__ == "__main__":
    sys.exit(main())
