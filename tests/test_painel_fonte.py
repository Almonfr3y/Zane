"""Painel: cartão da fonte de consulta e linha "Segundo a Wikipédia" (estrutura e textos)."""
import os
import re

import pytest

PAINEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "static", "index.html")


def _html(caminho=PAINEL):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize("ident", ["card-fonte", "fonte-aviso-online", "fonte-offline", "btn-fonte-baixar",
                                   "btn-fonte-cancelar", "fonte-progresso", "fonte-caminho", "btn-fonte-usar"])
def test_cartao_tem_os_elementos(ident):
    assert f'id="{ident}"' in _html()


def test_textos_em_portugues_e_ingles():
    html = _html()
    chaves = set(re.findall(r'data-i18n="(fonte_[a-z_]+)"', html)) | {"fonte_segundo", "fonte_continuar"}
    for chave in chaves:
        assert len(re.findall(rf"^\s+{chave}: ", html, flags=re.M)) == 2, chave  # pt-BR e en


def test_linha_da_fonte_usa_texto_e_link_absoluto():
    html = _html()
    corpo = html[html.index("function linhaFonte"):]
    corpo = corpo[:corpo.index("\n  }\n")]
    assert "innerHTML" not in corpo  # título vem de fora: só textContent
    assert "location.origin" in corpo and 'target: "_blank"' in corpo


def test_tabela_esconde_as_chaves_da_fonte():
    assert '!par[0].startsWith("fonte_")' in _html()
