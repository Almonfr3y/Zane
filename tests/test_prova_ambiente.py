from datetime import datetime, timedelta

import pytest

from app import google_agenda, ia_local, memory, motor_claude
from app.erros_motor import MotorIndisponivel
from prova import ambiente, temperatura


@pytest.fixture
def zane(banco_temporario, monkeypatch):
    """Ambiente da prova sobre o banco temporário dos testes, com o Ollama simulado."""
    ambiente.preparar(trocar=monkeypatch.setattr)
    monkeypatch.setattr(motor_claude, "perguntar", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    estado = {"resposta": {"conteudo": "ok", "chamadas": []}}

    def conversar(prompt, system, tools, historico=None):
        r = estado["resposta"]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(ia_local, "conversar", conversar)
    return estado


def test_eventos_falsos_relativos():
    sexta = datetime(2026, 12, 18, 9, 0).astimezone()
    eventos = {e["titulo"]: e for e in ambiente.eventos_falsos(sexta)}
    reuniao = eventos["Reunião com o João"]["inicio"]
    assert reuniao.date() == datetime(2026, 12, 25).date() and reuniao.hour == 10
    assert eventos["Dentista"]["inicio"].date() == (sexta + timedelta(days=1)).date()
    assert eventos["Dentista"]["inicio"].hour == 15
    assert eventos["Academia"]["inicio"].hour == 7
    assert eventos["Aniversário da Ana"]["dia_inteiro"] is True


def test_preparar_desliga_memoria_e_protege_agenda_real(zane):
    assert memory.recall("qualquer coisa") == []
    with pytest.raises(AssertionError):
        google_agenda.criar_evento({})
    with pytest.raises(AssertionError):
        google_agenda.apagar_evento("x")


def test_executar_captura_acao_de_evento(zane):
    amanha = (datetime.now().astimezone() + timedelta(days=1)).replace(hour=15, minute=0, second=0, microsecond=0)
    zane["resposta"] = {"conteudo": "", "chamadas": [
        {"nome": "criar_evento", "argumentos": {"titulo": "Dentista", "inicio": amanha.isoformat()}}]}
    obtido = ambiente.executar("marca dentista amanhã às 15h")
    assert obtido["source"] == "acao_proposta"
    assert obtido["acao_tipo"] == "criar_evento"
    assert obtido["acao_dados"]["titulo"] == "Dentista"
    assert obtido["segundos"] >= 0


def test_executar_desmarcar_usa_agenda_falsa(zane):
    obtido = ambiente.executar("desmarca o dentista")
    assert obtido["acao_tipo"] == "desmarcar_evento"
    assert "Dentista" in obtido["acao_dados"]["titulo"]


def test_executar_sem_acao(zane):
    obtido = ambiente.executar("Quem escreveu Dom Casmurro?")
    assert obtido["acao_tipo"] is None and obtido["acao_dados"] is None
    assert obtido["response"] == "ok"


def test_motor_parado_vira_erro_motor(zane):
    zane["resposta"] = MotorIndisponivel("parado")
    obtido = ambiente.executar("Quem escreveu Dom Casmurro?")
    assert obtido["source"] == "erro_motor"


def test_esperar_esfriar():
    leituras = iter([85, 85, 85, 70])
    dormidos = []
    pausa = temperatura.esperar_esfriar(ler=lambda: next(leituras), dormir=dormidos.append,
                                        limite=80.0, tolerancia_s=60, intervalo_s=30)
    assert pausa > 0
    assert temperatura.esperar_esfriar(ler=lambda: 70, dormir=dormidos.append) == 0


def test_esperar_esfriar_pico_curto_nao_pausa():
    leituras = iter([85, 70])
    assert temperatura.esperar_esfriar(ler=lambda: next(leituras), dormir=lambda s: None,
                                       tolerancia_s=60, intervalo_s=30) == 0


def test_temperatura_sem_sensor_devolve_none(tmp_path):
    assert temperatura.ler(pasta=str(tmp_path)) is None


def test_temperatura_le_zona_da_cpu(tmp_path):
    for nome, tipo, valor in [("thermal_zone0", "acpitz", "90000"), ("thermal_zone1", "x86_pkg_temp", "62000")]:
        zona = tmp_path / nome
        zona.mkdir()
        (zona / "type").write_text(tipo + "\n")
        (zona / "temp").write_text(valor + "\n")
    assert temperatura.ler(pasta=str(tmp_path)) == 62.0
