"""
Testes da conexão com o Google Agenda (app/google_agenda.py).
Todo HTTP do Google é simulado: nada sai da máquina.
"""
import json
import os
import stat
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from app import google_agenda
from tests.test_credenciais import CHAVE_LOCAL, HEADERS, cliente  # noqa: F401

REDIRECT = "http://127.0.0.1:8000/google/callback"
EVENTO = {
    "titulo": "Reunião",
    "inicio": datetime(2026, 12, 10, 14, 0, tzinfo=timezone(timedelta(hours=-3))),
    "fim": datetime(2026, 12, 10, 15, 0, tzinfo=timezone(timedelta(hours=-3))),
    "local": "Sala 1",
    "descricao": None,
}


class Resp:
    def __init__(self, status=200, dados=None):
        self.status_code = status
        self._dados = dados or {}
        self.text = json.dumps(self._dados)

    def json(self):
        return self._dados


@pytest.fixture(autouse=True)
def ambiente(banco_temporario, monkeypatch, tmp_path):
    monkeypatch.delenv("ZANE_GOOGLE_TOKEN_PATH", raising=False)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id-teste.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "GOCSPX-segredo123")
    google_agenda._pendentes.clear()


def _state_da_url(url):
    return parse_qs(urlparse(url).query)["state"][0]


def _gravar_token(expira_em, access="acc-velho"):
    google_agenda._gravar_token(
        {"refresh_token": "ref-1", "access_token": access, "expira_em": expira_em}
    )


def test_url_tem_pkce_escopo_unico_e_offline():
    q = parse_qs(urlparse(google_agenda.url_de_consentimento(REDIRECT)).query)
    assert q["scope"] == ["https://www.googleapis.com/auth/calendar.events"]
    assert q["code_challenge_method"] == ["S256"]
    assert q["access_type"] == ["offline"]
    assert q["prompt"] == ["consent"]
    assert q["response_type"] == ["code"]
    assert q["redirect_uri"] == [REDIRECT]
    assert q["client_id"] == ["id-teste.apps.googleusercontent.com"]
    assert q["code_challenge"][0] and q["state"][0]
    assert "client_secret" not in q


def test_callback_com_state_desconhecido_nao_grava_token(cliente, monkeypatch):
    chamadas = []
    monkeypatch.setattr(google_agenda.requests, "post", lambda *a, **k: chamadas.append(1))
    r = cliente.get("/google/callback", params={"code": "x", "state": "inventado"})
    assert r.status_code == 400
    assert not chamadas
    assert not os.path.exists(google_agenda.caminho_token())


def test_state_e_de_uso_unico(monkeypatch):
    monkeypatch.setattr(
        google_agenda.requests, "post",
        lambda *a, **k: Resp(200, {"access_token": "a", "refresh_token": "r", "expires_in": 3600}),
    )
    state = _state_da_url(google_agenda.url_de_consentimento(REDIRECT))
    google_agenda.concluir("cod", state, REDIRECT)
    with pytest.raises(ValueError):
        google_agenda.concluir("cod", state, REDIRECT)


def test_state_expirado_e_redirect_diferente_sao_recusados(monkeypatch):
    monkeypatch.setattr(google_agenda.requests, "post", lambda *a, **k: pytest.fail("não deve chamar"))
    state = _state_da_url(google_agenda.url_de_consentimento(REDIRECT))
    with pytest.raises(ValueError):
        google_agenda.concluir("c", state, "http://evil.example/google/callback")
    state = _state_da_url(google_agenda.url_de_consentimento(REDIRECT))
    google_agenda._pendentes[state]["expira"] = time.time() - 1
    with pytest.raises(ValueError):
        google_agenda.concluir("c", state, REDIRECT)


def test_token_gravado_com_permissao_600_e_troca_usa_verifier(monkeypatch):
    vistos = {}

    def post(url, data=None, **k):
        vistos["url"], vistos["data"], vistos["k"] = url, data, k
        return Resp(200, {"access_token": "a", "refresh_token": "r", "expires_in": 3600})

    monkeypatch.setattr(google_agenda.requests, "post", post)
    state = _state_da_url(google_agenda.url_de_consentimento(REDIRECT))
    verifier = google_agenda._pendentes[state]["verifier"]
    google_agenda.concluir("cod", state, REDIRECT)
    assert vistos["url"] == "https://oauth2.googleapis.com/token"
    assert vistos["data"]["code_verifier"] == verifier
    assert vistos["k"].get("timeout")
    caminho = google_agenda.caminho_token()
    assert stat.S_IMODE(os.stat(caminho).st_mode) == 0o600
    dados = json.load(open(caminho))
    assert dados["refresh_token"] == "r" and dados["expira_em"] > time.time()
    assert google_agenda.conectado()


def test_permissao_600_mesmo_se_arquivo_existia_aberto():
    caminho = google_agenda.caminho_token()
    open(caminho, "w").write("{}")
    os.chmod(caminho, 0o644)
    _gravar_token(time.time() + 3600)
    assert stat.S_IMODE(os.stat(caminho).st_mode) == 0o600


def test_criar_evento_renova_token_vencido_antes(monkeypatch):
    _gravar_token(time.time() + 10)
    ordem = []

    def post(url, **k):
        ordem.append(url)
        if "oauth2" in url:
            assert k["data"]["grant_type"] == "refresh_token"
            assert k["data"]["refresh_token"] == "ref-1"
            return Resp(200, {"access_token": "acc-novo", "expires_in": 3600})
        assert k["headers"]["Authorization"] == "Bearer acc-novo"
        return Resp(200, {"id": "ev1", "htmlLink": "https://cal/ev1"})

    monkeypatch.setattr(google_agenda.requests, "post", post)
    assert google_agenda.criar_evento(EVENTO) == {"id": "ev1", "link": "https://cal/ev1"}
    assert ordem[0] == "https://oauth2.googleapis.com/token"
    salvo = json.load(open(google_agenda.caminho_token()))
    assert salvo["refresh_token"] == "ref-1" and salvo["access_token"] == "acc-novo"


def test_criar_evento_sem_renovar_se_token_valido(monkeypatch):
    _gravar_token(time.time() + 3000)
    urls = []

    def post(url, **k):
        urls.append(url)
        return Resp(200, {"id": "e", "htmlLink": "l"})

    monkeypatch.setattr(google_agenda.requests, "post", post)
    google_agenda.criar_evento(EVENTO)
    assert len(urls) == 1


def test_criar_evento_manda_datas_com_fuso_na_agenda_primary(monkeypatch):
    _gravar_token(time.time() + 3000)
    visto = {}

    def post(url, **k):
        visto["url"], visto["json"], visto["k"] = url, k["json"], k
        return Resp(200, {"id": "e", "htmlLink": "l"})

    monkeypatch.setattr(google_agenda.requests, "post", post)
    google_agenda.criar_evento(EVENTO)
    assert visto["url"] == "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    assert visto["json"]["summary"] == "Reunião"
    assert visto["json"]["location"] == "Sala 1"
    assert visto["json"]["start"]["dateTime"] == "2026-12-10T14:00:00-03:00"
    assert visto["json"]["end"]["dateTime"] == "2026-12-10T15:00:00-03:00"
    assert visto["k"].get("timeout")


def test_invalid_grant_vira_token_revogado_e_desconecta(monkeypatch):
    _gravar_token(time.time() - 5)
    monkeypatch.setattr(
        google_agenda.requests, "post", lambda *a, **k: Resp(400, {"error": "invalid_grant"})
    )
    with pytest.raises(google_agenda.TokenRevogado):
        google_agenda.criar_evento(EVENTO)
    assert not os.path.exists(google_agenda.caminho_token())
    assert not google_agenda.conectado()


def test_http_401_ao_criar_evento_vira_token_revogado_e_desconecta(monkeypatch):
    _gravar_token(time.time() + 3000)
    monkeypatch.setattr(google_agenda.requests, "post", lambda *a, **k: Resp(401, {"error": {"code": 401}}))
    with pytest.raises(google_agenda.TokenRevogado):
        google_agenda.criar_evento(EVENTO)
    assert not google_agenda.conectado()


def test_sem_arquivo_nao_conectado_e_erros_de_rede(monkeypatch):
    with pytest.raises(google_agenda.NaoConectado):
        google_agenda.criar_evento(EVENTO)
    _gravar_token(time.time() + 3000)

    def cai(*a, **k):
        raise requests.ConnectionError("x")

    monkeypatch.setattr(google_agenda.requests, "post", cai)
    with pytest.raises(google_agenda.SemConexao):
        google_agenda.criar_evento(EVENTO)


def test_erro_do_google_nao_vaza_token(monkeypatch):
    _gravar_token(time.time() + 3000, access="SEGREDO-ACC")
    monkeypatch.setattr(
        google_agenda.requests, "post", lambda *a, **k: Resp(403, {"error": {"message": "SEGREDO-ACC"}})
    )
    with pytest.raises(google_agenda.ErroAgenda) as e:
        google_agenda.criar_evento(EVENTO)
    assert "SEGREDO" not in str(e.value) and "ref-1" not in str(e.value)


def test_token_nunca_aparece_em_respostas_da_api(cliente):
    _gravar_token(time.time() + 3000, access="ACC-SECRETO-XYZ")
    for rota in ("/credenciais/estado", "/setup-info", "/settings"):
        r = cliente.get(rota, headers=HEADERS)
        assert r.status_code == 200
        for segredo in ("ACC-SECRETO-XYZ", "ref-1", "GOCSPX-segredo123"):
            assert segredo not in r.text
    assert cliente.get("/credenciais/estado", headers=HEADERS).json()["google_agenda_conectada"] is True


def test_callback_nao_exige_chave_local(cliente):
    r = cliente.get("/google/callback", params={"code": "x", "state": "y"})
    assert r.status_code != 401 and r.status_code != 403


def test_callback_nunca_mostra_o_texto_cru_do_erro(cliente):
    r = cliente.get("/google/callback", params={"error": "<script>alert(1)</script>"})
    assert "script" not in r.text and "alert" not in r.text
    assert r.status_code == 400


def test_callback_acesso_negado_usa_mensagem_i18n(cliente):
    from app import i18n
    r = cliente.get("/google/callback", params={"error": "access_denied"})
    assert i18n.t("google_callback_negado") in r.text


def _registro(caminho):
    import logging
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", caminho, "1.1", 200), None,
    )


def test_filtro_do_log_remove_code_e_state_do_callback():
    from app.logging_config import FiltroCallbackGoogle
    r = _registro("/google/callback?code=SEGREDO-COD&state=SEGREDO-ST")
    assert FiltroCallbackGoogle().filter(r) is True
    texto = r.getMessage()
    assert "SEGREDO" not in texto and "code=" not in texto
    assert "/google/callback" in texto and "200" in texto


def test_filtro_do_log_mantem_outros_caminhos():
    from app.logging_config import FiltroCallbackGoogle
    r = _registro("/memory/search?q=abc")
    FiltroCallbackGoogle().filter(r)
    assert "q=abc" in r.getMessage()


def test_filtro_instalado_no_uvicorn_access_ao_importar_main():
    import logging
    from app import main  # noqa: F401
    from app.logging_config import FiltroCallbackGoogle
    filtros = logging.getLogger("uvicorn.access").filters
    assert any(isinstance(f, FiltroCallbackGoogle) for f in filtros)


def test_callback_sucesso_mostra_pagina(cliente, monkeypatch):
    monkeypatch.setattr(
        google_agenda.requests, "post",
        lambda *a, **k: Resp(200, {"access_token": "a", "refresh_token": "r", "expires_in": 3600}),
    )
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "GOCSPX-x")
    url = cliente.get("/google/conectar", headers=HEADERS).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["redirect_uri"][0].endswith("/google/callback")
    r = cliente.get("/google/callback", params={"code": "c", "state": q["state"][0]})
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert google_agenda.conectado()


def test_conectar_sem_credenciais_da_400_e_exige_chave(cliente, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "")
    assert cliente.get("/google/conectar").status_code in (401, 403)
    assert cliente.get("/google/conectar", headers=HEADERS).status_code == 400


def test_desconectar_apaga_token(cliente):
    _gravar_token(time.time() + 3000)
    assert cliente.post("/google/desconectar", headers=HEADERS).status_code == 200
    assert not google_agenda.conectado()


# ---------- convites ----------

CONVITE = {"titulo": "Projeto", "inicio": datetime(2026, 12, 24, 18, tzinfo=timezone.utc),
           "fim": datetime(2026, 12, 24, 19, tzinfo=timezone.utc)}


@pytest.fixture
def google_falso(monkeypatch):
    """Guarda cada chamada ao Google; `itens` é o que a leitura devolve."""
    _gravar_token(time.time() + 3000)
    estado = {"chamadas": [], "itens": []}

    def responder(metodo):
        def f(url, **k):
            estado["chamadas"].append((metodo, url, k))
            return Resp(200, {"id": "ev/1", "items": estado["itens"]})
        return f
    for metodo in ("get", "post", "patch"):
        monkeypatch.setattr(google_agenda.requests, metodo, responder(metodo))
    return estado


def test_importar_convite_guarda_o_identificador_e_a_repeticao(google_falso):
    evento = {**CONVITE, "fuso": "America/Sao_Paulo", "repeticao": ["RRULE:FREQ=WEEKLY"], "local": "Sala 2"}
    assert google_agenda.importar_evento(evento, "abc@google.com") == {"id": "ev/1"}
    ((_, url, k),) = google_falso["chamadas"]
    assert url == google_agenda.URL_EVENTOS + "/import" and k["json"]["iCalUID"] == "abc@google.com"
    assert k["json"]["recurrence"] == ["RRULE:FREQ=WEEKLY"] and k["json"]["location"] == "Sala 2"
    assert k["json"]["start"] == {"dateTime": "2026-12-24T18:00:00+00:00", "timeZone": "America/Sao_Paulo"}


def test_importar_dia_inteiro_usa_so_a_data(google_falso):
    google_agenda.importar_evento({**CONVITE, "dia_inteiro": True, "fim": CONVITE["fim"] + timedelta(days=1)}, "x")
    corpo = google_falso["chamadas"][0][2]["json"]
    assert corpo["start"] == {"date": "2026-12-24"} and corpo["end"] == {"date": "2026-12-25"}


def test_alterar_evento_nao_avisa_ninguem(google_falso):
    google_agenda.alterar_evento("ev/1", CONVITE)
    ((metodo, url, k),) = google_falso["chamadas"]
    assert metodo == "patch" and url.endswith("/ev%2F1") and k["params"] == {"sendUpdates": "none"}


def test_existe_ical_conta_os_apagados(google_falso):
    assert google_agenda.existe_ical("abc") is False
    google_falso["itens"] = [{"id": "ev1"}]
    assert google_agenda.existe_ical("abc") is True
    assert google_falso["chamadas"][0][2]["params"]["showDeleted"] == "true"
