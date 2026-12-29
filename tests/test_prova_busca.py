"""Perguntas e script que medem a busca na Wikipédia (sem modelo)."""
import json
import os

from prova.itens import PASTA, carregar
from scripts import medir_busca


def _itens():
    with open(os.path.join(PASTA, "busca.json"), encoding="utf-8") as f:
        return json.load(f)


def test_itens_da_busca_sao_validos_e_novos():
    itens = _itens()
    assert len({i["id"] for i in itens}) == len(itens) >= 100
    assert all(i["pergunta"].strip() and i["aceitas"] for i in itens)
    assert {i["grupo"] for i in itens} == {"ajuste", "reserva"}
    da_prova = {i["pergunta"].lower() for i in carregar()[0]}
    assert not da_prova & {i["pergunta"].lower() for i in itens}


def test_medir_separa_certo_enganoso_e_sem_trecho(zim_teste):
    def item(pergunta, *aceitas):
        return {"id": "x", "pergunta": pergunta, "aceitas": list(aceitas)}
    medidos = medir_busca.medir([item("Quem escreveu Dom Casmurro?", "Machado de Assis"),
                                 item("Quem escreveu Dom Casmurro?", "Outra Pessoa"),
                                 item("O que é xyzzyquux?", "nada")], zim_teste)
    assert [r for _, r, _ in medidos] == ["certo", "enganoso", "sem trecho"]
