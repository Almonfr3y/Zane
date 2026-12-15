import threading
from datetime import datetime, timedelta, timezone

import pytest

from app import acoes, agendador, google_agenda, licensing, rate_limit, registro_treino, relogio
from app.database import get_connection

HEADERS = {"X-API-Key": "chave-local-teste"}
T0 = datetime(2026, 12, 9, 12, 0, 0)  # UTC ingênuo, como o relogio


@pytest.fixture
def relogio_falso(monkeypatch):
    estado = {"agora": T0}
    monkeypatch.setattr(relogio, "agora_utc", lambda: estado["agora"])
    return estado


@pytest.fixture
def eventos_criados(monkeypatch):
    criados = []

    def criar(evento):
        criados.append(evento)
        return {"id": "g1", "link": "https://calendar.google.com/e/g1"}

    monkeypatch.setattr(google_agenda, "criar_evento", criar)
    return criados


def _evento():
    br = timezone(timedelta(hours=-3))
    return {"titulo": "Dentista", "inicio": datetime(2026, 12, 10, 15, 0, tzinfo=br),
            "fim": datetime(2026, 12, 10, 16, 0, tzinfo=br), "local": None, "descricao": None}


def _propor(conv="c1"):
    rid = registro_treino.registrar("marca dentista", "", "criar_evento", {"titulo": "Dentista"}, True, None, "pendente")
    return acoes.propor(conv, _evento(), "Dentista — qui, 10/12, 15:00", rid), rid


def _desfecho(rid):
    with get_connection() as conn:
        return conn.execute("SELECT desfecho FROM registro_treino WHERE id = ?", (rid,)).fetchone()[0]


def test_propor_devolve_id_descricao_e_expiracao_em_10_min(banco_temporario, relogio_falso):
    a, _ = _propor()
    assert a["descricao"].startswith("Dentista")
    assert datetime.fromisoformat(a["expira_em"]) == T0.replace(tzinfo=timezone.utc) + timedelta(minutes=10)


def test_confirmar_cria_o_evento_uma_vez_so(banco_temporario, relogio_falso, eventos_criados):
    a, rid = _propor()
    r1 = acoes.confirmar(a["id"])
    r = acoes.confirmar(a["id"])
    assert r1["status"] == "confirmada" and "calendar.google.com/e/g1" in r1["response"]
    assert "Dentista" in r1["response"]
    assert r["status"] == "ja_resolvida" and len(eventos_criados) == 1
    assert eventos_criados[0]["inicio"] == _evento()["inicio"]  # voltou a datetime com fuso
    assert _desfecho(rid) == "confirmado"


def test_dois_confirmar_concorrentes_criam_um_evento(banco_temporario, relogio_falso, monkeypatch):
    criados = []
    monkeypatch.setattr(google_agenda, "criar_evento", lambda e: criados.append(e) or {"id": "1", "link": None})
    a, _ = _propor()
    resultados = []
    barreira = threading.Barrier(2)

    def rodar():
        barreira.wait()
        resultados.append(acoes.confirmar(a["id"])["status"])

    ts = [threading.Thread(target=rodar) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(resultados) == ["confirmada", "ja_resolvida"] and len(criados) == 1


def test_confirmar_depois_de_10_min_responde_expirada_sem_criar(banco_temporario, relogio_falso, eventos_criados):
    a, rid = _propor()
    relogio_falso["agora"] = T0 + timedelta(minutes=10, seconds=1)
    r = acoes.confirmar(a["id"])
    assert r["status"] == "expirada" and eventos_criados == []
    assert _desfecho(rid) == "expirado"
    assert acoes.confirmar(a["id"])["status"] == "expirada"


def test_cancelar_nao_cria_e_registra_cancelado(banco_temporario, relogio_falso, eventos_criados):
    a, rid = _propor()
    assert acoes.cancelar(a["id"])["status"] == "cancelada"
    assert eventos_criados == [] and _desfecho(rid) == "cancelado"
    assert acoes.confirmar(a["id"])["status"] == "ja_resolvida"
    assert acoes.cancelar(a["id"])["status"] == "ja_resolvida"


@pytest.mark.parametrize("exc,trecho", [
    (google_agenda.NaoConectado(), "não está conectado"),
    (google_agenda.TokenRevogado(), "revogado"),
    (google_agenda.SemConexao(), "Não consegui falar"),
    (RuntimeError("boom segredo"), "Não consegui criar"),
])
def test_falha_do_google_marca_falhou_com_mensagem(banco_temporario, relogio_falso, monkeypatch, exc, trecho):
    def falha(evento):
        raise exc

    monkeypatch.setattr(google_agenda, "criar_evento", falha)
    a, rid = _propor()
    r = acoes.confirmar(a["id"])
    assert r["status"] == "falhou" and trecho in r["response"] and "segredo" not in r["response"]
    assert _desfecho(rid) == "falhou"
    with get_connection() as conn:
        assert conn.execute("SELECT status FROM acoes_pendentes WHERE id = ?", (a["id"],)).fetchone()[0] == "falhou"
    assert acoes.confirmar(a["id"])["status"] == "ja_resolvida"


def test_pendente_mais_recente_ignora_outra_conversa_e_vencidas(banco_temporario, relogio_falso):
    velha, _ = _propor("c1")
    relogio_falso["agora"] = T0 + timedelta(minutes=5)
    nova, _ = _propor("c1")
    _propor("c2")
    assert acoes.pendente_mais_recente("c1")["id"] == nova["id"]
    assert acoes.pendente_mais_recente("outra") is None
    relogio_falso["agora"] = T0 + timedelta(minutes=12)  # velha venceu, nova não
    assert acoes.pendente_mais_recente("c1")["id"] == nova["id"]
    relogio_falso["agora"] = T0 + timedelta(minutes=16)
    assert acoes.pendente_mais_recente("c1") is None


def test_expirar_vencidas_atualiza_o_registro_de_treino(banco_temporario, relogio_falso):
    a, rid = _propor("c1")
    b, rid_b = _propor("c2")
    assert acoes.expirar_vencidas() == 0
    relogio_falso["agora"] = T0 + timedelta(minutes=11)
    assert acoes.expirar_vencidas() == 2
    assert acoes.expirar_vencidas() == 0
    assert _desfecho(rid) == "expirado" and _desfecho(rid_b) == "expirado"


def test_nova_proposta_substitui_a_pendente_da_mesma_conversa(banco_temporario, relogio_falso, eventos_criados):
    a, rid_a = _propor("c1")
    outra, rid_o = _propor("c2")
    b, rid_b = _propor("c1")
    assert _desfecho(rid_a) == "substituido" and _desfecho(rid_b) == "pendente"
    assert _desfecho(rid_o) == "pendente"  # outra conversa não é afetada
    r = acoes.confirmar(a["id"])  # botão da proposta antiga
    assert r["status"] == "ja_resolvida" and eventos_criados == []
    assert acoes.cancelar(a["id"])["status"] == "ja_resolvida"
    assert acoes.confirmar(b["id"])["status"] == "confirmada" and len(eventos_criados) == 1


def test_proposta_vencida_nao_vira_substituida_e_continua_expirando(banco_temporario, relogio_falso):
    a, rid_a = _propor("c1")
    relogio_falso["agora"] = T0 + timedelta(minutes=11)
    _propor("c1")
    assert _desfecho(rid_a) == "pendente"
    assert acoes.expirar_vencidas() == 1
    assert _desfecho(rid_a) == "expirado"


def test_duas_propostas_e_dois_sim_criam_um_evento_so(banco_temporario, relogio_falso, eventos_criados):
    from app import orchestrator
    _propor("c1")
    _propor("c1")
    orchestrator.handle_command("sim", "c1")
    orchestrator.handle_command("sim", "c1")
    assert len(eventos_criados) == 1


def test_tique_expira_acoes_e_segue_mesmo_se_falhar(banco_temporario, monkeypatch):
    chamadas = []
    monkeypatch.setattr(acoes, "expirar_vencidas", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(agendador.resumo_email, "ultimo_ok_de", lambda d: chamadas.append(d) or {"ok": 1})
    agendador.tique()
    assert chamadas  # o resumo foi avaliado apesar da falha


@pytest.fixture
def cliente(banco_temporario, monkeypatch, tmp_path):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente",
                        lambda: {"valida": True, "motivo": "ok", "cliente": "Teste", "expira_em": None})
    monkeypatch.setenv("API_KEY", "chave-local-teste")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main, "ENV_PATH", str(tmp_path / ".env"))
    rate_limit._historico.clear()
    with TestClient(main.app) as c:
        yield c
    rate_limit._historico.clear()


def test_rotas_exigem_chave_local_e_404_para_id_desconhecido(cliente, eventos_criados):
    assert cliente.post("/acoes/x/confirmar").status_code in (401, 403)
    assert cliente.post("/acoes/x/cancelar").status_code in (401, 403)
    assert cliente.post("/acoes/x/confirmar", headers=HEADERS).status_code == 404
    assert cliente.post("/acoes/x/cancelar", headers=HEADERS).status_code == 404
    a, _ = _propor()
    r = cliente.post(f"/acoes/{a['id']}/confirmar", headers=HEADERS)
    assert r.status_code == 200 and r.json()["status"] == "confirmada"
    a2, _ = _propor()
    r = cliente.post(f"/acoes/{a2['id']}/cancelar", headers=HEADERS)
    assert r.json()["status"] == "cancelada"
