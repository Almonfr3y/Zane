"""
Ferramentas que o chat oferece ao modelo, em qualquer motor: ver o resumo dos
e-mails, criar ou desmarcar um evento na agenda e escrever um e-mail novo.

Este módulo é puro: só define as ferramentas, valida os argumentos que o
modelo mandou e formata textos. Quem executa (e pede confirmação antes de
criar qualquer evento ou enviar qualquer e-mail) é o orquestrador.
"""
import re
from datetime import datetime, timedelta

from app import i18n, repeticao

DURACAO_PADRAO = timedelta(hours=1)
MAX_TITULO = 200
MAX_DIAS_A_FRENTE = 730
MAX_ASSUNTO = 200
MAX_CORPO = 20000

_LOCAL = r"[A-Za-z0-9_%+-]+(?:\.[A-Za-z0-9_%+-]+)*"
_DOMINIO = r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}"
RE_ENDERECO = re.compile(rf"{_LOCAL}@{_DOMINIO}")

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
    {
        "type": "function",
        "function": {
            "name": "desmarcar_evento",
            "description": (
                "Desmarca (cancela, apaga, remove) um evento que já está na agenda do Google do usuário. "
                "Use sempre que ele pedir para desmarcar, cancelar ou apagar um compromisso."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Nome do evento a desmarcar, com as palavras do usuário."},
                },
                "required": ["titulo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escrever_email",
            "description": (
                "Prepara o rascunho de um e-mail novo para o usuário conferir e enviar. Use só quando o usuário pedir "
                "para escrever, mandar ou enviar um e-mail para alguém."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "para": {
                        "type": "string",
                        "description": "Endereço de e-mail que o usuário escreveu. Nunca invente; se faltar, deixe vazio.",
                    },
                },
                "required": ["para"],
            },
        },
    },
]



def _do_pc(nome: str, descricao: str, obrigatorios: dict, opcionais: dict | None = None) -> dict:
    propriedades = {k: {"type": "string", "description": v} for k, v in obrigatorios.items()} | (opcionais or {})
    return {"type": "function", "function": {
        "name": nome, "description": descricao,
        "parameters": {"type": "object", "properties": propriedades, "required": list(obrigatorios)}}}


# Ações no computador (pc_chat.py). Ficam fora de DEFINICOES: só são oferecidas no
# Linux e com a opção ligada, e o treino do modelo usa DEFINICOES.
DEFINICOES_PC = [
    _do_pc("abrir_app", "Abre um aplicativo já instalado no computador do usuário.",
           {"nome": "Nome do aplicativo, com as palavras do usuário."}),
    _do_pc("abrir_pasta", "Abre uma pasta do computador. Use também quando o usuário pedir para ver ou mostrar suas "
                          "fotos, músicas, vídeos, documentos, downloads ou a área de trabalho.",
           {"pasta": "Nome da pasta, com as palavras do usuário. Ex.: \"Fotos\", \"Downloads\"."}),
    _do_pc("buscar_arquivo", "Procura um arquivo no computador pelo nome. Use quando o usuário pedir para achar, "
                             "procurar ou localizar algo, ou perguntar onde está. Não use se ele disser em que pasta "
                             "quer o arquivo: aí é mover_arquivo.",
           {"termos": "Palavras do nome do arquivo, com as palavras do usuário."}),
    _do_pc("mover_arquivo", "Move um arquivo para uma pasta. Use sempre que o usuário disser um arquivo e a pasta onde "
                            "ele deve ficar, com qualquer verbo: mover, jogar, passar, colocar, botar, guardar, levar, "
                            "mandar. Procura o arquivo sozinha. Se ele pedir para criar a pasta e mover, use só esta.",
           {"arquivo": "Nome do arquivo, ou o número dele na última lista. Ex.: \"boleto.pdf\", \"1\".",
            "destino": "Nome da pasta de destino."},
           {"criar_destino": {"type": "boolean",
                              "description": "true só se o usuário pedir para criar a pasta de destino."}}),
    _do_pc("criar_pasta", "Cria uma pasta nova e vazia. Só quando o usuário pedir para criar uma pasta e não "
                         "disser um arquivo para pôr nela.",
           {"nome": "Nome da pasta nova."},
           {"onde": {"type": "string", "description": "Pasta onde ela vai ficar, só se o usuário disser."}}),
    _do_pc("instalar_app", "Instala um aplicativo novo no computador. Use quando o usuário pedir para instalar ou "
                           "baixar um programa. Não use para perguntas sobre como instalar.",
           {"nome": "Nome do aplicativo, com as palavras do usuário."}),
]


def oferecidas(pc: bool, instalar: bool) -> list[dict]:
    """As ferramentas que vão ao modelo. `instalar`: há de onde instalar aplicativos."""
    if not pc:
        return DEFINICOES
    return DEFINICOES + [d for d in DEFINICOES_PC if instalar or d["function"]["name"] != "instalar_app"]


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


def hora(dt: datetime, locale: str) -> str:
    if locale == "en":
        return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"
    return f"{dt.hour:02d}:{dt.minute:02d}"


def _data_curta(dt: datetime, locale: str) -> str:
    return f"{dt.month:02d}/{dt.day:02d}" if locale == "en" else f"{dt.day:02d}/{dt.month:02d}"


def dia_por_extenso(dia, locale: str) -> str:
    """"quinta, 17/12"."""
    return f"{_dia_semana(dia, locale, 'curto')}, {_data_curta(dia, locale)}"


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
              f"{hora(agora, locale)} ({_deslocamento(agora)})")
    return i18n.t("ferramentas_data_atual", quando=quando)


def data_do_modelo(valor, agora: datetime) -> datetime | None:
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

    inicio = data_do_modelo(argumentos.get("inicio"), agora)
    if inicio is None:
        return None, "evento_data_invalida"

    if argumentos.get("fim") in (None, ""):
        fim = inicio + DURACAO_PADRAO
    else:
        fim = data_do_modelo(argumentos.get("fim"), agora)
        if fim is None:
            return None, "evento_data_invalida"
    if fim <= inicio:
        return None, "evento_fim_antes_do_inicio"
    if inicio < agora:
        return None, "evento_no_passado"
    if inicio > agora + timedelta(days=MAX_DIAS_A_FRENTE):
        return None, "evento_longe_demais"

    # Só existem se corrige_evento leu a repetição no pedido.
    serie = {c: argumentos[c] for c in ("repeticao", "fuso") if argumentos.get(c)}
    return {
        **serie,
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
    if evento.get("dia_inteiro"):
        return i18n.t("evento_descricao_dia_inteiro", locale=locale, titulo=evento["titulo"], dia=dia)
    if fim.date() == inicio.date():
        texto = i18n.t("evento_descricao_mesmo_dia", locale=locale, titulo=evento["titulo"], dia=dia,
                       inicio=hora(inicio, locale), fim=hora(fim, locale))
    else:
        dia_fim = f"{_dia_semana(fim, locale, 'curto')}, {_data_curta(fim, locale)}"
        texto = i18n.t("evento_descricao_dias_diferentes", locale=locale, titulo=evento["titulo"],
                       dia=dia, inicio=hora(inicio, locale), dia_fim=dia_fim, fim=hora(fim, locale))
    if evento.get("repeticao"):
        texto += f" ({repeticao.descrever(evento['repeticao'][0], locale, inicio.tzinfo)})"
    if evento.get("local"):
        texto += f" — {i18n.t('evento_local_rotulo', locale=locale)}: {evento['local']}"
    if evento.get("descricao"):
        # O modelo local às vezes inventa uma descrição: ela aparece aqui para
        # nada entrar na agenda sem a pessoa ter lido.
        texto += f" — {i18n.t('evento_descricao_rotulo', locale=locale)}: {evento['descricao']}"
    return texto


# Campo de modelo esquecido no texto: "[Seu Cargo/Profissão]", "{nome}", "Meu nome é ,", "_____".
_RE_LACUNA = re.compile(
    r"[\[{<]\s*(?:(?:o|a|your|my|the)\s+)?(?:seus?|suas?|meus?|minhas?|nome|cargo|profiss|empresa|data|hor[áa]rio|"
    r"local|telefone|assunto|inserir|insira|preencha|coloque|adicione|destinat|remetente|"
    r"name|title|job|company|date|time|phone|insert|add|fill|recipient|sender|role|position)[^\]}>\n]{0,60}[\]}>]|"
    r"_{3,}|\bX{3,}\b|"
    r"\b(?:meu nome [ée]|me chamo|my name is|i am|eu sou)\s*[,.;]|"
    r"(?m:^\W*(?:seu nome|your name)\W*$)", re.IGNORECASE)


def lacuna_em(texto: str) -> str | None:
    """O primeiro campo por preencher que sobrou no texto, ou None."""
    achado = _RE_LACUNA.search(texto or "")
    return achado.group(0).strip() if achado else None


def enderecos_em(texto: str) -> list[str]:
    """Endereços de e-mail escritos no texto, sem repetir (maiúsculas não contam)."""
    vistos = {}
    for endereco in RE_ENDERECO.findall(texto or ""):
        vistos.setdefault(endereco.lower(), endereco)
    return list(vistos.values())


def validar_email(dados: dict) -> tuple[dict | None, str | None]:
    """Confere um e-mail pronto para envio. Devolve (email, None) ou (None, chave_i18n_do_motivo)."""
    para = _texto_ou_none(dados.get("para")) or ""
    if not RE_ENDERECO.fullmatch(para):
        return None, "email_endereco_invalido"
    # Assunto numa linha só: uma quebra ali viraria outro cabeçalho.
    assunto = " ".join((_texto_ou_none(dados.get("assunto")) or "").split())
    if not assunto:
        return None, "email_sem_assunto"
    corpo = _texto_ou_none(dados.get("corpo"))
    if not corpo:
        return None, "email_sem_corpo"
    if len(corpo) > MAX_CORPO:
        return None, "email_longo_demais"
    return {"para": para, "assunto": assunto[:MAX_ASSUNTO], "corpo": corpo}, None


def destinatario(argumentos: dict, texto: str, anteriores: list[str]) -> tuple[str | None, str | None]:
    """Devolve (endereço, None) ou (None, chave_i18n_do_motivo). Só vale endereço que a própria pessoa digitou.

    `texto` é o pedido atual e `anteriores` são as mensagens da pessoa na conversa.
    """
    no_pedido = enderecos_em(texto)
    if len(no_pedido) > 1:
        return None, "email_um_destinatario"
    if no_pedido:
        return no_pedido[0], None
    digitados = {e.lower(): e for m in anteriores for e in enderecos_em(m)}
    para = digitados.get((_texto_ou_none(argumentos.get("para")) or "").lower())
    return (para, None) if para else (None, "email_sem_destinatario")
