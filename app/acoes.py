"""
Ações pendentes: uma proposta de evento só vira evento depois da confirmação
explícita. Cada proposta vale uma vez só e expira em 10 minutos.
"""
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from app import google_agenda, registro_treino, relogio
from app.database import get_connection, log_error
from app.i18n import t

logger = logging.getLogger("zane.acoes")

VALIDADE = timedelta(minutes=10)

_ERROS_AGENDA = (
    (google_agenda.NaoConectado, "agenda_nao_conectada"),
    (google_agenda.TokenRevogado, "agenda_token_revogado"),
    (google_agenda.SemConexao, "agenda_sem_conexao"),
)


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS acoes_pendentes (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                tipo TEXT NOT NULL,
                argumentos TEXT NOT NULL,   -- JSON
                descricao TEXT NOT NULL,
                status TEXT NOT NULL,       -- pendente|confirmada|cancelada|expirada|falhou|substituida
                criada_em TEXT NOT NULL,
                expira_em REAL NOT NULL,    -- epoch UTC em segundos (comparável em SQL)
                registro_id INTEGER
            )
        """)
        conn.commit()


def _epoch(dt: datetime) -> float:
    """`dt` ingênuo é UTC (padrão do relogio)."""
    return dt.replace(tzinfo=timezone.utc).timestamp()


def _agora() -> float:
    return _epoch(relogio.agora_utc())


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _para_json(evento: dict) -> str:
    return json.dumps({k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in evento.items()},
                      ensure_ascii=False)


def _de_json(texto: str) -> dict:
    evento = json.loads(texto)
    for campo in ("inicio", "fim"):
        evento[campo] = datetime.fromisoformat(evento[campo])
    return evento


def _desfecho_na_transacao(conn, registro_id, desfecho: str) -> None:
    """Atualiza o registro de treino na mesma conexão/transação da ação."""
    if registro_id is not None:
        conn.execute("UPDATE registro_treino SET desfecho = ? WHERE id = ?", (desfecho, registro_id))


def propor(conversation_id: str, evento: dict, descricao: str, registro_id: int) -> dict:
    """Guarda a proposta. Propostas pendentes anteriores da mesma conversa ficam
    'substituida' (na mesma transação), para só a mais recente poder ser confirmada."""
    init_table()
    registro_treino.init_table()
    agora = relogio.agora_utc()
    acao_id = uuid.uuid4().hex
    expira = _epoch(agora + VALIDADE)
    with get_connection() as conn:
        antigas = conn.execute(
            "SELECT id, registro_id FROM acoes_pendentes WHERE conversation_id = ? AND status = 'pendente' "
            "AND expira_em > ?",
            (conversation_id, _epoch(agora)),
        ).fetchall()
        for antiga in antigas:
            cur = conn.execute(
                "UPDATE acoes_pendentes SET status = 'substituida' WHERE id = ? AND status = 'pendente'",
                (antiga["id"],))
            if cur.rowcount == 1:
                _desfecho_na_transacao(conn, antiga["registro_id"], "substituido")
        conn.execute(
            "INSERT INTO acoes_pendentes (id, conversation_id, tipo, argumentos, descricao, status, "
            "criada_em, expira_em, registro_id) VALUES (?, ?, 'criar_evento', ?, ?, 'pendente', ?, ?, ?)",
            (acao_id, conversation_id, _para_json(evento), descricao, agora.isoformat(), expira, registro_id),
        )
        conn.commit()
    return {"id": acao_id, "descricao": descricao, "expira_em": _iso(expira)}


def pendente_mais_recente(conversation_id: str) -> dict | None:
    init_table()
    with get_connection() as conn:
        linha = conn.execute(
            "SELECT id, descricao, expira_em FROM acoes_pendentes WHERE conversation_id = ? "
            "AND status = 'pendente' AND expira_em > ? ORDER BY criada_em DESC, rowid DESC LIMIT 1",
            (conversation_id, _agora()),
        ).fetchone()
    if not linha:
        return None
    return {"id": linha["id"], "descricao": linha["descricao"], "expira_em": _iso(linha["expira_em"])}


def _desfecho(registro_id, desfecho: str) -> None:
    if registro_id is None:
        return
    try:
        registro_treino.atualizar_desfecho(registro_id, desfecho)
    except Exception as e:
        log_error("acoes", type(e).__name__, str(e))


def _ler(acao_id: str):
    with get_connection() as conn:
        return conn.execute("SELECT * FROM acoes_pendentes WHERE id = ?", (acao_id,)).fetchone()


def _marcar(acao_id: str, status: str) -> None:
    with get_connection() as conn:
        conn.execute("UPDATE acoes_pendentes SET status = ? WHERE id = ?", (status, acao_id))
        conn.commit()


def _resposta(status: str, chave: str, **kw) -> dict:
    return {"status": status, "response": t(chave, **kw)}


def _resolver(acao_id: str, novo_status: str):
    """UPDATE condicional (uso único). Devolve (linha, ganhou)."""
    init_table()
    linha = _ler(acao_id)
    if linha is None:
        return None, False
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE acoes_pendentes SET status = ? WHERE id = ? AND status = 'pendente' AND expira_em > ?",
            (novo_status, acao_id, _agora()),
        )
        conn.commit()
        return linha, cur.rowcount == 1


def _sem_ganho(acao_id: str, linha) -> dict:
    """A ação não estava pendente e válida: expirada (ainda 'pendente') ou já resolvida."""
    atual = _ler(acao_id)
    if atual["status"] == "pendente":  # vencida e ainda não marcada
        with get_connection() as conn:
            cur = conn.execute(
                "UPDATE acoes_pendentes SET status = 'expirada' WHERE id = ? AND status = 'pendente'", (acao_id,))
            conn.commit()
        if cur.rowcount == 1:
            _desfecho(atual["registro_id"], "expirado")
        return _resposta("expirada", "acao_expirada")
    if atual["status"] == "expirada":
        return _resposta("expirada", "acao_expirada")
    return _resposta("ja_resolvida", "acao_ja_resolvida")


def confirmar(acao_id: str) -> dict:
    linha, ganhou = _resolver(acao_id, "confirmada")
    if linha is None:
        return _resposta("nao_encontrada", "acao_nao_encontrada")
    if not ganhou:
        return _sem_ganho(acao_id, linha)
    try:
        resultado = google_agenda.criar_evento(_de_json(linha["argumentos"]))
    except Exception as e:
        _marcar(acao_id, "falhou")
        _desfecho(linha["registro_id"], "falhou")
        chave = next((c for exc, c in _ERROS_AGENDA if isinstance(e, exc)), None)
        if chave is None:
            if not isinstance(e, google_agenda.ErroAgenda):
                log_error("acoes", type(e).__name__, str(e))
            chave = "acao_falhou"
        return _resposta("falhou", chave)
    _desfecho(linha["registro_id"], "confirmado")
    link = (resultado or {}).get("link")
    if link:
        return _resposta("confirmada", "acao_confirmada_link", descricao=linha["descricao"], link=link)
    return _resposta("confirmada", "acao_confirmada", descricao=linha["descricao"])


def cancelar(acao_id: str) -> dict:
    linha, ganhou = _resolver(acao_id, "cancelada")
    if linha is None:
        return _resposta("nao_encontrada", "acao_nao_encontrada")
    if not ganhou:
        return _sem_ganho(acao_id, linha)
    _desfecho(linha["registro_id"], "cancelado")
    return _resposta("cancelada", "acao_cancelada")


def expirar_vencidas() -> int:
    init_table()
    registro_treino.init_table()
    expiradas = []
    with get_connection() as conn:
        linhas = conn.execute(
            "SELECT id, registro_id FROM acoes_pendentes WHERE status = 'pendente' AND expira_em <= ?",
            (_agora(),),
        ).fetchall()
        for l in linhas:
            cur = conn.execute(
                "UPDATE acoes_pendentes SET status = 'expirada' WHERE id = ? AND status = 'pendente'", (l["id"],))
            if cur.rowcount == 1:
                expiradas.append(l["registro_id"])
                _desfecho_na_transacao(conn, l["registro_id"], "expirado")
        conn.commit()
    return len(expiradas)
