"""
Conexão com o Google Agenda: OAuth de app instalado (PKCE S256) com
redirecionamento para o próprio backend em 127.0.0.1, e criação, busca e
remoção de eventos.

Só usa `requests` (sem bibliotecas do Google). O token fica num arquivo
separado do zane.db, de propósito: o backup do app desktop só copia o
zane.db e memory/, então o token nunca entra num backup exportável.

Nada aqui registra em log (nem inclui em mensagens de erro) tokens, o
client secret, o `code` ou o `code_verifier`.
"""
import base64
import hashlib
import json
import os
import secrets
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

import requests

from app import database

ESCOPO = "https://www.googleapis.com/auth/calendar.events"
URL_AUTORIZACAO = "https://accounts.google.com/o/oauth2/v2/auth"
URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_EVENTOS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
VALIDADE_STATE_S = 600
MARGEM_RENOVACAO_S = 60
TIMEOUT = (5, 30)


class ErroAgenda(Exception):
    """Erro genérico da Agenda. A mensagem nunca contém tokens."""


class NaoConectado(ErroAgenda):
    pass


class TokenRevogado(ErroAgenda):
    pass


class SemConexao(ErroAgenda):
    pass


# {state: {"verifier", "redirect_uri", "expira"}} - só em memória do processo
_pendentes: dict = {}
_trava = threading.Lock()


def caminho_token() -> str:
    explicito = os.getenv("ZANE_GOOGLE_TOKEN_PATH", "").strip()
    if explicito:
        return explicito
    pasta = os.path.dirname(os.path.abspath(database.DB_PATH))
    return os.path.join(pasta, "google_token.json")


def _ler_token() -> dict | None:
    try:
        with open(caminho_token(), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def _gravar_token(dados: dict) -> None:
    """Grava de forma atômica, com 0o600 desde a criação."""
    caminho = caminho_token()
    pasta = os.path.dirname(os.path.abspath(caminho))
    os.makedirs(pasta, exist_ok=True)
    tmp = f"{caminho}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, caminho)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.chmod(caminho, 0o600)


def desconectar() -> None:
    try:
        os.unlink(caminho_token())
    except FileNotFoundError:
        pass


def conectado() -> bool:
    dados = _ler_token()
    return bool(dados and dados.get("refresh_token"))


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def url_de_consentimento(redirect_uri: str) -> str:
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    desafio = _b64(hashlib.sha256(verifier.encode("ascii")).digest())
    agora = time.time()
    with _trava:
        for s in [s for s, v in _pendentes.items() if v["expira"] <= agora]:
            del _pendentes[s]
        _pendentes[state] = {
            "verifier": verifier,
            "redirect_uri": redirect_uri,
            "expira": agora + VALIDADE_STATE_S,
        }
    params = {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": ESCOPO,
        "code_challenge": desafio,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return f"{URL_AUTORIZACAO}?{urlencode(params)}"


def _pedir(metodo: str, url: str, **kwargs):
    try:
        return getattr(requests, metodo)(url, timeout=TIMEOUT, **kwargs)
    except (requests.ConnectionError, requests.Timeout):
        raise SemConexao("sem conexão com o Google") from None
    except requests.RequestException:
        raise ErroAgenda("falha ao falar com o Google") from None


def _post(url: str, **kwargs):
    return _pedir("post", url, **kwargs)


def _erro_google(resp) -> str:
    try:
        return str(resp.json().get("error", ""))
    except Exception:
        return ""


def concluir(code: str, state: str, redirect_uri: str) -> None:
    with _trava:
        pendente = _pendentes.pop(state, None)  # uso único
    if not pendente or pendente["expira"] <= time.time():
        raise ValueError("state inválido ou expirado")
    if pendente["redirect_uri"] != redirect_uri:
        raise ValueError("redirect_uri não confere")
    resp = _post(
        URL_TOKEN,
        data={
            "code": code,
            "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
            "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": pendente["verifier"],
        },
    )
    if resp.status_code != 200:
        raise ErroAgenda("o Google recusou o código de autorização")
    dados = resp.json()
    if not dados.get("refresh_token") or not dados.get("access_token"):
        raise ErroAgenda("resposta do Google sem token")
    _gravar_token(
        {
            "refresh_token": dados["refresh_token"],
            "access_token": dados["access_token"],
            "expira_em": time.time() + int(dados.get("expires_in", 3600)),
        }
    )


def _access_token() -> str:
    dados = _ler_token()
    if not dados or not dados.get("refresh_token"):
        raise NaoConectado("Google Agenda não conectada")
    if dados.get("access_token") and float(dados.get("expira_em", 0)) - time.time() >= MARGEM_RENOVACAO_S:
        return dados["access_token"]
    resp = _post(
        URL_TOKEN,
        data={
            "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
            "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
            "refresh_token": dados["refresh_token"],
            "grant_type": "refresh_token",
        },
    )
    if resp.status_code != 200:
        if _erro_google(resp) == "invalid_grant":
            desconectar()
            raise TokenRevogado("o acesso à Agenda foi revogado")
        raise ErroAgenda(f"não foi possível renovar o acesso (HTTP {resp.status_code})")
    novo = resp.json()
    dados["access_token"] = novo["access_token"]
    dados["expira_em"] = time.time() + int(novo.get("expires_in", 3600))
    if novo.get("refresh_token"):
        dados["refresh_token"] = novo["refresh_token"]
    _gravar_token(dados)
    return dados["access_token"]


def criar_evento(evento: dict) -> dict:
    token = _access_token()
    corpo = {
        "summary": evento["titulo"],
        "start": {"dateTime": evento["inicio"].isoformat()},
        "end": {"dateTime": evento["fim"].isoformat()},
    }
    if evento.get("local"):
        corpo["location"] = evento["local"]
    if evento.get("descricao"):
        corpo["description"] = evento["descricao"]
    if evento.get("repeticao"):
        corpo["recurrence"] = evento["repeticao"]
        corpo["start"]["timeZone"] = corpo["end"]["timeZone"] = evento["fuso"]
    resp = _post(URL_EVENTOS, json=corpo, headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 401:
        # O acesso foi revogado/expirou de vez: pede para conectar de novo.
        desconectar()
        raise TokenRevogado("o acesso à Agenda foi revogado")
    if not 200 <= resp.status_code < 300:
        raise ErroAgenda(f"o Google recusou o evento (HTTP {resp.status_code})")
    dados = resp.json()
    return {"id": dados.get("id"), "link": dados.get("htmlLink")}


def _conferir(resp, o_que: str) -> None:
    if resp.status_code == 401:
        desconectar()
        raise TokenRevogado("o acesso à Agenda foi revogado")
    if not 200 <= resp.status_code < 300:
        raise ErroAgenda(f"o Google recusou {o_que} (HTTP {resp.status_code})")


def _ler_evento(item: dict, fuso) -> dict | None:
    inicio, fim = item.get("start") or {}, item.get("end") or {}
    try:
        if inicio.get("dateTime"):
            de, ate = (datetime.fromisoformat(x["dateTime"]).astimezone(fuso) for x in (inicio, fim))
        else:
            de, ate = (datetime.fromisoformat(x["date"]).replace(tzinfo=fuso) for x in (inicio, fim))
        return {"id": item["id"], "titulo": item.get("summary") or "", "inicio": de, "fim": ate,
                "dia_inteiro": not inicio.get("dateTime"), "serie": item.get("recurringEventId"), "local": item.get("location") or None,
                "recusado": any(a.get("self") and a.get("responseStatus") == "declined" for a in item.get("attendees") or [])}
    except (KeyError, TypeError, ValueError):
        return None


def listar_eventos(agora: datetime, dias: int = 365) -> list[dict]:
    """Eventos da agenda principal de `agora` em diante, em ordem. Cada repetição é um evento."""
    cabecalho = {"Authorization": f"Bearer {_access_token()}"}
    params = {
        "timeMin": agora.isoformat(),
        "timeMax": (agora + timedelta(days=dias)).isoformat(),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": 2500,
        "fields": "nextPageToken,items(id,summary,location,start,end,recurringEventId,attendees(self,responseStatus))",
    }
    eventos = []
    while True:
        resp = _pedir("get", URL_EVENTOS, params=params, headers=cabecalho)
        _conferir(resp, "a leitura da agenda")
        dados = resp.json()
        eventos += [e for e in (_ler_evento(i, agora.tzinfo) for i in dados.get("items", [])) if e]
        if not dados.get("nextPageToken"):
            return eventos
        params = {**params, "pageToken": dados["nextPageToken"]}


def ler_evento(evento_id: str, agora: datetime) -> dict | None:
    """Um evento pelo identificador. None = foi apagado ou cancelado."""
    resp = _pedir("get", f"{URL_EVENTOS}/{quote(evento_id, safe='')}", headers={"Authorization": f"Bearer {_access_token()}"},
                  params={"fields": "id,status,summary,start,end,recurringEventId"})
    if resp.status_code in (404, 410):
        return None
    _conferir(resp, "a leitura do evento")
    dados = resp.json()
    if dados.get("status") == "cancelled":
        return None
    evento = _ler_evento(dados, agora.tzinfo)
    if evento is None:
        raise ErroAgenda("o Google devolveu um evento sem data")
    return evento


def apagar_evento(evento_id: str) -> None:
    """Apaga um evento. Se ele já não existe, o resultado é o mesmo: não dá erro."""
    cabecalho = {"Authorization": f"Bearer {_access_token()}"}
    resp = _pedir("delete", f"{URL_EVENTOS}/{quote(evento_id, safe='')}", headers=cabecalho)
    if resp.status_code not in (404, 410):
        _conferir(resp, "apagar o evento")


def _corpo_do_evento(evento: dict) -> dict:
    """O evento no formato do Google. Aceita dia inteiro, fuso (nome IANA) e repetição."""
    if evento.get("dia_inteiro"):
        de, ate = ({"date": evento[c].date().isoformat()} for c in ("inicio", "fim"))
    else:
        de, ate = ({"dateTime": evento[c].isoformat()} for c in ("inicio", "fim"))
        if evento.get("fuso"):
            de["timeZone"] = ate["timeZone"] = evento["fuso"]  # o Google exige nos eventos que se repetem
    corpo = {"summary": evento["titulo"], "start": de, "end": ate,
             "location": evento.get("local") or "", "description": evento.get("descricao") or ""}
    if evento.get("repeticao"):
        corpo["recurrence"] = evento["repeticao"]
    return corpo


def importar_evento(evento: dict, ical_uid: str) -> dict:
    """Põe na agenda a cópia de um convite, com o identificador dele. Não avisa quem convidou."""
    resp = _post(f"{URL_EVENTOS}/import", json={**_corpo_do_evento(evento), "iCalUID": ical_uid},
                 headers={"Authorization": f"Bearer {_access_token()}"})
    _conferir(resp, "o convite")
    return {"id": resp.json().get("id")}


def alterar_evento(evento_id: str, evento: dict) -> None:
    resp = _pedir("patch", f"{URL_EVENTOS}/{quote(evento_id, safe='')}", json=_corpo_do_evento(evento),
                  params={"sendUpdates": "none"}, headers={"Authorization": f"Bearer {_access_token()}"})
    _conferir(resp, "a mudança do evento")


def mover_evento(evento_id: str, evento: dict) -> None:
    """Muda só o dia e a hora: título, local, convidados e o resto ficam como estão."""
    # O campo que não vale vai como None: sem isso o Google recusa trocar dia inteiro por hora marcada.
    if evento.get("dia_inteiro"):
        de, ate = ({"date": evento[c].date().isoformat(), "dateTime": None} for c in ("inicio", "fim"))
    else:
        de, ate = ({"dateTime": evento[c].isoformat(), "date": None} for c in ("inicio", "fim"))
    resp = _pedir("patch", f"{URL_EVENTOS}/{quote(evento_id, safe='')}", json={"start": de, "end": ate},
                  params={"sendUpdates": "none"}, headers={"Authorization": f"Bearer {_access_token()}"})
    _conferir(resp, "a mudança do evento")


def existe_ical(ical_uid: str) -> bool:
    """O convite já está na agenda, ou já esteve e foi apagado?"""
    resp = _pedir("get", URL_EVENTOS, headers={"Authorization": f"Bearer {_access_token()}"},
                  params={"iCalUID": ical_uid, "showDeleted": "true", "maxResults": 1, "fields": "items(id)"})
    _conferir(resp, "a leitura da agenda")
    return bool(resp.json().get("items"))
