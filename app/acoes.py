"""
Ações pendentes: uma proposta (evento ou e-mail) só é executada depois da
confirmação explícita. Cada proposta vale uma vez só; a de evento expira em 10
minutos e a de e-mail, que a pessoa pode editar, em 1 hora. O texto do e-mail
é apagado daqui assim que a proposta é resolvida.
"""
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from app import aviso_compromisso, ferramentas, gmail_smtp, google_agenda, pc_instalar, redator_email, registro_treino, relogio
from app.database import get_connection, log_error
from app.i18n import t

logger = logging.getLogger("zane.acoes")

VALIDADE = timedelta(minutes=10)
VALIDADE_EMAIL = timedelta(hours=1)

# Vai em todo UPDATE que encerra uma proposta.
_APAGA_EMAIL = "argumentos = CASE WHEN tipo = 'enviar_email' THEN '{}' ELSE argumentos END"

_ERROS_ENVIO = (
    (gmail_smtp.CredenciaisInvalidas, "gmail_erro_credenciais"),
    (gmail_smtp.SemConexao, "gmail_erro_sem_conexao"),
    (gmail_smtp.DestinatarioRecusado, "email_destinatario_recusado"),
)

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


def propor(conversation_id: str, dados: dict, descricao: str, registro_id: int, tipo: str = "criar_evento") -> dict:
    """Guarda a proposta. Propostas pendentes anteriores da mesma conversa ficam
    'substituida' (na mesma transação), para só a mais recente poder ser confirmada."""
    init_table()
    registro_treino.init_table()
    agora = relogio.agora_utc()
    acao_id = uuid.uuid4().hex
    expira = _epoch(agora + (VALIDADE_EMAIL if tipo == "enviar_email" else VALIDADE))
    with get_connection() as conn:
        antigas = conn.execute(
            "SELECT id, registro_id FROM acoes_pendentes WHERE conversation_id = ? AND status = 'pendente' "
            "AND expira_em > ?",
            (conversation_id, _epoch(agora)),
        ).fetchall()
        for antiga in antigas:
            cur = conn.execute(
                f"UPDATE acoes_pendentes SET status = 'substituida', {_APAGA_EMAIL} WHERE id = ? AND status = 'pendente'",
                (antiga["id"],))
            if cur.rowcount == 1:
                _desfecho_na_transacao(conn, antiga["registro_id"], "substituido")
        conn.execute(
            "INSERT INTO acoes_pendentes (id, conversation_id, tipo, argumentos, descricao, status, "
            "criada_em, expira_em, registro_id) VALUES (?, ?, ?, ?, ?, 'pendente', ?, ?, ?)",
            (acao_id, conversation_id, tipo, _para_json(dados), descricao, agora.isoformat(), expira, registro_id),
        )
        conn.commit()
    acao = {"id": acao_id, "tipo": tipo, "descricao": descricao, "expira_em": _iso(expira)}
    if tipo == "enviar_email":
        acao["email"] = dados  # o painel mostra o texto inteiro para conferir e editar
    return acao


def pendente_mais_recente(conversation_id: str) -> dict | None:
    init_table()
    with get_connection() as conn:
        linha = conn.execute(
            "SELECT id, tipo, descricao, expira_em FROM acoes_pendentes WHERE conversation_id = ? "
            "AND status = 'pendente' AND expira_em > ? ORDER BY criada_em DESC, rowid DESC LIMIT 1",
            (conversation_id, _agora()),
        ).fetchone()
    if not linha:
        return None
    return {"id": linha["id"], "tipo": linha["tipo"], "descricao": linha["descricao"], "expira_em": _iso(linha["expira_em"])}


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
        conn.execute(f"UPDATE acoes_pendentes SET status = ?, {_APAGA_EMAIL} WHERE id = ?", (status, acao_id))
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
                f"UPDATE acoes_pendentes SET status = 'expirada', {_APAGA_EMAIL} WHERE id = ? AND status = 'pendente'", (acao_id,))
            conn.commit()
        if cur.rowcount == 1:
            _desfecho(atual["registro_id"], "expirado")
        return _resposta("expirada", _chave_por_tipo(linha["tipo"], "expirada"))
    if atual["status"] == "expirada":
        return _resposta("expirada", _chave_por_tipo(linha["tipo"], "expirada"))
    return _resposta("ja_resolvida", "acao_ja_resolvida")


def _chave_por_tipo(tipo: str, situacao: str) -> str:
    return {"enviar_email": "email", "desmarcar_evento": "desmarcar", "remarcar_evento": "remarcar",
            "instalar_app": "instalar"}.get(tipo, "acao") + "_" + situacao


def _falha_no_envio(acao_id: str, linha, erro: Exception) -> dict:
    if isinstance(erro, gmail_smtp.ErroEnvio):
        # Com certeza não saiu: a proposta volta a valer e a pessoa pode clicar de novo.
        with get_connection() as conn:
            conn.execute("UPDATE acoes_pendentes SET status = 'pendente', expira_em = ? "
                         "WHERE id = ? AND status = 'confirmada'",
                         (_agora() + VALIDADE_EMAIL.total_seconds(), acao_id))
            conn.commit()
        chave = next((c for exc, c in _ERROS_ENVIO if isinstance(erro, exc)), "email_falhou")
        return {**_resposta("falhou", chave), "pode_tentar": True}
    # Pode ter saído: não deixa reenviar pelo mesmo cartão, para não mandar duas vezes.
    _marcar(acao_id, "falhou")
    _desfecho(linha["registro_id"], "falhou")
    if not isinstance(erro, gmail_smtp.EnvioIncerto):
        log_error("acoes", type(erro).__name__, "falha inesperada no envio de e-mail")
    return _resposta("falhou", "email_envio_incerto")


def _confirmar_email(acao_id: str, linha, editado: dict | None) -> dict:
    """Envia o texto que está no cartão (`editado`) ou, sem ele, o rascunho original."""
    if linha["status"] != "pendente":
        return _sem_ganho(acao_id, linha)
    email, motivo = ferramentas.validar_email(editado or json.loads(linha["argumentos"]))
    if email is None:
        return {**_resposta("invalida", motivo), "pode_tentar": True}
    lacuna = ferramentas.lacuna_em(email["assunto"] + "\n" + email["corpo"])
    if lacuna:
        return {**_resposta("invalida", "email_com_lacuna", lacuna=lacuna), "pode_tentar": True}
    _, ganhou = _resolver(acao_id, "confirmada")
    if not ganhou:
        return _sem_ganho(acao_id, linha)
    try:
        gmail_smtp.enviar(email)
    except Exception as e:
        return _falha_no_envio(acao_id, linha, e)
    _marcar(acao_id, "confirmada")
    redator_email.lembrar(linha["conversation_id"], email)  # a versão editada, para "envie este texto para…"
    _desfecho(linha["registro_id"], "confirmado")
    return _resposta("confirmada", "email_enviado", para=email["para"])


def _confirmar_instalacao(acao_id: str, linha) -> dict:
    """Começa a instalar em segundo plano; o painel acompanha por pc_instalar.andamento()."""
    pacote = json.loads(linha["argumentos"])

    def ao_terminar(deu_certo: bool) -> None:
        if not deu_certo:
            _marcar(acao_id, "falhou")
        _desfecho(linha["registro_id"], "confirmado" if deu_certo else "falhou")

    if not pc_instalar.iniciar(acao_id, pacote, ao_terminar):
        with get_connection() as conn:  # nada começou: a proposta volta a valer
            conn.execute("UPDATE acoes_pendentes SET status = 'pendente', expira_em = ? WHERE id = ?",
                         (_agora() + VALIDADE.total_seconds(), acao_id))
            conn.commit()
        return {**_resposta("falhou", "pc_instalacao_ocupada"), "pode_tentar": True}
    return _resposta("instalando", "pc_instalando", nome=pacote["nome"])


def confirmar(acao_id: str, email: dict | None = None) -> dict:
    init_table()
    linha = _ler(acao_id)
    if linha is not None and linha["tipo"] == "enviar_email":
        return _confirmar_email(acao_id, linha, email)
    linha, ganhou = _resolver(acao_id, "confirmada")
    if linha is None:
        return _resposta("nao_encontrada", "acao_nao_encontrada")
    if not ganhou:
        return _sem_ganho(acao_id, linha)
    if linha["tipo"] == "instalar_app":
        return _confirmar_instalacao(acao_id, linha)
    try:
        if linha["tipo"] == "desmarcar_evento":
            resultado = google_agenda.apagar_evento(json.loads(linha["argumentos"])["id"])
        elif linha["tipo"] == "remarcar_evento":
            evento = _de_json(linha["argumentos"])
            resultado = google_agenda.mover_evento(evento["id"], evento)
        else:
            resultado = google_agenda.criar_evento(_de_json(linha["argumentos"]))
    except Exception as e:
        _marcar(acao_id, "falhou")
        _desfecho(linha["registro_id"], "falhou")
        chave = next((c for exc, c in _ERROS_AGENDA if isinstance(e, exc)), None)
        if chave is None:
            if not isinstance(e, google_agenda.ErroAgenda):
                log_error("acoes", type(e).__name__, str(e))
            chave = _chave_por_tipo(linha["tipo"], "falhou")
        return _resposta("falhou", chave)
    _desfecho(linha["registro_id"], "confirmado")
    aviso_compromisso.esquecer()
    if linha["tipo"] in ("desmarcar_evento", "remarcar_evento"):
        return _resposta("confirmada", _chave_por_tipo(linha["tipo"], "confirmada"), descricao=linha["descricao"])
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
    if linha["tipo"] == "enviar_email":
        _marcar(acao_id, "cancelada")  # apaga o texto
        redator_email.esquecer(linha["conversation_id"])
    return _resposta("cancelada", _chave_por_tipo(linha["tipo"], "cancelada"))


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
                f"UPDATE acoes_pendentes SET status = 'expirada', {_APAGA_EMAIL} WHERE id = ? AND status = 'pendente'", (l["id"],))
            if cur.rowcount == 1:
                expiradas.append(l["registro_id"])
                _desfecho_na_transacao(conn, l["registro_id"], "expirado")
        conn.commit()
    return len(expiradas)
