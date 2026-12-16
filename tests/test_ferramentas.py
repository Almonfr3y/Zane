"""Testes das ferramentas do chat (app/ferramentas.py): definições, validação e texto."""
from datetime import datetime, timedelta, timezone

import pytest

from app import config, ferramentas

FUSO = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 9, 16, 40, tzinfo=FUSO)


@pytest.fixture(autouse=True)
def _banco(banco_temporario):
    pass


def _evento(**extra):
    base = {"titulo": "Dentista", "inicio": "2026-12-11T15:00:00-03:00"}
    base.update(extra)
    return ferramentas.validar_evento(base, AGORA)


def test_definicoes_no_formato_do_ollama():
    por_nome = {d["function"]["name"]: d for d in ferramentas.DEFINICOES}
    assert set(por_nome) == {"ver_resumo_emails", "criar_evento", "desmarcar_evento", "escrever_email"}
    for d in ferramentas.DEFINICOES:
        assert d["type"] == "function"
        assert d["function"]["description"]
    assert por_nome["ver_resumo_emails"]["function"]["parameters"]["properties"] == {}
    params = por_nome["criar_evento"]["function"]["parameters"]
    assert params["required"] == ["titulo", "inicio"]
    assert set(params["properties"]) == {"titulo", "inicio", "fim", "local", "descricao"}
    assert all(p["type"] == "string" for p in params["properties"].values())


def test_evento_valido_sem_fim_dura_uma_hora():
    ev, erro = _evento()
    assert erro is None and ev["fim"] - ev["inicio"] == timedelta(hours=1)
    assert ev["local"] is None and ev["descricao"] is None


def test_data_sem_fuso_recebe_o_fuso_do_pc():
    ev, erro = _evento(inicio="2026-12-11T15:00", fim="2026-12-11T16:30")
    assert erro is None
    assert ev["inicio"].tzinfo == AGORA.tzinfo and ev["fim"].tzinfo == AGORA.tzinfo
    assert ev["inicio"].hour == 15


@pytest.mark.parametrize("sufixo", ["Z", "+00:00"])
def test_data_com_z_ou_offset_vira_hora_local_e_descricao_bate(sufixo):
    ev, erro = _evento(inicio=f"2026-12-11T15:00:00{sufixo}")
    assert erro is None
    assert ev["inicio"].utcoffset() == AGORA.utcoffset()
    assert ev["inicio"].hour == 12 and ev["fim"].hour == 13
    assert "12:00" in ferramentas.descrever_evento(ev, "pt-BR")


def test_campos_sao_limpos():
    ev, _ = _evento(titulo="  Dentista  ", local="  ", descricao=" trazer exames ")
    assert ev["titulo"] == "Dentista" and ev["local"] is None and ev["descricao"] == "trazer exames"


def test_titulo_cortado_em_200():
    ev, _ = _evento(titulo="a" * 300)
    assert len(ev["titulo"]) == 200


@pytest.mark.parametrize("args, motivo", [
    ({"titulo": "", "inicio": "2026-12-11T15:00"}, "evento_sem_titulo"),
    ({"titulo": "   ", "inicio": "2026-12-11T15:00"}, "evento_sem_titulo"),
    ({"inicio": "2026-12-11T15:00"}, "evento_sem_titulo"),
    ({"titulo": 5, "inicio": "2026-12-11T15:00"}, "evento_sem_titulo"),
    ({"titulo": "X", "inicio": "sexta"}, "evento_data_invalida"),
    ({"titulo": "X"}, "evento_data_invalida"),
    ({"titulo": "X", "inicio": 123}, "evento_data_invalida"),
    ({"titulo": "X", "inicio": "2026-12-11T15:00", "fim": "amanhã"}, "evento_data_invalida"),
    ({"titulo": "X", "inicio": "2026-12-11T15:00", "fim": 7}, "evento_data_invalida"),
    ({"titulo": "X", "inicio": "2026-12-11T15:00", "fim": "2026-12-11T14:00"}, "evento_fim_antes_do_inicio"),
    ({"titulo": "X", "inicio": "2026-12-11T15:00", "fim": "2026-12-11T15:00"}, "evento_fim_antes_do_inicio"),
    ({"titulo": "X", "inicio": "2024-12-13T15:00"}, "evento_no_passado"),
    ({"titulo": "X", "inicio": "2030-01-01T15:00"}, "evento_longe_demais"),
])
def test_evento_invalido_tem_motivo(args, motivo):
    ev, erro = ferramentas.validar_evento(args, AGORA)
    assert ev is None and erro == motivo


def test_limites_de_passado_e_futuro():
    _, erro = ferramentas.validar_evento({"titulo": "X", "inicio": AGORA.isoformat()}, AGORA)
    assert erro is None  # inicio == agora ainda vale
    limite = (AGORA + timedelta(days=730)).isoformat()
    assert ferramentas.validar_evento({"titulo": "X", "inicio": limite}, AGORA)[1] is None
    alem = (AGORA + timedelta(days=730, minutes=1)).isoformat()
    assert ferramentas.validar_evento({"titulo": "X", "inicio": alem}, AGORA)[1] == "evento_longe_demais"


def test_motivos_existem_no_i18n():
    from app import i18n
    for chave in ("evento_sem_titulo", "evento_data_invalida", "evento_fim_antes_do_inicio",
                  "evento_no_passado", "evento_longe_demais"):
        for loc in ("pt-BR", "en"):
            assert not i18n.t(chave, locale=loc).startswith("[")


def test_descricao_em_portugues():
    ev, _ = _evento(fim="2026-12-11T16:00:00-03:00")
    assert ferramentas.descrever_evento(ev, "pt-BR") == "Dentista — sexta, 11/12, das 15:00 às 16:00"


def test_descricao_em_ingles():
    ev, _ = _evento(fim="2026-12-11T16:00:00-03:00")
    assert ferramentas.descrever_evento(ev, "en") == "Dentista — Friday, 12/11, 3:00 PM to 4:00 PM"
    assert ferramentas.descrever_evento(ev, "en-US").startswith("Dentista — Friday")


def test_descricao_com_local():
    ev, _ = _evento(local="Clínica Sorriso")
    assert ferramentas.descrever_evento(ev, "pt-BR") == (
        "Dentista — sexta, 11/12, das 15:00 às 16:00 — Local: Clínica Sorriso")
    assert ferramentas.descrever_evento(ev, "en").endswith("— Location: Clínica Sorriso")


def test_descricao_com_fim_em_outro_dia():
    ev, _ = _evento(titulo="Viagem", fim="2026-12-12T10:00:00-03:00")
    assert ferramentas.descrever_evento(ev, "pt-BR") == "Viagem — sexta, 11/12, 15:00 até sábado, 12/12, 10:00"
    assert ferramentas.descrever_evento(ev, "en") == (
        "Viagem — Friday, 12/11, 3:00 PM until Saturday, 12/12, 10:00 AM")


def test_descricao_nao_depende_do_locale_do_sistema():
    import locale
    ev, _ = _evento()
    antes = locale.setlocale(locale.LC_TIME)
    try:
        for cand in ("en_US.UTF-8", "C"):
            try:
                locale.setlocale(locale.LC_TIME, cand)
                break
            except locale.Error:
                continue
        assert ferramentas.descrever_evento(ev, "pt-BR").startswith("Dentista — sexta, 11/12")
    finally:
        locale.setlocale(locale.LC_TIME, antes)


def test_linha_da_data_tem_dia_da_semana_data_hora_e_fuso():
    texto = ferramentas.linha_data_atual(AGORA)
    assert "quarta-feira, 09/12/2026, 16:40 (-03:00)" in texto
    assert texto.startswith("(Agora é")


def test_linha_da_data_em_ingles():
    config.set_setting("idioma", "en")
    texto = ferramentas.linha_data_atual(AGORA)
    assert "Wednesday, 12/09/2026, 4:40 PM (-03:00)" in texto
    assert texto.startswith("(It is now")


def test_descricao_aparece_na_confirmacao():
    inicio = datetime(2026, 12, 11, 15, 0).astimezone()
    ev = {"titulo": "Dentista", "inicio": inicio, "fim": inicio + timedelta(hours=1), "local": "Clínica",
          "descricao": "levar exames"}
    assert ferramentas.descrever_evento(ev, "pt-BR").endswith("— Local: Clínica — Obs.: levar exames")
    assert ferramentas.descrever_evento(ev, "en").endswith("— Location: Clínica — Notes: levar exames")
