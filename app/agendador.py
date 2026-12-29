"""
Agendador em segundo plano: prepara o resumo de e-mails depois do horário
configurado e expira as ações pendentes vencidas. Uma thread daemon chama
`tique()` a cada 60 s; qualquer exceção é registrada e engolida.
"""
import logging
import os
import threading
import time
from datetime import datetime, timedelta

from app import acoes, aviso_compromisso, config, convites, gmail_imap, resumo_email
from app.database import log_error

logger = logging.getLogger("zane.agendador")

INTERVALO_S = 60
ESPERA_APOS_FALHA = timedelta(minutes=15)

_thread = None
_trava = threading.Lock()


def precisa_gerar(agora: datetime, horario: str, ativo: bool, configurado: bool,
                  ja_tem_ok_hoje: bool, ultima_falha: datetime | None) -> bool:
    """Decide se o resumo do dia deve ser gerado agora (função pura)."""
    if not ativo or not configurado or ja_tem_ok_hoje:
        return False
    local = agora.astimezone()
    h, m = (int(p) for p in horario.split(":"))
    if (local.hour, local.minute) < (h, m):
        return False
    if ultima_falha is not None and agora - ultima_falha < ESPERA_APOS_FALHA:
        return False
    return True


def tique(agora: datetime | None = None) -> None:
    """Lê o estado e gera o resumo se for a hora."""
    agora = agora or datetime.now().astimezone()
    # Antes do resumo, que pode levar minutos; uma falha aqui não impede o resumo.
    try:
        acoes.expirar_vencidas()
    except Exception as e:
        log_error("agendador", type(e).__name__, str(e))
    try:
        aviso_compromisso.atualizar(agora)
        aviso_compromisso.acompanhar(agora)
    except Exception as e:
        log_error("agendador", type(e).__name__, str(e))
    try:
        convites.checar_se_for_hora(agora)
    except Exception as e:
        log_error("agendador", type(e).__name__, str(e))
    ja_tem_ok_hoje = resumo_email.ultimo_ok_de(agora.astimezone().date().isoformat()) is not None
    if precisa_gerar(
        agora,
        config.get_setting("resumo_email_horario", "06:00"),
        config.get_setting("resumo_email_ativo", "false") == "true",
        gmail_imap.configurado(),
        ja_tem_ok_hoje,
        resumo_email.ultima_falha_em(),
    ):
        resumo_email.gerar()


def _loop() -> None:
    while True:
        try:
            tique()
        except Exception as e:
            try:
                log_error("agendador", type(e).__name__, str(e))
            except Exception:
                logger.exception("Falha ao registrar erro do agendador")
        time.sleep(INTERVALO_S)


def iniciar() -> None:
    """Inicia a thread do agendador (idempotente; desligada com ZANE_AGENDADOR=0)."""
    global _thread
    if os.environ.get("ZANE_AGENDADOR") == "0":
        return
    with _trava:
        if _thread is not None and _thread.is_alive():
            return
        _thread = threading.Thread(target=_loop, name="agendador", daemon=True)
        _thread.start()
