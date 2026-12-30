"""
Exemplos de treino do Zane, feitos só por código (nada de API paga nem de dado
pessoal), em dois formatos:

- roteador: pedido -> "evento: Dentista" | "desmarcar: …" | "emails" |
  "escrever" | "agenda" | "conversa". Para um modelo bem pequeno.
- chat: a conversa completa do Zane (mesmo system, mesmas ferramentas e mesma
  linha de data que o app envia). Para o modelo principal, no Colab.

Nenhum pedido ou pergunta da prova entra aqui (`fora_da_prova`).
"""
import json
import os
import random
import re
import unicodedata
from datetime import datetime, timedelta

from app import corrige_evento, ferramentas
from treino import listas as L

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYSTEM_ROTEADOR = ("Diga o que o pedido quer. Responda só uma linha:\n"
                   "evento: título | desmarcar: título | emails | escrever | agenda | conversa")


def normalizar(texto: str) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", sem))


def textos_da_prova() -> set[str]:
    textos = set()
    for nome, campo in (("gerais", "pergunta"), ("secretario", "pedido")):
        with open(os.path.join(RAIZ, "prova", "itens", f"{nome}.json"), encoding="utf-8") as f:
            textos |= {normalizar(i[campo]) for i in json.load(f)}
    return textos


def _titulo(evento: str) -> str:
    return evento[:1].upper() + evento[1:]


def _com_artigo(evento: str) -> str:
    """"o dentista", "a reunião com a Paula" (o artigo não entra no título)."""
    primeira = evento.split()[0].lower()
    if primeira.endswith(("r", "ir")) and primeira not in ("jantar", "check-up"):
        return evento  # "pagar o aluguel"
    femininas = ("ção", "são", "nião", "a", "agem", "ade", "daily", "call", "live")
    masculinas = ("dentista", "pediatra", "ortopedista", "dermatologista", "nutricionista", "cinema")
    return ("a " if primeira.endswith(femininas) and primeira not in masculinas else "o ") + evento


def _e_acao(evento: str) -> bool:
    """"pagar o aluguel": não combina com "tenho …" nem "quando é …"."""
    return _com_artigo(evento) == evento


def _sujar(texto: str, r: random.Random) -> str:
    """O jeito que as pessoas digitam: sem acento, sem maiúscula, com por favor, com "?"."""
    if r.random() < 0.2:
        texto = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    if r.random() < 0.15:
        texto = r.choice(["por favor, ", "zane, ", "oi, ", "ei, "]) + texto
    elif r.random() < 0.1:
        texto = texto.rstrip("?") + r.choice([" por favor", " pra mim", ", valeu"])
    if r.random() < 0.3:
        texto = texto[:1].upper() + texto[1:]
    if r.random() < 0.1:
        texto = texto.lower()
    return texto


def _pedidos(r: random.Random) -> dict:
    """Um sorteio de cada tipo: tipo -> (pedido, título)."""
    e, dia, hora, s = r.choice(L.EVENTOS), r.choice(L.DIAS), r.choice(L.HORAS), r.choice(L.SEMANA)
    criar, agenda = r.choice(L.CRIAR), r.choice(L.AGENDA)
    if _e_acao(e):
        criar = r.choice([m for m in L.CRIAR if "tenho {e}" not in m and "ter {e}" not in m and "tem {e}" not in m])
        agenda = r.choice([m for m in L.AGENDA if "{e}" not in m])
    pessoa = f"{r.choice(L.PESSOAS)}{r.choice(['', '', '.silva', str(r.randint(1, 99))])}@{r.choice(L.DOMINIOS)}"
    interrogacao = r.choice(["", "?"])
    sorte = r.random()
    if sorte < 0.35:
        conversa = r.choice(L.CONVERSA)
    elif sorte < 0.5:
        conversa = r.choice(L.PERGUNTAS).format(t=r.choice(L.TEMAS))
    else:
        conversa = r.choice(L.CONHECIMENTO).format(o=r.choice(L.OBRAS), p=r.choice(L.PALAVRAS), t=r.choice(L.TEMAS),
                                                   f=r.choice(L.FERIADOS), a=r.randint(11, 900), b=r.randint(2, 30))
    de_quem, quem = r.choice(L.REMETENTES)
    emails = r.choice(L.VER_EMAILS) if r.random() < 0.5 else r.choice(L.EMAILS_DE_ALGUEM).format(q=de_quem, q2=quem)
    return {
        "evento": (criar.format(e=e, d=dia, h=hora), _titulo(e)),
        "desmarcar": (r.choice(L.DESMARCAR).format(e=_com_artigo(e), s=s), _titulo(e)),
        "emails": (emails + interrogacao, None),
        "escrever": (r.choice(L.ESCREVER).format(p=pessoa, r=r.choice(L.RECADOS)), pessoa),
        "agenda": (agenda.format(e=_com_artigo(e), s=s) + interrogacao, None),
        "conversa": (conversa + interrogacao, None),
    }


PESOS = {"evento": 20, "desmarcar": 13, "emails": 18, "escrever": 9, "agenda": 12, "conversa": 28}


def roteador(quantos: int, semente: int = 7) -> list[dict]:
    """[{pedido, resposta}] sem repetição e sem nada da prova."""
    r, vistos, saida = random.Random(semente), textos_da_prova(), []
    tentativas = 0
    while len(saida) < quantos and tentativas < quantos * 50:
        tentativas += 1
        tipo = r.choices(list(PESOS), PESOS.values())[0]
        limpo, titulo = _pedidos(r)[tipo]
        pedido = _sujar(limpo, r)
        if normalizar(pedido) in vistos or normalizar(limpo) in vistos:
            continue
        vistos.add(normalizar(pedido))
        saida.append({"pedido": pedido, "resposta": f"{tipo}: {titulo}" if tipo in ("evento", "desmarcar") else tipo})
    return saida


# ---------- português ----------

def _silabas(palavra: str) -> tuple[str, list[str], int]:
    partes = palavra.split(".")
    tonica = next(i for i, p in enumerate(partes) if p.startswith("*"))
    partes = [p.lstrip("*") for p in partes]
    return "".join(partes), partes, tonica


def portugues() -> list[tuple[str, str]]:
    """(pergunta, resposta) de gramática, com a resposta calculada das listas."""
    pares = []
    for linha in L.PLURAIS:
        um, varios = linha.split()
        pares += [(f'Qual é o plural de "{um}"?', f'O plural de "{um}" é "{varios}".'),
                  (f'Qual é o singular de "{varios}"?', f'O singular de "{varios}" é "{um}".')]
    for linha in L.FEMININOS:
        m, f = linha.split()
        pares += [(f'Qual é o feminino de "{m}"?', f'O feminino de "{m}" é "{f}".'),
                  (f'Qual é o masculino de "{f}"?', f'O masculino de "{f}" é "{m}".')]
    for linha in L.COLETIVOS:
        coisa, coletivo = linha.rsplit(" ", 1) if not linha.endswith("corpo docente") else ("professores", "corpo docente")
        pares.append((f"Qual é o coletivo de {coisa}?", f'O coletivo de {coisa} é "{coletivo}".'))
    for nome, lista in (("antônimo", L.ANTONIMOS), ("sinônimo", L.SINONIMOS)):
        for linha in lista:
            a, b = linha.split()
            pares += [(f'Qual é o {nome} de "{a}"?', f'Um {nome} de "{a}" é "{b}".'),
                      (f'Dê um {nome} de "{b}".', f'Um {nome} de "{b}" é "{a}".')]
    nomes = {1: "oxítona", 2: "paroxítona", 3: "proparoxítona"}
    lugar = {1: "última", 2: "penúltima", 3: "antepenúltima"}
    for palavra in L.SILABAS:
        inteira, partes, tonica = _silabas(palavra)
        do_fim = len(partes) - tonica
        pares += [(f'Quantas sílabas tem a palavra "{inteira}"?',
                   f'A palavra "{inteira}" tem {len(partes)} sílabas: {"-".join(partes)}.'),
                  (f'Separe as sílabas de "{inteira}".', "-".join(partes)),
                  (f'A palavra "{inteira}" é oxítona, paroxítona ou proparoxítona?',
                   f'"{inteira}" é {nomes[do_fim]}: a sílaba tônica é "{partes[tonica]}", a {lugar[do_fim]}.')]
    for linha in L.FIGURAS:
        figura, frase = linha.split(": ", 1)
        pares.append((f'Que figura de linguagem aparece em "{frase}"?', f"É {figura}."))
    for linha in L.CLASSES:
        palavra, classe = linha.split()
        pares.append((f'Qual é a classe gramatical de "{palavra}"?', f'"{palavra}" é {classe}.'))
    for frase in L.SEM_SUJEITO:
        pares.append((f'Qual é o sujeito da frase "{frase}"?', "A frase não tem sujeito: é uma oração sem sujeito."))
    for linha in L.COM_SUJEITO:
        frase, sujeito = linha.split("=")
        pares.append((f'Qual é o sujeito da frase "{frase}"?', f'O sujeito é "{sujeito}".'))
    for linha in L.TEMPOS:
        pessoa, verbo, tempo = linha.split(" ", 2)
        pares.append((f'Em que tempo verbal está "{pessoa} {verbo}"?', f'"{pessoa} {verbo}" está no {tempo}.'))
    prova = textos_da_prova()
    return [p for p in pares if normalizar(p[0]) not in prova]


# ---------- chat completo ----------

def _agora_sorteado(r: random.Random) -> datetime:
    base = datetime(2027, 1, 4, tzinfo=datetime.now().astimezone().tzinfo)
    return base + timedelta(days=r.randint(0, 360), minutes=r.randint(7 * 60, 22 * 60))


def _chamada(nome: str, argumentos: dict) -> dict:
    return {"role": "assistant", "content": "",
            "tool_calls": [{"type": "function", "function": {"name": nome, "arguments": argumentos}}]}


def _evento_iso(pedido: str, titulo: str, agora: datetime) -> dict | None:
    """Argumentos de criar_evento com a data lida pelo próprio código do app; None se ele não entender."""
    from app import convite_texto
    inicio, fim, motivo = convite_texto.quando(pedido, agora)
    if motivo or inicio <= agora:
        return None
    argumentos = {"titulo": titulo, "inicio": inicio.isoformat()}
    if fim - inicio != ferramentas.DURACAO_PADRAO:
        argumentos["fim"] = fim.isoformat()
    # O app corrige dia e hora pelo pedido: um exemplo que ele mudaria está errado.
    if corrige_evento.corrigir(dict(argumentos), pedido, agora).get("inicio") != argumentos["inicio"]:
        return None
    return argumentos


def chat(quantos_pedidos: int, trechos: list[dict] = (), semente: int = 7) -> list[dict]:
    """[{messages}] no formato que o app manda ao modelo. `trechos`: ver treino/wikipedia.py."""
    from app import i18n, orchestrator
    r, prova, saida = random.Random(semente), textos_da_prova(), []
    system = {"role": "system", "content": orchestrator.system_chat(pc=False)}

    def juntar(pedido: str, resposta: dict, agora: datetime, contexto: str = "") -> None:
        if normalizar(pedido) in prova:
            return
        linha = ferramentas.linha_data_atual(agora)
        saida.append({"messages": [system, {"role": "user", "content": f"{linha}\n\n{orchestrator.motor_ia.montar_prompt(pedido, contexto)}"},
                                   resposta]})

    feitos = tentativas = 0
    while feitos < quantos_pedidos and tentativas < quantos_pedidos * 20:
        tentativas += 1
        agora = _agora_sorteado(r)
        tipo = r.choices(["evento", "desmarcar", "emails", "escrever"], [45, 15, 20, 20])[0]
        limpo, alvo = _pedidos(r)[tipo]
        if tipo == "evento":
            argumentos = _evento_iso(limpo, alvo, agora)
            if argumentos is None:
                continue
            resposta = _chamada("criar_evento", argumentos)
        else:
            resposta = {"desmarcar": lambda: _chamada("desmarcar_evento", {"titulo": alvo}),
                        "emails": lambda: _chamada("ver_resumo_emails", {}),
                        "escrever": lambda: _chamada("escrever_email", {"para": alvo})}[tipo]()
        juntar(_sujar(limpo, r) if tipo != "escrever" else limpo, resposta, agora)
        feitos += 1
    for pergunta, texto in portugues():
        juntar(pergunta, {"role": "assistant", "content": texto}, _agora_sorteado(r))
    for pergunta in L.SEM_RESPOSTA:
        for texto in L.NAO_SEI:
            juntar(pergunta, {"role": "assistant", "content": texto}, _agora_sorteado(r))
    for t in trechos:
        juntar(t["pergunta"], {"role": "assistant", "content": t["resposta"]}, _agora_sorteado(r), t["contexto"])
    r.shuffle(saida)
    return saida
