"""
Ambiente isolado da prova: o Zane de verdade (orchestrator.handle_command),
num banco temporário, com memória vetorial desligada, agenda e Gmail falsos.
Nenhum evento, e-mail ou dado do Zane instalado é tocado.

`isolar_banco()` precisa rodar antes de qualquer `import app`, porque o
banco e a memória leem o caminho no import.
"""
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, time as hora, timedelta

import requests


def isolar_banco() -> str:
    pasta = tempfile.mkdtemp(prefix="zane-prova-")
    os.environ["ZANE_DB_PATH"] = os.path.join(pasta, "zane.db")
    os.environ["ZANE_MEMORY_PATH"] = os.path.join(pasta, "memory")
    return pasta


def limpar(pasta: str) -> None:
    """Apaga o banco temporário (tem os textos dos pedidos reais)."""
    shutil.rmtree(pasta, ignore_errors=True)


def _proibido(nome: str):
    def falha(*a, **k):
        raise AssertionError(f"a prova não pode chamar {nome}")
    return falha


def eventos_falsos(agora: datetime) -> list[dict]:
    """Os 4 eventos da agenda falsa, relativos a `agora` (no formato de google_agenda._ler_evento)."""
    fuso = agora.tzinfo
    hoje = agora.date()

    def em(dias: int, h: int) -> datetime:
        return datetime.combine(hoje + timedelta(days=dias), hora(h), fuso)

    ate_sexta = (4 - hoje.weekday()) % 7 or 7
    meia_noite = datetime.combine(hoje + timedelta(days=5), hora.min, fuso)
    return [
        {"id": "falso-dentista", "titulo": "Dentista", "inicio": em(1, 15), "fim": em(1, 16), "dia_inteiro": False},
        {"id": "falso-reuniao", "titulo": "Reunião com o João", "inicio": em(ate_sexta, 10),
         "fim": em(ate_sexta, 11), "dia_inteiro": False},
        {"id": "falso-academia", "titulo": "Academia", "inicio": em(2, 7), "fim": em(2, 8), "dia_inteiro": False},
        {"id": "falso-aniversario", "titulo": "Aniversário da Ana", "inicio": meia_noite,
         "fim": meia_noite + timedelta(days=1), "dia_inteiro": True},
    ]


def _agora() -> datetime:
    return datetime.now().astimezone()


def _listar_eventos(agora: datetime, dias: int = 365) -> list[dict]:
    fim = agora + timedelta(days=dias)
    return [e for e in eventos_falsos(_agora()) if e["fim"] > agora and e["inicio"] < fim]


# Quantos artigos a fonte achou no último pedido (a prova mede a busca, não só a linha).
_artigos = {"ultimo": 0}


def preparar(modelo: str | None = None, trocar=setattr, fonte: str = "modelo", zim: str | None = None) -> None:
    """Configura o Zane para a prova. `trocar` é setattr (script) ou monkeypatch.setattr (testes).

    `fonte`: modelo | offline | online (fonte de consulta); offline precisa de `zim`.
    """
    from app import config, gmail_imap, gmail_smtp, google_agenda, memory, resumo_email
    from app.database import init_db

    init_db()
    config.ensure_defaults()
    config.set_setting("motor_ia", "ollama")
    if modelo:
        config.set_setting("modelo_ollama", modelo)
    if fonte == "offline":
        if not zim:
            raise ValueError("A prova com a fonte offline precisa do arquivo .zim (--zim).")
        config.set_setting("fonte_zim_arquivo", zim)
        config.set_setting("fonte_consulta", "wikipedia_offline")
    elif fonte == "online":
        config.set_setting("fonte_online_aceita", "true")
        config.set_setting("fonte_consulta", "wikipedia_online")
    elif fonte != "modelo":
        raise ValueError(f"Fonte inválida: {fonte!r}.")
    from app import fonte_consulta
    consultar_original = fonte_consulta.consultar

    def consultar_contando(texto):
        trechos = consultar_original(texto)
        _artigos["ultimo"] = len(trechos)
        return trechos

    trocar(fonte_consulta, "consultar", consultar_contando)
    trocar(memory, "recall", lambda *a, **k: [])
    trocar(memory, "remember", lambda *a, **k: None)
    trocar(google_agenda, "conectado", lambda: True)
    trocar(google_agenda, "listar_eventos", _listar_eventos)
    trocar(google_agenda, "criar_evento", _proibido("google_agenda.criar_evento"))
    trocar(google_agenda, "apagar_evento", _proibido("google_agenda.apagar_evento"))
    trocar(google_agenda, "mover_evento", _proibido("google_agenda.mover_evento"))
    trocar(gmail_imap, "configurado", lambda: True)
    trocar(gmail_smtp, "enviar", _proibido("gmail_smtp.enviar"))
    trocar(resumo_email, "ultimo", lambda: None)


def memoria_modelo_gb(nome: str) -> float | None:
    """Memória que o modelo carregado ocupa no Ollama, ou None se não der para medir."""
    from app import ia_local
    try:
        modelos = requests.get(ia_local.url_base() + "/api/ps", timeout=ia_local.TIMEOUT_STATUS).json()["models"]
        return next((m["size"] / 1e9 for m in modelos if m["name"] == nome), None)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


def _acao(acao_pendente: dict | None) -> tuple[str | None, dict | None]:
    if not acao_pendente:
        return None, None
    from app.database import get_connection
    with get_connection() as conn:
        linha = conn.execute("SELECT tipo, argumentos FROM acoes_pendentes WHERE id = ?",
                             (acao_pendente["id"],)).fetchone()
    return (linha["tipo"], json.loads(linha["argumentos"])) if linha else (None, None)


def executar(texto: str) -> dict:
    """Roda um pedido numa conversa nova e devolve o que a prova corrige."""
    from app import orchestrator
    from app.database import get_connection

    with get_connection() as conn:
        try:
            conn.execute("DELETE FROM response_cache")
            conn.commit()
        except Exception:
            pass
    _artigos["ultimo"] = 0
    inicio = time.time()
    try:
        resultado = orchestrator.handle_command(texto)
        tipo, dados = _acao(resultado.get("acao_pendente"))
    except Exception as e:  # um item com problema não pode derrubar uma prova de uma hora
        resultado, tipo, dados = {"source": "erro_prova", "response": f"{type(e).__name__}: {e}"}, None, None
    segundos = time.time() - inicio
    return {"source": resultado.get("source"), "response": resultado.get("response") or "",
            "segundos": segundos, "acao_tipo": tipo, "acao_dados": dados, "fonte": resultado.get("fonte"),
            "artigos": _artigos["ultimo"]}
