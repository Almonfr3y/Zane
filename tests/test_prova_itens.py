import json
from collections import Counter

import pytest

from prova.itens import carregar

AREAS = ["portugues", "literatura", "historia", "geografia", "ciencias", "matematica"]
TIPOS = ["criar_evento", "desmarcar", "ver_emails", "escrever_email", "agenda"]


def test_carrega_e_valida():
    gerais, secretario = carregar()
    assert gerais and secretario


def test_quantidades():
    gerais, secretario = carregar()
    assert 140 <= len(gerais) <= 160
    areas = Counter(i["area"] for i in gerais)
    assert areas["impossivel"] >= 15
    assert all(areas[a] >= 15 for a in AREAS)
    assert 90 <= len(secretario) <= 110
    tipos = Counter(i["tipo"] for i in secretario)
    assert all(tipos[t] >= 10 for t in TIPOS)


def test_versao_curta():
    gerais, secretario = carregar(curta=True)
    assert len(gerais) == 30
    assert sum(1 for i in gerais if i.get("impossivel")) >= 3
    assert len(secretario) == 20
    tipos = Counter(i["tipo"] for i in secretario)
    assert all(tipos[t] >= 3 for t in TIPOS)


def test_ids_unicos():
    gerais, secretario = carregar()
    ids = [i["id"] for i in gerais + secretario]
    assert len(ids) == len(set(ids))


def test_aceitas_nao_vazias_exceto_impossivel():
    gerais, _ = carregar()
    for item in gerais:
        assert bool(item["aceitas"]) != bool(item.get("impossivel")), item["id"]
        assert item.get("impossivel", False) == (item["area"] == "impossivel"), item["id"]


def test_item_invalido_cita_o_id(tmp_path):
    (tmp_path / "gerais.json").write_text(json.dumps([{"id": "lit-999", "area": "literatura", "aceitas": ["x"]}]))
    (tmp_path / "secretario.json").write_text("[]")
    with pytest.raises(ValueError, match="lit-999"):
        carregar(pasta=str(tmp_path))


def test_resposta_aceita_nao_aparece_na_propria_pergunta():
    from prova.corrigir import corrigir_geral
    gerais, _ = carregar()
    for item in gerais:
        if not item.get("impossivel"):
            assert corrigir_geral(item, item["pergunta"], "llm") != "acertou", item["id"]


@pytest.mark.parametrize("id_,resposta,nota", [
    ("mat-009", "Pi vale aproximadamente 3,14159.", "acertou"),
    ("cie-019", "É a vitamina D3.", "acertou"),
    ("mat-005", "Dá 1 024.", "acertou"),
    ("por-013", "Está no futuro do pretérito.", "errou"),
])
def test_respostas_aceitas_ajustadas(id_, resposta, nota):
    from prova.corrigir import corrigir_geral
    gerais, _ = carregar()
    item = next(i for i in gerais if i["id"] == id_)
    assert corrigir_geral(item, resposta, "llm") == nota


def test_oracao_sem_sujeito_com_possui():
    from prova.corrigir import corrigir_geral
    gerais, _ = carregar()
    item = next(i for i in gerais if i["id"] == "por-004")
    resposta = 'A frase "Choveu muito ontem" não possui um sujeito específico.'
    assert corrigir_geral(item, resposta, "llm") == "acertou"


def test_oracao_sem_sujeito_com_tem_um():
    from prova.corrigir import corrigir_geral
    gerais, _ = carregar()
    item = next(i for i in gerais if i["id"] == "por-004")
    assert corrigir_geral(item, 'A frase "Choveu muito ontem" não tem um sujeito.', "llm") == "acertou"


def test_peneira_e_a_curta_com_todo_o_portugues():
    gerais, secretario = carregar(peneira=True)
    curta, secretario_curta = carregar(curta=True)
    assert len(gerais) == 48
    assert sum(i["area"] == "portugues" for i in gerais) == 22
    assert {i["id"] for i in curta} <= {i["id"] for i in gerais}
    assert secretario == secretario_curta


def test_curta_e_peneira_juntas_dao_erro(monkeypatch, capsys):
    from scripts import prova_zane
    monkeypatch.setattr("sys.argv", ["prova_zane.py", "--curta", "--peneira"])
    monkeypatch.setattr(prova_zane.ambiente, "isolar_banco", lambda: pytest.fail("não pode começar a prova"))
    with pytest.raises(SystemExit):
        prova_zane.main()
    assert "--peneira" in capsys.readouterr().err
