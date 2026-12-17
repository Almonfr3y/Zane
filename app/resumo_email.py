"""
Resumo dos e-mails novos da aba Principal do Gmail, feito pelo motor local (ou pelo Claude, só com o aceite de privacidade).

Cada e-mail é resumido numa chamada própria a `perguntar` do motor
de `motor_ia.adaptador_para_emails()` (o local escolhido; o Claude só com o
aceite de privacidade), sempre sem tools. O texto do e-mail vai
entre marcadores fixos e é tratado só como conteúdo. O resultado fica na
tabela `resumo_email`; nada daqui vai para a memória vetorial nem para o cache.
"""
import json
import logging
import threading
from datetime import datetime, timezone

from app import config, gmail_imap, motor_ia
from app.erros_motor import ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel
from app.database import get_connection
from app.i18n import t
from app.relogio import agora_utc

logger = logging.getLogger("zane.resumo_email")

_trava = threading.Lock()

_ERROS_GMAIL = (
    (gmail_imap.CredenciaisInvalidas, "gmail_erro_credenciais"),
    (gmail_imap.ImapDesligado, "gmail_erro_imap_desligado"),
    (gmail_imap.SemConexao, "gmail_erro_sem_conexao"),
)
_COLUNAS = ("id", "criado_em", "data_local", "status", "itens", "fora", "erro")


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS resumo_email (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,
                data_local TEXT NOT NULL,   -- 'YYYY-MM-DD' no fuso da máquina
                status TEXT NOT NULL,       -- 'ok' | 'erro'
                itens TEXT NOT NULL DEFAULT '[]',  -- JSON: [{remetente, assunto, data, resumo}]
                fora INTEGER NOT NULL DEFAULT 0,
                erro TEXT
            )
        """)
        conn.commit()


def _registro(linha) -> dict:
    r = {c: linha[c] for c in _COLUNAS}
    r["itens"] = json.loads(r["itens"] or "[]")
    return r


def _salvar(status: str, itens=None, fora: int = 0, erro: str = None) -> dict:
    init_table()
    criado_em = agora_utc().isoformat()
    data_local = datetime.now().astimezone().date().isoformat()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO resumo_email (criado_em, data_local, status, itens, fora, erro) VALUES (?, ?, ?, ?, ?, ?)",
            (criado_em, data_local, status, json.dumps(itens or [], ensure_ascii=False), fora, erro),
        )
        conn.commit()
        return _registro(conn.execute("SELECT * FROM resumo_email WHERE id = ?", (cur.lastrowid,)).fetchone())


def ultimo():
    init_table()
    with get_connection() as conn:
        linha = conn.execute("SELECT * FROM resumo_email ORDER BY id DESC LIMIT 1").fetchone()
    return _registro(linha) if linha else None


def ultimo_ok_de(data_local: str):
    init_table()
    with get_connection() as conn:
        linha = conn.execute(
            "SELECT * FROM resumo_email WHERE status = 'ok' AND data_local = ? ORDER BY id DESC LIMIT 1",
            (data_local,),
        ).fetchone()
    return _registro(linha) if linha else None


def ultima_falha_em():
    """Quando foi o último registro de erro (datetime com fuso UTC) ou None."""
    init_table()
    with get_connection() as conn:
        linha = conn.execute(
            "SELECT criado_em FROM resumo_email WHERE status = 'erro' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not linha:
        return None
    return datetime.fromisoformat(linha["criado_em"]).replace(tzinfo=timezone.utc)


def em_andamento() -> bool:
    return _trava.locked()


def _sem_marcadores(texto) -> str:
    """Troca os marcadores do prompt por versões visíveis, para o e-mail não fechar o bloco."""
    return str(texto or "").replace("<<<EMAIL", "[[EMAIL").replace("EMAIL>>>", "EMAIL]]")


def _prompt_do_email(email: dict) -> str:
    return (
        "<<<EMAIL\n"
        f"De: {_sem_marcadores(email.get('remetente'))}\n"
        f"Assunto: {_sem_marcadores(email.get('assunto'))}\n"
        f"Data: {_sem_marcadores(email.get('data'))}\n\n"
        f"{_sem_marcadores(email.get('corpo'))}\n"
        "EMAIL>>>"
    )


def _resumir(email: dict) -> str:
    """Resume um e-mail; falha do modelo que não seja fatal vira texto no item."""
    try:
        texto = motor_ia.adaptador_para_emails().perguntar(_prompt_do_email(email), t("resumo_email_system", usuario=config.get_setting("nome_usuario", "") or t("redator_o_usuario"))).strip()
    except (MotorIndisponivel, ModeloNaoBaixado, ChaveInvalida):
        raise  # fatais: os outros e-mails falhariam do mesmo jeito
    except ErroMotorIA:
        return t("resumo_email_item_falhou")
    return texto or t("resumo_email_item_falhou")


def _mensagem_de_erro(exc: Exception) -> str:
    for classe, chave in _ERROS_GMAIL:
        if isinstance(exc, classe):
            return t(chave)
    if isinstance(exc, (MotorIndisponivel, ModeloNaoBaixado, ChaveInvalida)):
        return motor_ia.mensagem_erro_motor(exc, motor_ia.motor_para_emails())
    if isinstance(exc, gmail_imap.ErroGmail):
        return t("resumo_email_erro_gmail")
    return t("resumo_email_erro_generico")


def _gerar_sem_trava() -> dict:
    try:
        if not gmail_imap.configurado():
            return _salvar("erro", erro=t("gmail_nao_configurado"))
        ultimo_uid = config.get_setting("_gmail_ultimo_uid")
        validade = config.get_setting("_gmail_uidvalidity")
        try:
            limite = int(config.get_setting("resumo_email_max", "20"))
        except (TypeError, ValueError):
            limite = 20
        busca = gmail_imap.buscar_novos(
            int(ultimo_uid) if ultimo_uid else None,
            int(validade) if validade else None,
            limite,
        )
        itens = [
            {"remetente": e["remetente"], "assunto": e["assunto"], "data": e["data"], "resumo": _resumir(e)}
            for e in busca["emails"]
        ]
        registro = _salvar("ok", itens=itens, fora=busca["fora"])
        # Só depois do registro ok salvo: sem isso, uma falha perderia e-mails.
        if busca["ultimo_uid"] is not None:
            config._gravar("_gmail_ultimo_uid", busca["ultimo_uid"])
        config._gravar("_gmail_uidvalidity", busca["uidvalidity"])
        return registro
    except Exception as exc:  # nunca levanta: falha vira registro de erro
        if not isinstance(exc, (gmail_imap.ErroGmail, ErroMotorIA)):
            logger.exception("Falha inesperada ao gerar o resumo dos e-mails")
        return _salvar("erro", erro=_mensagem_de_erro(exc))


def gerar() -> dict:
    """Gera e salva o resumo. Se já há outro em andamento, devolve o último sem criar registro."""
    if not _trava.acquire(blocking=False):
        return ultimo()
    try:
        return _gerar_sem_trava()
    finally:
        _trava.release()


def formatar(registro: dict) -> str:
    """Texto do resumo para o chat."""
    if registro["status"] == "erro":
        return registro["erro"] or t("resumo_email_erro_generico")
    if not registro["itens"]:
        return t("resumo_email_nada_novo")
    blocos = [t("resumo_email_cabecalho", n=len(registro["itens"]))]
    for n, i in enumerate(registro["itens"], start=1):
        linhas = [f"{n}. {(i.get('assunto') or '').strip() or t('resumo_email_sem_assunto')}"]
        if (i.get("remetente") or "").strip():
            linhas.append("   " + t("resumo_email_de", remetente=i["remetente"].strip()))
        linhas += ["   " + l.strip() for l in str(i.get("resumo") or "").strip().splitlines() if l.strip()]
        blocos.append("\n".join(linhas))
    if registro["fora"] > 0:
        blocos.append(t("resumo_email_fora", n=registro["fora"]))
    return "\n\n".join(blocos)
