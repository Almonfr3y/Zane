"""Exemplos de treino: formato, respostas certas e nada da prova."""
import json
import os

import pytest

from treino import gerar, listas

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def exemplos():
    return gerar.roteador(1500)


def test_nenhum_pedido_da_prova_entra_no_treino(exemplos, banco_temporario):
    prova = gerar.textos_da_prova()
    assert not prova & {gerar.normalizar(x["pedido"]) for x in exemplos}
    assert not prova & {gerar.normalizar(p) for p, _ in gerar.portugues()}
    for x in gerar.chat(200):
        pedido = x["messages"][1]["content"].split("\n\n", 1)[1]
        assert not any(gerar.normalizar(pedido).endswith(p) and len(p) > 25 for p in prova), pedido


def test_teste_a_mao_nao_entra_no_treino(exemplos):
    a_mao = set()
    for nome in ("teste_roteador.json", "teste_cego.json"):
        with open(os.path.join(RAIZ, "treino", nome), encoding="utf-8") as f:
            a_mao |= {gerar.normalizar(x["pedido"]) for x in json.load(f)}
    assert not a_mao & {gerar.normalizar(x["pedido"]) for x in exemplos}


def test_roteador_tem_todos_os_tipos_e_e_repetivel(exemplos):
    tipos = {x["resposta"].split(":")[0] for x in exemplos}
    assert tipos == set(gerar.PESOS)
    assert gerar.roteador(50) == gerar.roteador(50)
    assert len({x["pedido"] for x in exemplos}) == len(exemplos)


def test_titulo_do_roteador_esta_no_pedido(exemplos):
    for x in exemplos:
        if ":" in x["resposta"]:
            titulo = x["resposta"].split(": ", 1)[1]
            assert gerar.normalizar(titulo) in gerar.normalizar(x["pedido"])


@pytest.mark.parametrize("evento, certo", [
    ("reunião com a Paula", "a reunião com a Paula"), ("dentista", "o dentista"), ("pagar o aluguel", "pagar o aluguel"),
    ("jantar com o Bruno", "o jantar com o Bruno"), ("aula de dança", "a aula de dança"),
])
def test_artigo(evento, certo):
    assert gerar._com_artigo(evento) == certo


def test_silabas_e_tonica():
    respostas = dict(gerar.portugues())
    assert respostas['Quantas sílabas tem a palavra "borboleta"?'].endswith("4 sílabas: bor-bo-le-ta.")
    assert "oxítona" in respostas['A palavra "café" é oxítona, paroxítona ou proparoxítona?']
    assert "proparoxítona" in respostas['A palavra "médico" é oxítona, paroxítona ou proparoxítona?']


def test_toda_palavra_tem_uma_tonica():
    assert all(p.count("*") == 1 for p in listas.SILABAS), [p for p in listas.SILABAS if p.count("*") != 1]


def test_chat_usa_o_formato_do_app(banco_temporario):
    from app import orchestrator
    eventos = 0
    for x in gerar.chat(150):
        system, usuario, resposta = x["messages"]
        assert system["content"] == orchestrator.system_chat(pc=False)  # o treino usa só DEFINICOES
        assert "mover_arquivo" not in system["content"]
        assert usuario["content"].startswith("(Agora é ")
        for chamada in resposta.get("tool_calls", []):
            if chamada["function"]["name"] == "criar_evento":
                eventos += 1
                assert set(chamada["function"]["arguments"]) >= {"titulo", "inicio"}
    assert eventos > 20
