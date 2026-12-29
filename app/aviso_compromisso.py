"""
Avisa minutos antes de um compromisso da agenda. Tudo por código.

O agendador relê a agenda em segundo plano; o app desktop pergunta a cada 15 s
e só vê a cópia em memória, sem esperar a internet. Os títulos nunca vão para o
banco: lá fica só o que já foi avisado (identificador e horário do evento).
"""
from datetime import datetime, timedelta

from app import config, ferramentas, google_agenda, lembretes, remarcar_evento
from app.database import get_connection
from app.i18n import locale_atual, t

RELER_A_CADA = timedelta(minutes=5)
CONFERIR_DE_NOVO = timedelta(seconds=50)  # perto da hora, para não avisar do que foi cancelado agora
GUARDAR = timedelta(days=7)

_eventos: list[dict] = []
_tentou_em: datetime | None = None
_acompanhou_em: datetime | None = None


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS avisos_compromisso (
                evento_id TEXT NOT NULL,
                inicio REAL NOT NULL,           -- epoch UTC: remarcado, avisa de novo
                PRIMARY KEY (evento_id, inicio)
            )
        """)
        conn.commit()


def antecedencia() -> timedelta:
    try:
        return timedelta(minutes=int(config.get_setting("aviso_compromisso_min", "10")))
    except ValueError:
        return timedelta(minutes=10)


def esquecer() -> None:
    """A agenda mudou: relê na próxima volta do agendador."""
    global _tentou_em, _acompanhou_em
    _tentou_em = _acompanhou_em = None


def acompanhar(agora: datetime) -> None:
    """Leva os lembretes "antes do compromisso" para o horário novo, se ele mudou."""
    global _acompanhou_em
    if _acompanhou_em is not None and timedelta(0) <= agora - _acompanhou_em < RELER_A_CADA or not google_agenda.conectado():
        return
    _acompanhou_em = agora
    try:
        lembretes.acompanhar_agenda(agora)
    except google_agenda.ErroAgenda:
        pass  # sem internet, vale o horário que já estava guardado


def atualizar(agora: datetime) -> None:
    global _eventos, _tentou_em
    if not antecedencia() or not google_agenda.conectado():
        _eventos = []
        return
    perto = any(timedelta(0) <= e["inicio"] - agora <= antecedencia() + timedelta(minutes=2) for e in _eventos)
    espera = CONFERIR_DE_NOVO if perto else RELER_A_CADA
    if _tentou_em is not None and timedelta(0) <= agora - _tentou_em < espera:
        return
    _tentou_em = agora
    try:
        _eventos = [e for e in google_agenda.listar_eventos(agora, dias=1) if not e["dia_inteiro"] and not e.get("recusado")]
    except google_agenda.ErroAgenda:
        pass  # sem internet, vale a última leitura


def _publico(e: dict) -> dict:
    texto = f"{e['titulo'] or t('agenda_sem_titulo')}, {t('lembrete_as')} {ferramentas.hora(e['inicio'], locale_atual())}"
    outros = [o["titulo"] or t("agenda_sem_titulo") for o in remarcar_evento.conflitos(e, _eventos)]
    if outros:
        texto += "\n" + t("aviso_mesmo_horario", outros=", ".join(outros[:3]))
    return {"id": e["id"], "inicio": e["inicio"].isoformat(), "texto": texto}


def para_avisar(agora: datetime) -> list[dict]:
    """Os que começam dentro da antecedência e ainda não foram avisados."""
    perto = [e for e in _eventos if timedelta(0) < e["inicio"] - agora <= antecedencia()]
    if not perto:
        return []
    init_table()
    with get_connection() as conn:
        avisados = {(l["evento_id"], l["inicio"]) for l in conn.execute("SELECT * FROM avisos_compromisso")}
    return [{**_publico(e), "minutos": max(1, round((e["inicio"] - agora).total_seconds() / 60))}
            for e in perto if (e["id"], e["inicio"].timestamp()) not in avisados]


def marcar_avisado(evento_id: str, inicio: str) -> bool:
    try:
        epoch = datetime.fromisoformat(inicio).timestamp()
    except ValueError:
        return False
    init_table()
    with get_connection() as conn:
        conn.execute("DELETE FROM avisos_compromisso WHERE inicio < ?", (epoch - GUARDAR.total_seconds(),))
        cur = conn.execute("INSERT OR IGNORE INTO avisos_compromisso VALUES (?, ?)", (evento_id, epoch))
        conn.commit()
        return cur.rowcount == 1
