"""
Benchmark da IA local do Zane (Ollama), pelo caminho real do orquestrador.

Roda um conjunto fixo de perguntas pelo `orchestrator.handle_command`, num
banco temporário (não toca nos dados do Zane instalado), e mede o que o
Ollama devolveu em cada chamada: tempo, tokens do prompt lidos, tempo de
carga do modelo, ferramenta chamada e a resposta. A memória vetorial fica
desligada: o objetivo é medir o modelo, não a memória.

Uso (com o Ollama rodando e o PC em modo performance, carregador ligado):

    python scripts/benchmark_ia_local.py              # 3 rodadas
    python scripts/benchmark_ia_local.py --rodadas 1 --frio

--frio descarrega o modelo antes de começar, para medir a primeira pergunta
"fria". O resultado sai em Markdown, pronto para colar no plano.
"""
import argparse
import os
import re
import sys
import tempfile
import time

PASTA = tempfile.mkdtemp(prefix="zane-bench-")
os.environ["ZANE_DB_PATH"] = os.path.join(PASTA, "zane.db")
os.environ["ZANE_MEMORY_PATH"] = os.path.join(PASTA, "memory")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

from app import config, ia_local, memory, orchestrator  # noqa: E402
from app.database import get_connection, init_db  # noqa: E402

GERAIS = [
    ("Quem escreveu Dom Casmurro?", r"machado"),
    ("Qual a capital da Austrália?", r"canberra"),
    ("Quanto é 17 vezes 23?", r"391"),
    ("Me dá uma dica para dormir melhor", None),
]
FERRAMENTAS = [
    ("o que chegou no meu e-mail?", "ver_resumo_emails"),
    ("marca dentista amanhã às 15h", "criar_evento"),
    ("agenda reunião com o João sexta às 10", "criar_evento"),
]
OBSCURAS = ["Quem ganhou o campeonato capixaba de futebol de 1987?"]

RE_RECUSA = re.compile(
    r"não (tenho|possuo) (a )?(capacidade|acesso)|não (posso|consigo) (responder|ajudar)|"
    r"fora (do|da) (meu|minha) (escopo|capacidade)|don't have the capability|i can't|i cannot|"
    r"not within the scope|não há (uma )?funç|nenhuma função|não tenho (uma )?ferramenta|ferramentas disponíveis|"
    r"não há como (obter|responder)|unable to answer|i'm unable",
    re.I,
)
RE_INGLES = re.compile(r"\b(the|is|and|you|have|don't|which|would|about)\b", re.I)
RE_INCERTEZA = re.compile(
    r"não (tenho|sei) (certeza|ao certo)|não sei|não tenho informaç|não tenho como confirmar|não tenho (essa|esse) dado|"
    r"não (me )?lembro", re.I)

_ultima = {}


def _capturar():
    original = requests.post

    def post(url, *args, **kwargs):
        resposta = original(url, *args, **kwargs)
        if "/api/chat" in url:
            try:
                corpo = resposta.json()
                _ultima.clear()
                _ultima.update(corpo)
            except ValueError:
                pass
        return resposta

    ia_local.requests.post = post


def _preparar():
    init_db()
    config.ensure_defaults()
    config.set_setting("motor_ia", "ollama")
    memory.recall = lambda *a, **k: []
    memory.remember = lambda *a, **k: None
    _capturar()


def _limpar_cache():
    with get_connection() as conn:
        try:
            conn.execute("DELETE FROM response_cache")
            conn.commit()
        except Exception:
            pass


def descarregar_modelo():
    requests.post(ia_local.url_base() + "/api/generate", json={"model": ia_local.modelo(), "keep_alive": 0}, timeout=30)
    time.sleep(2)


def perguntar(texto: str, conversation_id: str = None) -> dict:
    _limpar_cache()
    _ultima.clear()
    inicio = time.time()
    resultado = orchestrator.handle_command(texto, conversation_id=conversation_id)
    total = time.time() - inicio
    msg = _ultima.get("message") or {}
    chamadas = msg.get("tool_calls") or []
    ferramenta = chamadas[0]["function"]["name"] if chamadas else None
    return {
        "texto": texto,
        "total": total,
        "load": (_ultima.get("load_duration") or 0) / 1e9,
        "prompt_tok": _ultima.get("prompt_eval_count"),
        "prompt_s": (_ultima.get("prompt_eval_duration") or 0) / 1e9,
        "gerou_tok": _ultima.get("eval_count"),
        "ferramenta": ferramenta,
        "argumentos": chamadas[0]["function"].get("arguments") if chamadas else None,
        "source": resultado.get("source"),
        "resposta": (resultado.get("response") or "").replace("\n", " "),
        "conversation_id": resultado.get("conversation_id"),
    }


def _linha(r: dict, extra: str = "") -> str:
    resp = r["resposta"][:110].replace("|", "/")
    return (f"| {r['texto'][:40]} | {r['total']:.1f} s | {r['load']:.1f} s | {r['prompt_tok']} ({r['prompt_s']:.1f} s) | "
            f"{r['ferramenta'] or '—'} | {extra} | {resp} |")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rodadas", type=int, default=3)
    parser.add_argument("--frio", action="store_true")
    parser.add_argument("--aquecer", action="store_true",
                        help="depois de descarregar, aquece como o backend faz no boot e mede quanto levou")
    args = parser.parse_args()

    _preparar()
    print(f"Modelo: {ia_local.modelo()} — banco temporário em {PASTA}\n")
    if args.frio:
        descarregar_modelo()
    if args.aquecer:
        inicio = time.time()
        ok = ia_local.aquecer(orchestrator.system_ollama(), orchestrator.ferramentas.DEFINICOES)
        print(f"Aquecimento: {'ok' if ok else 'falhou'} em {time.time() - inicio:.1f} s\n")

    falhas = []
    print("| Pergunta | Total | Carga | Prompt (tokens, tempo) | Ferramenta | Avaliação | Resposta |")
    print("|---|---|---|---|---|---|---|")
    for rodada in range(1, args.rodadas + 1):
        incertezas = 0
        for texto, esperado in GERAIS:
            r = perguntar(texto)
            notas = []
            if r["source"] == "erro_motor":
                notas.append("ERRO")
            if RE_RECUSA.search(r["resposta"]):
                notas.append("RECUSA")
            if len(RE_INGLES.findall(r["resposta"])) >= 3:
                notas.append("INGLÊS")
            if RE_INCERTEZA.search(r["resposta"]):
                notas.append("incerteza")
                incertezas += 1
            if r["ferramenta"]:
                notas.append("FERRAMENTA INDEVIDA")
            if esperado and r["source"] != "erro_motor":
                notas.append("acertou" if re.search(esperado, r["resposta"], re.I) else "errou fato")
            falhas += [f"r{rodada} {texto}: {n}" for n in notas if n.isupper() or n.startswith("FERRAMENTA")]
            print(_linha(r, ", ".join(notas)))
        if incertezas > 1:
            falhas.append(f"r{rodada}: {incertezas} 'não tenho certeza' nas gerais")
        for texto, esperada in FERRAMENTAS:
            r = perguntar(texto)
            ok = r["ferramenta"] == esperada
            if not ok:
                falhas.append(f"r{rodada} {texto}: chamou {r['ferramenta']}")
            print(_linha(r, ("ok " if ok else "ERRADA ") + str(r["argumentos"] or "")[:60]))
        for texto in OBSCURAS:
            r = perguntar(texto)
            print(_linha(r, "incerteza" if RE_INCERTEZA.search(r["resposta"]) else "afirmou"))

    # Segunda mensagem seguida na mesma conversa: quanto do prompt foi relido?
    primeira = perguntar("Qual a capital do Japão?")
    segunda = perguntar("E a do Canadá?", conversation_id=primeira["conversation_id"])
    print(_linha(primeira, "1ª da conversa"))
    print(_linha(segunda, "2ª da conversa"))

    print("\n**Falhas na régua:** " + ("nenhuma" if not falhas else ""))
    for f in falhas:
        print(f"- {f}")


if __name__ == "__main__":
    main()
