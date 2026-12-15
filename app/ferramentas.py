"""
Ferramentas que o chat oferece ao modelo local (Ollama): ver o resumo dos
e-mails e criar um evento na agenda.

Este módulo é puro: só define as ferramentas, valida os argumentos que o
modelo mandou e formata textos. Quem executa (e pede confirmação antes de
criar qualquer evento) é o orquestrador.
"""
from datetime import datetime, timedelta

from app import i18n

DURACAO_PADRAO = timedelta(hours=1)
MAX_TITULO = 200
MAX_DIAS_A_FRENTE = 730

DEFINICOES = [
    {
        "type": "function",
        "function": {
            "name": "ver_resumo_emails",
            "description": (
                "Mostra o resumo dos e-mails recentes da caixa de entrada principal. "
                "Use quando o usuário pedir para ver, ler ou resumir seus e-mails."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "criar_evento",
            "description": (
                "Cria um evento na agenda do Google do usuário. Use quando o usuário pedir "
                "para marcar, agendar ou criar um compromisso, reunião ou lembrete com data e hora."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {
                        "type": "string",
                        "description": "Título curto do evento, sem o verbo do pedido. Ex.: \"Dentista\", \"Reunião com o João\".",
                    },
                    "inicio": {
                        "type": "string",
                        "description": "Início em ISO 8601, por exemplo 2026-12-11T15:00:00-03:00.",
                    },
                    "fim": {
                        "type": "string",
                        "description": "Fim em ISO 8601. Se faltar, o evento dura 1 hora.",
                    },
                    "local": {
                        "type": "string",
                        "description": "Local do evento, só se o usuário disser qual é. Nunca invente.",
                    },
                    "descricao": {
                        "type": "string",
                        "description": "Detalhes que o usuário deu, só se ele der. Nunca invente.",
                    },
                },
                "required": ["titulo", "inicio"],
            },
        },
    },
]

# Listas explícitas: strftime("%A") depende do locale do sistema operacional.
# Índice 0 = segunda-feira (datetime.weekday()).
_DIAS = {
    "pt-BR": {
        "curto": ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"],
        "longo": ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
                  "sexta-feira", "sábado", "domingo"],
    },
    "en": {
        "curto": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "longo": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    },
}


def _locale(idioma: str) -> str:
    return "en" if str(idioma or "").lower().startswith("en") else "pt-BR"


def _dia_semana(dt: datetime, locale: str, forma: str) -> str:
    return _DIAS[locale][forma][dt.weekday()]


def _hora(dt: datetime, locale: str) -> str:
    if locale == "en":
        return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"
    return f"{dt.hour:02d}:{dt.minute:02d}"


def _data_curta(dt: datetime, locale: str) -> str:
    return f"{dt.month:02d}/{dt.day:02d}" if locale == "en" else f"{dt.day:02d}/{dt.month:02d}"


def _deslocamento(dt: datetime) -> str:
    desloc = dt.utcoffset() or timedelta(0)
    minutos = int(desloc.total_seconds() // 60)
    sinal = "-" if minutos < 0 else "+"
    minutos = abs(minutos)
    return f"{sinal}{minutos // 60:02d}:{minutos % 60:02d}"


def linha_data_atual(agora: datetime) -> str:
    """Data e hora atuais numa linha, para o modelo entender "amanhã".

    Vai no começo da mensagem do usuário, nunca no system: o system precisa
    ser idêntico entre mensagens para o Ollama reaproveitar a leitura do
    prefixo (system + ferramentas), o que poupa ~6 s por mensagem num PC
    sem GPU.
    """
    locale = i18n.locale_atual()
    if locale == "en":
        data = f"{agora.month:02d}/{agora.day:02d}/{agora.year}"
    else:
        data = f"{agora.day:02d}/{agora.month:02d}/{agora.year}"
    quando = (f"{_dia_semana(agora, locale, 'longo')}, {data}, "
              f"{_hora(agora, locale)} ({_deslocamento(agora)})")
    return i18n.t("ferramentas_data_atual", quando=quando)


def _data_do_modelo(valor, agora: datetime) -> datetime | None:
    """Lê uma data ISO 8601 (aceita Z no fim) e devolve no fuso de `agora`. Sem fuso, assume o de `agora`."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    texto = valor.strip()
    if texto[-1] in "zZ":
        texto = texto[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        return None
    # Sempre no fuso local de `agora`: a hora mostrada na confirmação é a do evento criado.
    return dt.astimezone(agora.tzinfo) if dt.tzinfo else dt.replace(tzinfo=agora.tzinfo)


def _texto_ou_none(valor) -> str | None:
    if not isinstance(valor, str):
        return None
    return valor.strip() or None


def validar_evento(argumentos: dict, agora: datetime) -> tuple[dict | None, str | None]:
    """Confere o que o modelo mandou. Devolve (evento, None) ou (None, chave_i18n_do_motivo)."""
    titulo = argumentos.get("titulo")
    titulo = titulo.strip() if isinstance(titulo, str) else ""
    if not titulo:
        return None, "evento_sem_titulo"

    inicio = _data_do_modelo(argumentos.get("inicio"), agora)
    if inicio is None:
        return None, "evento_data_invalida"

    if argumentos.get("fim") in (None, ""):
        fim = inicio + DURACAO_PADRAO
    else:
        fim = _data_do_modelo(argumentos.get("fim"), agora)
        if fim is None:
            return None, "evento_data_invalida"
    if fim <= inicio:
        return None, "evento_fim_antes_do_inicio"
    if inicio < agora:
        return None, "evento_no_passado"
    if inicio > agora + timedelta(days=MAX_DIAS_A_FRENTE):
        return None, "evento_longe_demais"

    return {
        "titulo": titulo[:MAX_TITULO],
        "inicio": inicio,
        "fim": fim,
        "local": _texto_ou_none(argumentos.get("local")),
        "descricao": _texto_ou_none(argumentos.get("descricao")),
    }, None


def descrever_evento(evento: dict, idioma: str) -> str:
    """Uma linha para o usuário conferir antes de confirmar. `idioma` é "pt-BR" ou "en"."""
    locale = _locale(idioma)
    inicio, fim = evento["inicio"], evento["fim"]
    dia = f"{_dia_semana(inicio, locale, 'curto')}, {_data_curta(inicio, locale)}"
    if fim.date() == inicio.date():
        texto = i18n.t("evento_descricao_mesmo_dia", locale=locale, titulo=evento["titulo"], dia=dia,
                       inicio=_hora(inicio, locale), fim=_hora(fim, locale))
    else:
        dia_fim = f"{_dia_semana(fim, locale, 'curto')}, {_data_curta(fim, locale)}"
        texto = i18n.t("evento_descricao_dias_diferentes", locale=locale, titulo=evento["titulo"],
                       dia=dia, inicio=_hora(inicio, locale), dia_fim=dia_fim, fim=_hora(fim, locale))
    if evento.get("local"):
        texto += f" — {i18n.t('evento_local_rotulo', locale=locale)}: {evento['local']}"
    if evento.get("descricao"):
        # O modelo local às vezes inventa uma descrição: ela aparece aqui para
        # nada entrar na agenda sem a pessoa ter lido.
        texto += f" — {i18n.t('evento_descricao_rotulo', locale=locale)}: {evento['descricao']}"
    return texto
