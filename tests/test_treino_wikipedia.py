"""Os exemplos de treino não podem ensinar número quebrado nem português errado."""
import pytest

from treino import wikipedia as w


@pytest.mark.parametrize("rotulo,valor,limpo", [
    ("populacao", "5 211 530 170 000 católicos (2 024)", None),
    ("populacao", "2 487 (2 024)", "2 487 (2024)"),
    ("populacao", "25 326 (2000)", "25 326 (2000)"),
    ("populacao", "3694 hab.", "3694 hab"),
    ("populacao", "desconhecida", None),
    ("populacao", "2 hab. ( hab./km²)", None),
    ("altitude", "170 m m", "170 m"),
    ("altitude", "840 m", "840 m"),
    ("altitude", "12", None),
    ("capital", "Varsóvia[1]", "Varsóvia"),
])
def test_valor_da_ficha(rotulo, valor, limpo):
    assert w._valor_limpo(rotulo, valor) == limpo


@pytest.mark.parametrize("titulo,certo", [
    ("Condado de Lincoln", "do Condado de Lincoln"), ("Ilhas Bangai", "das Ilhas Bangai"),
    ("República Popular da Polónia", "da República Popular da Polónia"), ("Crato", "de Crato"),
])
def test_artigo_do_lugar(titulo, certo):
    assert w._de(titulo) == certo


def test_diocese_nao_e_lugar():
    assert w._NAO_E_LUGAR.match("arquidiocese de conacri ") and not w._NAO_E_LUGAR.match("crato ")
