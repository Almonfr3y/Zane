"""Caixa rápida: o mesmo painel em modo compacto (/?caixa=1). O comportamento é testado no app de verdade."""
import re

from tests.test_painel_fonte import _html


def test_modo_compacto_so_com_o_parametro():
    html = _html()
    assert html.index('classList.add("caixa")') < html.index("<body>")
    assert 'get("caixa") === "1"' in html


def test_textos_em_portugues_e_ingles():
    assert len(re.findall(r"^\s+caixa_abrir: ", _html(), flags=re.M)) == 2


def test_caixa_nao_carrega_o_painel_inteiro():
    html = _html()
    boot = html[html.index("async function boot()"):]
    assert boot.index("if (CAIXA)") < boot.index("verificarPrimeiroUso")
