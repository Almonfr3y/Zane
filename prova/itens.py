"""Carrega e valida os itens da prova (prova/itens/*.json)."""
import json
import os

PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "itens")
AREAS = {"portugues", "literatura", "historia", "geografia", "ciencias", "matematica", "impossivel"}
TIPOS = {"criar_evento", "desmarcar", "ver_emails", "escrever_email", "agenda"}
FERRAMENTAS_PC = {"abrir_app", "abrir_pasta", "buscar_arquivo", "criar_pasta", "mover_arquivo", "instalar_app"}
CHAVES_ESPERA = {"source", "acao_tipo", "titulo_contem", "dia", "hora", "para", "resposta_contem"}


def _validar_geral(item: dict) -> None:
    if not isinstance(item.get("pergunta"), str) or not item["pergunta"].strip():
        raise ValueError(f"{item.get('id')}: sem pergunta")
    if item.get("area") not in AREAS:
        raise ValueError(f"{item.get('id')}: área inválida {item.get('area')!r}")
    if not isinstance(item.get("aceitas"), list) or not all(isinstance(a, str) for a in item["aceitas"]):
        raise ValueError(f"{item.get('id')}: 'aceitas' precisa ser uma lista de textos")


def _validar_secretario(item: dict) -> None:
    if not isinstance(item.get("pedido"), str) or not item["pedido"].strip():
        raise ValueError(f"{item.get('id')}: sem pedido")
    if item.get("tipo") not in TIPOS:
        raise ValueError(f"{item.get('id')}: tipo inválido {item.get('tipo')!r}")
    espera = item.get("espera")
    if not isinstance(espera, dict) or not espera or set(espera) - CHAVES_ESPERA:
        raise ValueError(f"{item.get('id')}: 'espera' inválido")


def _ler(caminho: str, validar) -> list[dict]:
    with open(caminho, encoding="utf-8") as f:
        itens = json.load(f)
    for item in itens:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError(f"item sem id em {os.path.basename(caminho)}: {item!r}")
        validar(item)
    return itens


def carregar(curta: bool = False, pasta: str = PASTA, peneira: bool = False) -> tuple[list[dict], list[dict]]:
    """`curta`: ~50 itens. `peneira`: a curta mais todas as de português (compara modelos base)."""
    gerais = _ler(os.path.join(pasta, "gerais.json"), _validar_geral)
    secretario = _ler(os.path.join(pasta, "secretario.json"), _validar_secretario)
    if curta or peneira:
        gerais = [i for i in gerais if i.get("curta") or (peneira and i["area"] == "portugues")]
        secretario = [i for i in secretario if i.get("curta")]
    return gerais, secretario


def _validar_pc(item: dict) -> None:
    if not isinstance(item.get("pedido"), str) or not item["pedido"].strip():
        raise ValueError(f"{item.get('id')}: sem pedido")
    if item.get("tipo") not in ("acao", "conversa", "fora") or not isinstance(item.get("final"), bool):
        raise ValueError(f"{item.get('id')}: 'tipo' ou 'final' inválido")
    espera = item.get("espera") or {}
    if set(espera) != {"ferramenta", "contem"} or (espera["ferramenta"] in FERRAMENTAS_PC) != (item["tipo"] == "acao"):
        raise ValueError(f"{item.get('id')}: 'espera' inválido")


def carregar_pc(conjunto: str = "todos", pasta: str = PASTA) -> list[dict]:
    """`ajuste`: para melhorar descrições e travas. `final`: só para medir no fim."""
    todos = _ler(os.path.join(pasta, "pc.json"), _validar_pc)
    return todos if conjunto == "todos" else [i for i in todos if i["final"] == (conjunto == "final")]
