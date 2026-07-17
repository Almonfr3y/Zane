"""
Testes da funcionalidade de voz (app/voice.py + endpoint /voice-command).

A transcrição real (Whisper) é mockada — os testes verificam o fluxo
completo (upload → transcrição → orquestrador → resposta) sem depender
de arquivos de áudio reais ou do modelo Whisper carregado em memória.
"""
import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

from app import licensing, voice


def _licenca_valida():
    return {"valida": True, "motivo": "ok", "cliente": "t", "expira_em": None}


@pytest.fixture
def app_voz(banco_temporario, monkeypatch):
    monkeypatch.setattr(licensing, "verificar_licenca_do_ambiente", _licenca_valida)
    monkeypatch.setenv("API_KEY", "chave-voz-teste")
    from app.main import app
    with TestClient(app) as cliente:
        yield cliente


# ---------- /voice-status ----------

def test_voice_status_quando_whisper_disponivel(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", True)
    monkeypatch.setattr(voice, "_modelo_whisper", None)
    r = app_voz.get("/voice-status")
    assert r.status_code == 200
    assert r.json()["disponivel"] is True


def test_voice_status_quando_whisper_indisponivel(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", False)
    r = app_voz.get("/voice-status")
    assert r.status_code == 200
    data = r.json()
    assert data["disponivel"] is False
    assert "instrucao" in data


# ---------- /voice-command ----------

def test_voice_command_sem_api_key_retorna_401(app_voz):
    r = app_voz.post(
        "/voice-command",
        files={"audio": ("teste.webm", b"audio fake", "audio/webm")},
    )
    assert r.status_code == 401


def test_voice_command_quando_whisper_indisponivel_retorna_503(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", False)
    r = app_voz.post(
        "/voice-command",
        headers={"X-API-Key": "chave-voz-teste"},
        files={"audio": ("teste.webm", b"audio fake", "audio/webm")},
    )
    assert r.status_code == 503


def test_voice_command_audio_vazio_retorna_400(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", True)
    r = app_voz.post(
        "/voice-command",
        headers={"X-API-Key": "chave-voz-teste"},
        files={"audio": ("teste.webm", b"", "audio/webm")},
    )
    assert r.status_code == 400


def test_voice_command_fluxo_completo_mockado(app_voz, monkeypatch):
    """Simula o fluxo completo: áudio → transcrição → orquestrador → resposta."""
    monkeypatch.setattr(voice, "_whisper_disponivel", True)
    monkeypatch.setattr(voice, "transcribe_audio", lambda b, **k: "configure nome para Jarvis")

    r = app_voz.post(
        "/voice-command",
        headers={"X-API-Key": "chave-voz-teste"},
        files={"audio": ("teste.webm", b"audio simulado", "audio/webm")},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["texto_transcrito"] == "configure nome para Jarvis"
    assert data["source"] in ("config_set", "config_set_ia")
    assert "Jarvis" in data["response"]


def test_voice_command_retorna_conversation_id(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", True)
    monkeypatch.setattr(voice, "transcribe_audio", lambda b, **k: "configure idioma para ingles")

    r = app_voz.post(
        "/voice-command",
        headers={"X-API-Key": "chave-voz-teste"},
        files={"audio": ("teste.webm", b"audio simulado", "audio/webm")},
    )
    assert r.status_code == 200
    assert r.json().get("conversation_id")


def test_voice_command_mantém_conversation_id_enviado(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", True)
    monkeypatch.setattr(voice, "transcribe_audio", lambda b, **k: "configure idioma para ingles")

    r = app_voz.post(
        "/voice-command",
        headers={"X-API-Key": "chave-voz-teste"},
        files={"audio": ("teste.webm", b"audio simulado", "audio/webm")},
        data={"conversation_id": "minha-conversa-123"},
    )
    assert r.status_code == 200
    assert r.json()["conversation_id"] == "minha-conversa-123"


def test_voice_command_erro_de_transcricao_retorna_500(app_voz, monkeypatch):
    monkeypatch.setattr(voice, "_whisper_disponivel", True)

    def transcricao_falha(*a, **k):
        raise RuntimeError("ffmpeg não encontrado")

    monkeypatch.setattr(voice, "transcribe_audio", transcricao_falha)

    r = app_voz.post(
        "/voice-command",
        headers={"X-API-Key": "chave-voz-teste"},
        files={"audio": ("teste.webm", b"audio simulado", "audio/webm")},
    )
    assert r.status_code == 500
    assert "ffmpeg" in r.json()["detail"]
