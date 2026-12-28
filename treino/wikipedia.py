"""
Perguntas para responder com um trecho da Wikipédia, feitas da ficha técnica de
artigos sorteados do arquivo offline: ensina o modelo a usar o que recebeu, e a
dizer "não sei" quando o trecho não tem a ver.
"""
import random
import re

from app import fonte_consulta, fonte_filtro, fonte_zim
from treino import listas as L
from treino.gerar import normalizar, textos_da_prova

# rótulo da ficha (sem acento) -> (pergunta, resposta)
_MOLDES = {
    "autor": ('Quem escreveu "{x}"?', '"{x}" foi escrito por {y}.'),
    "autor(es)": ('Quem escreveu "{x}"?', '"{x}" foi escrito por {y}.'),
    "direcao": ('Quem dirigiu o filme "{x}"?', 'O filme "{x}" foi dirigido por {y}.'),
    "capital": ("Qual é a capital de {x}?", "A capital de {x} é {y}."),
    "compositor": ('Quem compôs "{x}"?', '"{x}" foi composta por {y}.'),
    "altitude": ("Qual é a altitude de {x}?", "A altitude de {x} é {y}."),
    "populacao": ("Qual é a população de {x}?", "A população de {x} é {y}."),
}
# O artigo precisa ser disso: "autor" também aparece em pintura, e "direção" em novela.
_PRECISA = {"autor": r"\b(livro|romance|poema|conto|novela|peca|obra literaria)\b", "autor(es)": r"\b(livro|romance|poema|conto|novela|peca)\b",
            "direcao": r"\bfilme\b"}
_MARCAS = [m.encode() for m in ("Autor", "Direção", "Capital", "Compositor", "Altitude", "População")]
PARTE_SEM_RELACAO = 0.1
MAX_SORTEIOS = 60  # por exemplo pedido


def _da_prova(titulo: str, prova: set[str]) -> bool:
    nome = normalizar(titulo)
    return any(f" {nome} " in f" {p} " for p in prova)


def perguntas(arquivo: str, quantas: int, semente: int = 7) -> list[dict]:
    """[{pergunta, contexto, resposta}]. Nenhum assunto citado na prova entra."""
    archive = fonte_zim._abrir(arquivo)
    if archive is None:
        raise ValueError(f"Não abriu como Wikipédia: {arquivo}")
    r, prova, saida, vistos = random.Random(semente), textos_da_prova(), [], set()
    anterior = None
    for _ in range(quantas * MAX_SORTEIOS):
        if len(saida) >= quantas:
            break
        entrada = archive.get_entry_by_id(r.randrange(archive.all_entry_count))
        if entrada.is_redirect or entrada.path in vistos:
            continue
        item = entrada.get_item()
        if item.mimetype != "text/html":
            continue
        conteudo = bytes(item.content)
        if b"infobox" not in conteudo or not any(m in conteudo for m in _MARCAS):
            continue
        vistos.add(entrada.path)
        titulo = re.sub(r"\s*\([^)]*\)$", "", entrada.title)
        if _da_prova(titulo, prova):
            continue
        trecho = {"titulo": entrada.title, "texto": fonte_zim._introducao(conteudo), "ficha": fonte_zim._ficha(conteudo),
                  "do_assunto": True}
        for nome, valor in trecho["ficha"]:
            molde = _MOLDES.get(normalizar_rotulo(nome))
            if not molde or len(valor) > 80 or not re.search(r"\w", valor):
                continue
            if not re.search(_PRECISA.get(normalizar_rotulo(nome), ""), normalizar(trecho["texto"][:300])):
                break
            pergunta = molde[0].format(x=titulo)
            contexto = fonte_consulta.bloco_contexto([trecho], pergunta)
            if valor[:15] not in contexto:
                break
            resposta = molde[1].format(x=titulo, y=re.sub(r"\s*\[[^\]]*\]", "", valor).strip(" .,;"))
            if anterior and r.random() < PARTE_SEM_RELACAO:
                contexto, resposta = anterior, r.choice(L.NAO_SEI)
            else:
                anterior = contexto
            saida.append({"pergunta": pergunta, "contexto": contexto, "resposta": resposta})
            break
    return saida


def normalizar_rotulo(nome: str) -> str:
    return fonte_filtro._normalizar(nome).strip(" :")
