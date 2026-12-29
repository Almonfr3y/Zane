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
    "capital": ("Qual é a capital {d}?", "A capital {d} é {y}."),
    "compositor": ('Quem compôs "{x}"?', '"{x}" foi composta por {y}.'),
    "altitude": ("Qual é a altitude {d}?", "A altitude {d} é {y}."),
    "populacao": ("Qual é a população {d}?", "A população {d} é {y}."),
}
# O artigo precisa ser disso: "autor" também aparece em pintura, e "direção" em novela.
_PRECISA = {"autor": r"\b(livro|romance|poema|conto|novela|peca|obra literaria)\b", "autor(es)": r"\b(livro|romance|poema|conto|novela|peca)\b",
            "direcao": r"\bfilme\b"}
# "a população do Condado de X", e não "de Condado de X".
_ARTIGOS = [(r"(condado|distrito|estado|municipio|reino|imperio|principado|cantao|vale|monte|pico|parque|arquipelago|territorio) ", "do"),
            (r"(republica|ilha|regiao|provincia|serra|comunidade|cidade|prefeitura|peninsula|comuna|freguesia) ", "da"),
            (r"(ilhas) ", "das")]
# Não são lugares com população, capital ou altitude próprias.
_NAO_E_LUGAR = re.compile(r"(arquidiocese|diocese|eparquia|prelazia|vicariato|lista|historia|demografia|geografia|economia|linha|aeroporto|estacao|campeonato) ")
_MAIOR_POPULACAO = 1_500_000_000
_MARCAS = [m.encode() for m in ("Autor", "Direção", "Capital", "Compositor", "Altitude", "População")]
PARTE_SEM_RELACAO = 0.1
MAX_SORTEIOS = 60  # por exemplo pedido


def _da_prova(titulo: str, prova: set[str]) -> bool:
    nome = normalizar(titulo)
    return any(f" {nome} " in f" {p} " for p in prova)


def _de(titulo: str) -> str:
    nome = normalizar(titulo)
    return f"{next((a for padrao, a in _ARTIGOS if re.match(padrao, nome)), 'de')} {titulo}"


def _valor_limpo(rotulo: str, valor: str) -> str | None:
    """O valor da ficha como se escreve numa frase, ou None se ela veio quebrada."""
    valor = re.sub(r"\s*\[[^\]]*\]", "", valor).strip(" .,;")
    valor = re.sub(r"\b(m|km|hab\.?|habitantes)(?: \1)+(?=\W|$)", r"\1", valor)
    if re.search(r"\(\s|\s\)|\(\W*\)", valor):  # sobra de campo vazio: "2 hab. ( hab./km²)"
        return None
    if rotulo not in ("populacao", "altitude"):
        return valor
    numero = re.match(r"\D{0,8}(\d[\d .,\u00a0]*)", valor)
    if not numero:
        return None
    # Dois números colados ("5 211 530 170 000") viram um impossível.
    if int(re.sub(r"\D", "", numero[1])) > (_MAIOR_POPULACAO if rotulo == "populacao" else 900_000):
        return None
    if rotulo == "altitude" and not re.search(r"\d\s*m\b", valor):
        return None
    return re.sub(r"(?<=\()(\d) (\d{3})(?=\))", r"\1\2", valor)  # "(2 024)" é um ano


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
            limpo = _valor_limpo(normalizar_rotulo(nome), valor)
            if not limpo or ("{d}" in molde[0] and _NAO_E_LUGAR.match(normalizar(titulo) + " ")):
                break
            pergunta = molde[0].format(x=titulo, d=_de(titulo))
            contexto = fonte_consulta.bloco_contexto([trecho], pergunta)
            if valor[:15] not in contexto:
                break
            resposta = molde[1].format(x=titulo, d=_de(titulo), y=limpo)
            if anterior and r.random() < PARTE_SEM_RELACAO:
                contexto, resposta = anterior, r.choice(L.NAO_SEI)
            else:
                anterior = contexto
            saida.append({"pergunta": pergunta, "contexto": contexto, "resposta": resposta})
            break
    return saida


def normalizar_rotulo(nome: str) -> str:
    return fonte_filtro._normalizar(nome).strip(" :")
