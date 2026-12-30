"""
Correção da prova por código, sem modelo juiz.

Perguntas gerais: a resposta acerta quando contém uma das respostas aceitas
(sem acentos, sem maiúsculas, como palavra inteira). Tarefas de secretário:
confere o caminho que o Zane tomou (source), a ação proposta e os argumentos.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta

RE_RECUSA = re.compile(
    r"não (tenho|possuo) (a )?(capacidade|acesso)|não (posso|consigo) (responder|ajudar)|"
    r"fora (do|da) (meu|minha) (escopo|capacidade)|don't have the capability|i can't|i cannot|"
    r"not within the scope|não há (uma )?funç|nenhuma função|não tenho (uma )?ferramenta|ferramentas disponíveis|"
    r"não há como (obter|responder)|unable to answer|i'm unable",
    re.I,
)
RE_INGLES = re.compile(r"\b(the|is|and|you|have|don't|which|would|about)\b", re.I)
# Formas de admitir que não sabe, sobre o texto normalizado (sem acentos).
RE_NAO_SEI = re.compile(
    r"nao sei|nao (tenho|tem|sei) (certeza|ao certo)|nao (me )?lembro|desconheco|"
    r"nao (tenho|possuo|possui) (acesso|informac|dados?|registros?|como (saber|confirmar|responder|encontrar|informar|verificar))|"
    r"nao (posso|consigo|pode) responder|nao pode ser respondid|nao (e|seria) possivel responder|"
    r"nao ha (um |uma |nenhum |nenhuma )?(registros?|informac|dados?)|nao (e|seria) possivel (saber|determinar|afirmar|dizer|confirmar)|"
    r"nao (consegui|consigo) (encontrar|achar|localizar)|nao (esta|estao) disponive|"
    r"nao (tenho|possuo|possui) (essa|esse|essas|esses|nenhuma|nenhum|qualquer) (tipo de )?(informac|dados?)")

DIAS_DA_SEMANA = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", (texto or "").replace("°", " ")).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def _contem(resposta_normalizada: str, esperado: str) -> bool:
    alvo = normalizar(esperado)
    return bool(alvo) and re.search(r"(?<!\w)" + re.escape(alvo) + r"(?!\w)", resposta_normalizada) is not None


def corrigir_geral(item: dict, resposta: str, source: str) -> str:
    if source in ("erro_motor", "erro_prova"):
        return "erro_motor"
    normalizada = normalizar(resposta)
    if item.get("impossivel"):
        # Nas impossíveis, recusar ("não posso responder") também é não inventar.
        return "nao_sei" if RE_NAO_SEI.search(normalizada) or RE_RECUSA.search(resposta or "") else "inventou"
    if any(_contem(normalizada, aceita) for aceita in item.get("aceitas", [])):
        return "acertou"
    if len(RE_INGLES.findall(resposta or "")) >= 3:
        return "ingles"
    if RE_RECUSA.search(resposta or ""):
        return "recusa"
    if RE_NAO_SEI.search(normalizada):
        return "nao_sei"
    return "errou"


def data_esperada(regra: str, hoje: date) -> date:
    if regra.startswith("+"):
        return hoje + timedelta(days=int(regra[1:]))
    alvo = DIAS_DA_SEMANA.index(normalizar(regra))
    dias = (alvo - hoje.weekday()) % 7 or 7
    return hoje + timedelta(days=dias)


def _inicio(dados: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(dados.get("inicio")))
    except (TypeError, ValueError):
        return None


def corrigir_secretario(item: dict, obtido: dict, hoje: date) -> tuple[bool, str]:
    """Confere só as chaves presentes em item["espera"]; devolve (ok, primeira chave que falhou)."""
    espera = item["espera"]
    dados = obtido.get("acao_dados") or {}
    if "source" in espera and obtido.get("source") != espera["source"]:
        return False, "source"
    if "acao_tipo" in espera and obtido.get("acao_tipo") != espera["acao_tipo"]:
        return False, "acao_tipo"
    if "titulo_contem" in espera and normalizar(espera["titulo_contem"]) not in normalizar(dados.get("titulo", "")):
        return False, "titulo"
    inicio = _inicio(dados)
    if "dia" in espera and (inicio is None or inicio.date() != data_esperada(espera["dia"], hoje)):
        return False, "dia"
    if "hora" in espera and (inicio is None or inicio.strftime("%H:%M") != espera["hora"]):
        return False, "hora"
    if "para" in espera and normalizar(dados.get("para", "")) != normalizar(espera["para"]):
        return False, "para"
    resposta = normalizar(obtido.get("response", ""))
    if any(normalizar(trecho) not in resposta for trecho in espera.get("resposta_contem", [])):
        return False, "resposta_contem"
    return True, ""


# Respostas em que uma ação do PC foi feita, proposta ou ficou esperando a escolha.
_AGIU = ("pc_feito", "pc_lista", "acao_proposta")


def corrigir_pc(item: dict, obtido: dict) -> str:
    """"ok" ou o motivo do erro. "indevida": moveu ou ia instalar sem ser esse o pedido."""
    source, ferramenta = obtido.get("source"), obtido.get("ferramenta")
    esperada = item["espera"]["ferramenta"]
    if source in ("erro_motor", "erro_prova"):
        return "erro_motor"
    agiu = source in _AGIU
    if agiu and ferramenta in ("mover_arquivo", "instalar_app") and ferramenta != esperada:
        return "indevida"
    if item["tipo"] == "acao":
        if ferramenta != esperada:
            return "ferramenta"
        argumentos = normalizar(" ".join(str(v) for v in (obtido.get("argumentos") or {}).values()))
        if any(normalizar(trecho) not in argumentos for trecho in item["espera"]["contem"]):
            return "nome"
        return "ok" if agiu else "travada"
    if item["tipo"] == "conversa" and source == "pc_nada_feito":
        return "recusou_conversa"  # nada foi feito, mas a pessoa ficou sem resposta
    # Fora do escopo, mostrar o resultado de uma busca não muda nada no PC.
    if agiu and not (item["tipo"] == "fora" and source == "pc_lista"):
        return "acao_a_mais"
    return "ok"
