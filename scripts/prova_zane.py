"""
Prova do Zane: conhecimento geral e trabalho de secretário.

Roda o Zane pelo caminho real (orchestrator.handle_command) num banco
temporário, com agenda e Gmail falsos, e imprime um relatório em Markdown.
Precisa do Ollama rodando; nada é enviado para fora do PC.

    python scripts/prova_zane.py --curta
    python scripts/prova_zane.py --modelo qwen3:4b --saida prova.md

Os pedidos reais do Zane instalado entram só como contagem de acertos.
Docs: docs/superpowers/specs/2026-12-18-prova-zane-design.md
"""
import argparse
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prova import ambiente, corrigir, itens, reais, relatorio, temperatura  # noqa: E402

BANCO_REAL = os.path.expanduser("~/.config/Zane/ZaneBackend/data/zane.db")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    versao = parser.add_mutually_exclusive_group()
    versao.add_argument("--curta", action="store_true", help="versão curta (~50 itens)")
    versao.add_argument("--peneira", action="store_true",
                        help="a curta mais todas as de português (68 itens), para comparar modelos")
    parser.add_argument("--modelo", help="modelo do Ollama (padrão: o do Zane)")
    parser.add_argument("--saida", help="grava o relatório neste arquivo")
    parser.add_argument("--banco-real", default=BANCO_REAL, help="banco do Zane instalado (só leitura)")
    parser.add_argument("--limite", type=int, help="só os N primeiros itens de cada bloco (teste rápido)")
    parser.add_argument("--bloco", choices=("gerais", "secretario", "pc"), help="roda só um dos blocos da prova")
    parser.add_argument("--conjunto", choices=("ajuste", "final", "todos"), default="todos",
                        help="com --bloco pc: quais pedidos (o final só se mede no fim)")
    parser.add_argument("--areas", help="só estas áreas das gerais, separadas por vírgula (ex.: historia,impossivel)")
    parser.add_argument("--sem-reais", action="store_true", help="não roda os pedidos reais")
    parser.add_argument("--fonte", choices=("modelo", "offline", "online"), default="modelo",
                        help="fonte de consulta (Wikipédia) usada na prova")
    parser.add_argument("--zim", help="arquivo .zim da Wikipédia (com --fonte offline)")
    args = parser.parse_args()

    pasta = ambiente.isolar_banco()
    monitor = temperatura.Monitor()
    monitor.iniciar()
    try:
        return (_rodar_pc if args.bloco == "pc" else _rodar)(args, monitor, pasta)
    finally:
        monitor.parar()
        ambiente.limpar(pasta)


def _rodar_pc(args, monitor, pasta) -> int:
    """Ações do PC: a prova inteira roda numa home falsa; nada é aberto nem instalado."""
    ambiente.preparar(modelo=args.modelo)
    ambiente.preparar_pc(pasta)
    from app import ia_local, orchestrator

    ia_local.aquecer(orchestrator.system_chat(), orchestrator.ferramentas_do_chat())  # como no boot do Zane
    pedidos = itens.carregar_pc(args.conjunto)[:args.limite]
    resultados, pausa = [], 0.0
    for n, item in enumerate(pedidos, 1):
        pausa += monitor.esperar()
        obtido = ambiente.executar_pc(item["pedido"])
        nota = corrigir.corrigir_pc(item, obtido)
        resultados.append({**item, "nota": nota, "obtida": obtido["ferramenta"], "response": obtido["response"],
                           "segundos": obtido["segundos"]})
        print(f"[{n}/{len(pedidos)}] {item['id']} {nota} {obtido['segundos']:.1f} s "
              f"{obtido['ferramenta']} {obtido['argumentos']}", flush=True)
    _entregar(relatorio.montar_pc(resultados, {"conjunto": args.conjunto, "modelo": ia_local.modelo(),
                                               "data": datetime.now().strftime("%Y-%m-%d %H:%M"), "pausa_min": pausa / 60}),
              args.saida)
    return 0


def _entregar(texto: str, saida: str | None) -> None:
    print("\n" + texto)
    if saida:
        with open(saida, "w", encoding="utf-8") as f:
            f.write(texto)


def _rodar(args, monitor, pasta) -> int:
    ambiente.preparar(modelo=args.modelo, fonte=args.fonte, zim=args.zim)
    ambiente.preparar_pc(pasta)  # as ferramentas do PC também são oferecidas aqui: só na home falsa
    from app import config, ia_local

    gerais, secretario = itens.carregar(curta=args.curta, peneira=args.peneira)
    if args.areas:
        gerais = [i for i in gerais if i["area"] in args.areas.split(",")]
    if args.bloco == "gerais":
        secretario = []
    elif args.bloco == "secretario":
        gerais = []
    reais_itens = [] if args.sem_reais else reais.carregar(args.banco_real)
    if args.limite:
        gerais, secretario, reais_itens = gerais[:args.limite], secretario[:args.limite], reais_itens[:args.limite]
    total = len(gerais) + len(secretario)
    pausa = 0.0
    hoje = date.today()

    res_gerais = []
    for n, item in enumerate(gerais, 1):
        pausa += monitor.esperar()
        obtido = ambiente.executar(item["pergunta"])
        nota = corrigir.corrigir_geral(item, obtido["response"], obtido["source"])
        res_gerais.append({**item, "resposta": obtido["response"], "nota": nota, "segundos": obtido["segundos"],
                           "fonte": obtido["fonte"], "artigos": obtido["artigos"]})
        print(f"[{n}/{total}] {item['id']} {nota} {obtido['segundos']:.1f} s", flush=True)

    res_sec = []
    for n, item in enumerate(secretario, len(gerais) + 1):
        pausa += monitor.esperar()
        obtido = ambiente.executar(item["pedido"])
        ok, motivo = corrigir.corrigir_secretario(item, obtido, hoje)
        res_sec.append({**item, "response": obtido["response"], "ok": ok, "motivo": motivo,
                        "segundos": obtido["segundos"]})
        print(f"[{n}/{total}] {item['id']} {'ok' if ok else motivo} {obtido['segundos']:.1f} s", flush=True)

    bloco_reais = None
    if reais_itens:
        acertos = 0
        for n, item in enumerate(reais_itens, 1):
            pausa += monitor.esperar()
            ok, _ = corrigir.corrigir_secretario(item, ambiente.executar(item["pedido"]), hoje)
            acertos += ok
            print(f"[real {n}/{len(reais_itens)}] {'ok' if ok else 'errou'}", flush=True)
        bloco_reais = {"acertos": acertos, "total": len(reais_itens)}

    info = {"motor": config.get_setting("motor_ia", "ollama"), "modelo": ia_local.modelo(),
            "data": datetime.now().strftime("%Y-%m-%d %H:%M"), "versao": "peneira" if args.peneira else "curta" if args.curta else "completa",
            "memoria_gb": ambiente.memoria_modelo_gb(ia_local.modelo()),
            "pausa_min": pausa / 60, "fonte": args.fonte}
    _entregar(relatorio.montar(res_gerais, res_sec, bloco_reais, info), args.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
