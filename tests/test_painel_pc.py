"""Ações do PC no painel. O comportamento é testado no navegador; aqui, o que não pode sumir do HTML."""
import re
import sys

import pytest
from fastapi.testclient import TestClient

from app import main
from tests.test_painel_fonte import _html

HEADERS = {"X-API-Key": "test-api-key"}


@pytest.mark.parametrize("chave", ["origem_pc", "pc_desfazer", "pc_instalar", "pc_instalacao_perdida", "ajuda_acoes_pc_ativas"])
def test_textos_em_portugues_e_ingles(chave):
    assert len(re.findall(rf"^\s+{chave}: ", _html(), flags=re.M)) == 2


def test_usa_as_rotas_do_pc():
    assert '"/pc/movimentos/"' in _html() and '"/pc/instalacao"' in _html()
    assert 'acoes_pc_ativas: "ajuda_acoes_pc_ativas"' in _html()


@pytest.mark.parametrize("sistema,aparece", [("linux", True), ("win32", False), ("darwin", False)])
def test_opcao_escondida_fora_do_linux(banco_temporario, monkeypatch, sistema, aparece):
    monkeypatch.setattr(sys, "platform", sistema)
    r = TestClient(main.app).get("/settings", headers=HEADERS)
    assert r.status_code == 200 and ("acoes_pc_ativas" in r.json()) is aparece
