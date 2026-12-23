"""
Põe na agenda, sem pedir confirmação, as reuniões para que a pessoa foi
convidada por e-mail.

O convite formal (.ics) é lido por código. No texto, dia e hora também saem do
código; do modelo só se aproveitam "é um convite?" e o título, então um e-mail
não consegue dar outra ordem ao Zane. O corpo do e-mail não é gravado.
"""
import logging
import threading
from datetime import datetime, time, timedelta, timezone

from app import (busca_evento, config, convite_ics, convite_texto, ferramentas, gmail_imap, google_agenda, i18n,
                 motor_ia)
from app.database import get_connection, log_error
from app.erros_motor import ChaveInvalida, ErroMotorIA, ModeloNaoBaixado, MotorIndisponivel
from app.i18n import t
from app.relogio import agora_utc

logger = logging.getLogger("zane.convites")

MAX_POR_DIA = 10
MAX_TENTATIVAS = 3
DIAS_NO_PAINEL = 14
OPCOES = {"temperature": 0, "num_predict": 80, "num_ctx": 8192}
ESQUEMA = {"type": "object", "properties": {"convite": {"type": "boolean"}, "titulo": {"type": "string"}},
           "required": ["convite", "titulo"]}

# Falhas de fora (internet, Ollama parado): não contam como tentativa, o e-mail espera.
_ESPERAR = (gmail_imap.ErroGmail, google_agenda.SemConexao, google_agenda.NaoConectado, google_agenda.TokenRevogado,
            MotorIndisponivel, ModeloNaoBaixado, ChaveInvalida)
_COLUNAS = ("id", "criado_em", "atualizado_em", "message_id", "ical_uid", "sequencia", "remetente", "assunto", "titulo",
            "inicio", "fim", "dia_inteiro", "evento_id", "situacao", "motivo")

_trava = threading.Lock()
_ultima_checagem: datetime | None = None


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS convites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                criado_em TEXT NOT NULL,        -- UTC
                atualizado_em TEXT NOT NULL,    -- UTC; muda quando o evento é remarcado ou cancelado
                message_id TEXT NOT NULL DEFAULT '',
                ical_uid TEXT NOT NULL DEFAULT '',
                sequencia INTEGER NOT NULL DEFAULT 0,
                remetente TEXT NOT NULL DEFAULT '',
                assunto TEXT NOT NULL DEFAULT '',
                titulo TEXT NOT NULL DEFAULT '',
                inicio TEXT, fim TEXT,          -- ISO com fuso
                dia_inteiro INTEGER NOT NULL DEFAULT 0,
                evento_id TEXT,
                situacao TEXT NOT NULL,         -- adicionado|nao_adicionado|remarcado|cancelado|desfeito
                motivo TEXT                     -- chave i18n, quando não foi adicionado
            )
        """)
        conn.commit()


def _buscar(campo: str, valor) -> dict | None:
    if not valor:
        return None
    with get_connection() as conn:
        linha = conn.execute(f"SELECT * FROM convites WHERE {campo} = ? ORDER BY id DESC LIMIT 1", (valor,)).fetchone()
    return dict(linha) if linha else None


def _gravar(email: dict, situacao: str, evento: dict | None = None, evento_id: str | None = None,
            motivo: str | None = None, ical_uid: str = "", sequencia: int = 0) -> None:
    agora = agora_utc().isoformat()
    evento = evento or {}
    datas = [evento[c].isoformat() if evento.get(c) else None for c in ("inicio", "fim")]
    with get_connection() as conn:
        conn.execute(
            f"INSERT INTO convites ({', '.join(_COLUNAS[1:])}) VALUES ({', '.join('?' * (len(_COLUNAS) - 1))})",
            (agora, agora, email.get("message_id") or "", ical_uid, sequencia, email["remetente"], email["assunto"],
             evento.get("titulo") or email["assunto"], *datas, int(bool(evento.get("dia_inteiro"))), evento_id,
             situacao, motivo))
        conn.commit()


def _atualizar(convite_id: int, situacao: str, evento: dict | None = None, sequencia: int | None = None) -> None:
    campos = {"situacao": situacao, "atualizado_em": agora_utc().isoformat()}
    if evento:
        campos |= {"titulo": evento["titulo"], "inicio": evento["inicio"].isoformat(), "fim": evento["fim"].isoformat(),
                   "dia_inteiro": int(evento["dia_inteiro"])}
    if sequencia is not None:
        campos["sequencia"] = sequencia
    with get_connection() as conn:
        conn.execute(f"UPDATE convites SET {', '.join(f'{c} = ?' for c in campos)} WHERE id = ?",
                     (*campos.values(), convite_id))
        conn.commit()


def _passou_do_limite(agora: datetime) -> bool:
    meia_noite = datetime.combine(agora.date(), time.min, agora.tzinfo).astimezone(timezone.utc).replace(tzinfo=None)
    with get_connection() as conn:
        n = conn.execute("SELECT COUNT(*) FROM convites WHERE evento_id IS NOT NULL AND criado_em >= ?",
                         (meia_noite.isoformat(),)).fetchone()[0]
    return n >= MAX_POR_DIA


def _com_origem(evento: dict, email: dict) -> dict:
    origem = t("convite_origem", remetente=email["remetente"], assunto=email["assunto"])
    return {**evento, "titulo": (evento["titulo"] or email["assunto"] or t("agenda_sem_titulo"))[:ferramentas.MAX_TITULO],
            "descricao": "\n\n".join(p for p in (origem, evento.get("descricao")) if p)}


# ---------- convite formal ----------

def _formal(email: dict, agora: datetime) -> None:
    convite = convite_ics.ler(email["ics"], agora.tzinfo)
    if convite is None:
        # Respostas ("Fulano aceitou") não interessam; um convite que não deu para ler, sim.
        if "METHOD:REQUEST" in email["ics"].upper():
            _gravar(email, "nao_adicionado", motivo="convite_ilegivel")
        return
    uid, sequencia = convite["uid"], convite["sequencia"]
    nosso = _buscar("ical_uid", uid)
    if nosso and nosso["situacao"] in ("adicionado", "remarcado"):
        if sequencia < nosso["sequencia"]:
            return
        if convite["metodo"] == "CANCEL":
            google_agenda.apagar_evento(nosso["evento_id"])
            _atualizar(nosso["id"], "cancelado", sequencia=sequencia)
        elif (convite["inicio"], convite["fim"]) != tuple(datetime.fromisoformat(nosso[c]) for c in ("inicio", "fim")):
            evento = _com_origem(convite, email)
            google_agenda.alterar_evento(nosso["evento_id"], evento)
            _atualizar(nosso["id"], "remarcado", evento, sequencia)
        return
    if nosso or convite["metodo"] == "CANCEL":
        return
    if not convite["repeticao"] and convite["fim"] <= agora:
        return
    if convite["inicio"] > agora + timedelta(days=ferramentas.MAX_DIAS_A_FRENTE) or google_agenda.existe_ical(uid):
        return
    evento = _com_origem(convite, email)
    if _passou_do_limite(agora):
        _gravar(email, "nao_adicionado", evento, motivo="convite_limite", ical_uid=uid, sequencia=sequencia)
        return
    criado = google_agenda.importar_evento(evento, uid)
    _gravar(email, "adicionado", evento, criado["id"], ical_uid=uid, sequencia=sequencia)


# ---------- convite no texto ----------

def _sem_marcadores(texto: str) -> str:
    return texto.replace("<<<EMAIL", "[[EMAIL").replace("EMAIL>>>", "EMAIL]]")


def perguntar_ao_modelo(email: dict, texto: str) -> tuple[bool, str]:
    """(é um convite para a pessoa?, título sugerido)."""
    usuario = config.get_setting("nome_usuario", "") or t("redator_o_usuario")
    prompt = _sem_marcadores(f"De: {email['remetente']}\nAssunto: {email['assunto']}\n\n{texto}")
    dados = motor_ia.adaptador_para_emails().perguntar_json(
        f"<<<EMAIL\n{prompt}\nEMAIL>>>", t("convite_system", usuario=usuario), ESQUEMA, OPCOES)
    return dados.get("convite") is True, convite_texto.titulo(dados.get("titulo"), email["assunto"], texto)


def _ja_esta_na_agenda(evento: dict) -> bool:
    nome = busca_evento.palavras(evento["titulo"])
    return any(e["inicio"] == evento["inicio"] and nome & busca_evento.palavras(e["titulo"])
               for e in google_agenda.listar_eventos(evento["inicio"], dias=1))


def _enviado_em(email: dict, agora: datetime) -> datetime:
    try:
        enviado = datetime.fromisoformat(email["data"])
        enviado = enviado.astimezone(agora.tzinfo) if enviado.tzinfo else enviado.replace(tzinfo=agora.tzinfo)
    except ValueError:
        return agora
    return min(enviado, agora)


def _do_texto(email: dict, agora: datetime) -> None:
    if email["lista"] or not email["principal"] or not email["autenticado"]:
        return
    corpo = convite_texto.sem_citacao(email["corpo"])
    texto = f"{email['assunto']}\n{corpo}"
    if not convite_texto.parece_convite(texto):
        return
    inicio, fim, motivo = convite_texto.quando(texto, _enviado_em(email, agora), i18n.locale_atual() == "en")
    if motivo == convite_texto.SEM_DIA and not convite_texto.tem_hora(texto):
        return  # "vamos marcar uma reunião?": não há nada a adicionar
    if inicio and not agora < inicio <= agora + timedelta(days=ferramentas.MAX_DIAS_A_FRENTE):
        return
    convidado, titulo = perguntar_ao_modelo(email, corpo)
    if not convidado:
        return
    if motivo:
        _gravar(email, "nao_adicionado", {"titulo": titulo}, motivo=motivo)
        return
    evento = _com_origem({"titulo": titulo, "inicio": inicio, "fim": fim}, email)
    if _ja_esta_na_agenda(evento):
        return
    if _passou_do_limite(agora):
        _gravar(email, "nao_adicionado", evento, motivo="convite_limite")
        return
    criado = google_agenda.criar_evento(evento)
    _gravar(email, "adicionado", evento, criado["id"])


# ---------- checagem ----------

def _processar(email: dict, agora: datetime) -> None:
    if _buscar("message_id", email.get("message_id")):
        return  # já visto numa checagem que caiu no meio
    if email["ics"]:
        # Se o Gmail diz que o remetente é falso, nem o convite formal entra.
        if email["autenticado"] is not False:
            _formal(email, agora)
    else:
        _do_texto(email, agora)


def _inteiro(chave: str) -> int | None:
    valor = config.get_setting(chave)
    return int(valor) if valor and valor.isdigit() else None


def checar(agora: datetime | None = None) -> int:
    """Lê os e-mails novos e trata os convites. Devolve quantos e-mails leu.

    O marcador só passa de um e-mail depois que ele foi tratado: se a internet
    cai no meio, os que faltam ficam para a próxima.
    """
    if not _trava.acquire(blocking=False):
        return 0
    try:
        agora = agora or datetime.now().astimezone()
        init_table()
        busca = gmail_imap.buscar_para_convites(_inteiro("_convites_ultimo_uid"), _inteiro("_convites_uidvalidity"))
        config._gravar("_convites_uidvalidity", busca["uidvalidity"])
        for n, email in enumerate(busca["emails"]):
            try:
                _processar(email, agora)
            except _ESPERAR:
                raise
            except Exception as e:
                falhas = (_inteiro("_convites_falhas") or 0) + 1
                log_error("convites", type(e).__name__, "falha ao tratar um e-mail")
                if falhas < MAX_TENTATIVAS:
                    config._gravar("_convites_falhas", falhas)
                    return n
                _gravar(email, "nao_adicionado", motivo="convite_falhou")
            config._gravar("_convites_falhas", 0)
            config._gravar("_convites_ultimo_uid", email["uid"])
        config._gravar("_convites_ultimo_uid", busca["ultimo_uid"])
        return len(busca["emails"])
    finally:
        _trava.release()


def checar_se_for_hora(agora: datetime) -> None:
    """Chamada pelo agendador a cada minuto."""
    global _ultima_checagem
    if (config.get_setting("convites_automaticos", "false") != "true" or not gmail_imap.configurado()
            or not google_agenda.conectado()):
        return
    intervalo = timedelta(minutes=_inteiro("convites_intervalo_min") or 15)
    if _ultima_checagem is not None and timedelta(0) <= agora - _ultima_checagem < intervalo:
        return
    _ultima_checagem = agora
    try:
        checar(agora)
    except (gmail_imap.ErroGmail, google_agenda.ErroAgenda, ErroMotorIA) as e:
        logger.info(f"Convites: fica para a próxima checagem ({type(e).__name__}).")


# ---------- painel ----------

def _para_o_painel(linha: dict) -> dict:
    quando = None
    if linha["inicio"]:
        evento = {"titulo": linha["titulo"], "dia_inteiro": linha["dia_inteiro"],
                  **{c: datetime.fromisoformat(linha[c]).astimezone() for c in ("inicio", "fim")}}
        if linha["dia_inteiro"]:  # a data não muda com o fuso
            evento |= {c: datetime.fromisoformat(linha[c]) for c in ("inicio", "fim")}
        quando = ferramentas.descrever_evento(evento, i18n.locale_atual())
    return {**{c: linha[c] for c in ("id", "atualizado_em", "remetente", "assunto", "titulo", "situacao")},
            "descricao": quando or linha["titulo"] or t("agenda_sem_titulo"),
            "motivo": t(linha["motivo"]) if linha["motivo"] else None,
            "pode_desfazer": linha["situacao"] in ("adicionado", "remarcado")}


def recentes(limite: int = 10) -> list[dict]:
    init_table()
    desde = (agora_utc() - timedelta(days=DIAS_NO_PAINEL)).isoformat()
    with get_connection() as conn:
        linhas = conn.execute("SELECT * FROM convites WHERE atualizado_em >= ? ORDER BY atualizado_em DESC, id DESC LIMIT ?",
                              (desde, limite)).fetchall()
    return [_para_o_painel(dict(linha)) for linha in linhas]


def desfazer(convite_id: int) -> dict | None:
    """Apaga o evento que o Zane criou. None se o convite não existe. Levanta google_agenda.ErroAgenda."""
    init_table()
    linha = _buscar("id", convite_id)
    if linha is None:
        return None
    if linha["situacao"] in ("adicionado", "remarcado"):
        google_agenda.apagar_evento(linha["evento_id"])
        _atualizar(convite_id, "desfeito")
    return _para_o_painel(_buscar("id", convite_id))
