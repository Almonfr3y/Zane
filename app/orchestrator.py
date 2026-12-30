"""
Orquestrador do Zane.

Esta é a peça central: recebe um comando (texto, vindo de voz ou de texto
direto), decide se resolve sozinho (configurações, cache, memória já
conhecida) ou se precisa recorrer ao motor de IA (Ollama local, por
padrão, ou o Claude, se o usuário escolher), e sempre guarda o resultado na
memória local antes de responder.

Fluxo, sempre do caminho mais barato para o mais caro:
  0. A conversa tem uma proposta de evento pendente e a pessoa digitou
     "sim"/"não" (ou equivalentes)? -> confirma ou cancela, sem passar por
     cache, memória ou modelo. Por voz não confirma: a transcrição pode ouvir
     "sim" errado, então pede o botão ou o texto digitado.
  0.03 "Desfaz" ou o número de uma lista de ações do PC ("o 2")? -> o código
     resolve (pc_chat.py), só no Linux e com a opção ligada.
  0.05 É sobre lembretes ou tarefas ("me lembra de…", "o que falta fazer?")?
     -> o código resolve (lembretes.py), em qualquer motor e sem confirmação:
     fica só no banco local e dá para desfazer.
  0.1 Pedidos claros de desmarcar, remarcar ou ver a agenda também são resolvidos
     por código, com motor local.
  1. É um comando de configuração explícito (regex)? -> resolve local.
  2. É uma pergunta IDÊNTICA a uma recente (cache)? -> responde na hora.
  3. Já existe conhecimento PARECIDO na memória? -> usa isso.
  4. É um comando de configuração dito de forma natural? -> o roteador
     inteligente classifica (vem depois da memória porque usa o motor, que
     no Ollama roda no processador e é lento).
  5. Pergunta ao motor de IA, com o histórico recente DESTA conversa como
     contexto - só se 'usar_ia_externa' estiver habilitado. Com motor local
     (Ollama ou servidor compatível com OpenAI), uma falha vira uma mensagem
     clara: o Claude nunca é chamado escondido.
     Em qualquer motor (sem pesquisa web) o modelo recebe quatro ferramentas:
     - ver_resumo_emails: devolve o último resumo salvo direto à pessoa,
       sem voltar ao modelo, e o resumo fica fora do histórico curto;
     - criar_evento: valida os argumentos e vira uma PROPOSTA que espera
       confirmação (botão ou "sim" digitado); nada é criado na hora;
     - desmarcar_evento: o código procura o evento na agenda e propõe apagar
       o que achou, com a mesma confirmação;
     - escrever_email: vira um rascunho editável no painel, que só sai pelo
       botão Enviar, e só para um endereço que a própria pessoa digitou.
     No Linux, com 'acoes_pc_ativas', recebe também as ações do PC (abrir
     aplicativo ou pasta, buscar, mover, criar pasta e instalar). O código
     confere se o nome veio da pessoa antes de agir (pc_chat.py).
     Turnos com ferramenta e confirmações nunca vão para o cache nem para a
     memória, e ficam no registro de treino (sem conteúdo de e-mail).
     O resumo e o rascunho de e-mail não usam ferramentas e só vão ao Claude
     com o aceite de privacidade (senão ficam no motor local).
  6. Guarda o resultado no cache, na memória e no histórico da conversa,
     e responde.
"""
import os
import re
import logging
import threading
import unicodedata
from datetime import datetime
from app import (acoes, agenda_do_dia, busca_evento, config, corrige_evento, external_ai, ferramentas, gmail_imap,
                 fonte_consulta, google_agenda, ia_local, lembretes, sobre_voce, memory, motor_ia, pc_chat, pc_conferir, pc_instalar, redator_email, registro_treino, remarcar_evento, resumo_email, self_critique, web_research,
                 response_cache, conversation, i18n, intent_router)
from app.erros_motor import ErroMotorIA, RespostaVazia
from app.modelo_memoria import MemoriaPreparando
from app.database import log_command, contar_chamadas_externas_hoje, log_error

logger = logging.getLogger("zane.orchestrator")

# Padrões de comando de configuração por voz/texto - aceitam português e
# inglês, já que a resposta também pode ser gerada nos dois idiomas (i18n).
# Ex: "Zane, configure idioma para inglês" / "Zane, set idioma to english"
SET_PATTERN = re.compile(
    r"(?:configure|altere|mude|defina|set|change)\s+([a-z_]+)\s+(?:para|pra|to)\s+(.+)", re.IGNORECASE
)
GET_PATTERN = re.compile(
    r"(?:qual|quais|what|which)\s+(?:é|sao|são|is|are)?\s*(?:a|o|the)?\s*"
    r"(?:configura[cç][aã]o|setting)\s+(?:de|of)?\s*([a-z_]+)",
    re.IGNORECASE,
)


# Respostas curtas a uma proposta pendente (já normalizadas: sem acento nem pontuação).
# Português e inglês (o idioma do painel pode ser pt ou en).
_CONFIRMA = {"sim", "s", "confirma", "confirmo", "pode", "pode criar", "ok",
             "yes", "y", "confirm"}
_CANCELA = {"nao", "n", "cancela", "cancelar", "no", "cancel"}

_AMBIGUAS_AO_DESMARCAR = {"cancela", "cancelar", "cancel"}

# "cancela…"/"desmarca…" no começo do pedido; "apaga…" e "tira…" só com a agenda citada.
_INICIO = r"^(?:(?:zane|por favor|pode|poderia|voce|quero|queria|preciso|please|can you) )*"
_RE_PEDE_DESMARCAR = re.compile(
    _INICIO + r"(?:(?:desmarc(?:a|ar|que)|cancel(?:a|ar|e)?) |"
    r"(?:apag(?:a|ar|ue)|remov(?:a|e|er)|exclu(?:i|a|ir)|tir(?:a|ar|e)|delet(?:a|ar|e)|remove|delete) "
    r"(?=.*\b(?:agenda|calendario|evento|compromisso|calendar|event|appointment)\b))")

# O modelo local às vezes diz que mexeu na agenda ou enviou um e-mail sem ter
# chamado ferramenta nenhuma (caso real: "o cancelamento foi realizado").
_RE_ALEGA_ACAO = re.compile(
    r"\b(cancelei|desmarquei|apaguei|removi|exclui|marquei|remarquei|adiei|agendei|criei|alterei|enviei|mandei|"
    r"(esta|ficou) (cancelad|desmarcad|apagad|removid|excluid)[oa]s?|"
    r"(foi|foram) (\w+ )?(cancelad|desmarcad|apagad|removid|excluid|marcad|remarcad|adiad|agendad|criad|alterad|"
    r"realizad|enviad)[oa]s?|"
    r"i(ve| have)? (just )?(cancell?ed|deleted|removed|scheduled|created|sent)|"
    r"(has|have) been (\w+ )?(cancell?ed|deleted|removed|scheduled|created|sent))\b")
_RE_AGENDA_OU_EMAIL = re.compile(
    r"\b(agend\w*|calendario|compromissos?|consultas?|reuni\w+|lembretes?|dentista|e mails?|emails?|"
    r"calendar|appointments?|meetings?|reminders?)\b")

# O mesmo para o computador: só pc_chat.py abre, move e instala.
_RE_ALEGA_ACAO_NO_PC = re.compile(
    r"\b(abri|movi|instalei|desinstalei|renomeei|(criei|baixei|apaguei|exclui|removi|copiei) (?:\w+ ){0,3}(pasta|arquivo|aplicativo|programa)|"
    r"(pasta|arquivo|aplicativo|app|programa)( \w+){0,3} foi (abert|movid|instalad|desinstalad|criad|apagad|excluid|removid|renomead|copiad)[oa]|"
    r"i(ve| have)? (just )?(opened|moved|installed)|i(ve| have)? (just )?created (?:\w+ ){0,3}folder)\b")

# Só lembretes.py guarda lembretes: se a promessa veio do modelo, ela é falsa.
_RE_PROMETE_LEMBRAR = re.compile(r"\b(?:(?:vou|irei) (?:te |lhe )?(?:lembrar|avisar)(?: voce)?|(?:te )?lembrarei|(?:te )?avisarei|"
                                 r"i(?: ll| will) remind you)\b")

# Status devolvido por acoes.confirmar/cancelar -> source da resposta.
_SOURCE_DA_ACAO = {"confirmada": "acao_confirmada", "instalando": "acao_confirmada", "cancelada": "acao_cancelada", "expirada": "acao_expirada"}


def handle_command(text: str, conversation_id: str = None, origem: str = "texto", ao_receber=None) -> dict:
    """
    Ponto de entrada público. Gerencia o conversation_id (gera um novo se
    não vier nenhum) e o histórico de curto prazo em torno da resolução
    real do comando, feita em _resolver().

    `ao_receber(texto)`, se informado, recebe o texto do motor de IA aos
    pedaços enquanto ele escreve (streaming do chat). A resposta final
    continua vindo no retorno.
    """
    text = text.strip()

    if not conversation_id:
        conversation_id = conversation.novo_conversation_id()

    contexto_curto_prazo = ""
    try:
        contexto_curto_prazo = conversation.montar_contexto(conversation_id)
    except Exception as e:
        logger.warning(f"Não foi possível carregar o histórico de conversa: {e}")
        log_error("orchestrator.conversation_load", type(e).__name__, str(e))

    resultado = _resolver(text, contexto_curto_prazo, conversation_id, origem, ao_receber)

    # O resumo dos e-mails não entra no histórico enviado ao motor: se a
    # pessoa trocar para o Claude no meio da conversa, ele não vaza.
    # Com a agenda é igual (convites trazem texto de outras pessoas).
    fora_do_historico = resultado.pop("_fora_do_historico", None)
    resposta_no_historico = i18n.t(fora_do_historico) if fora_do_historico else resultado.get("response", "")

    try:
        if not resultado.pop("_sem_historico", False):
            conversation.adicionar_mensagem(conversation_id, "usuario", text)
            conversation.adicionar_mensagem(conversation_id, "zane", resposta_no_historico)
    except Exception as e:
        logger.warning(f"Não foi possível salvar no histórico de conversa: {e}")
        log_error("orchestrator.conversation_save", type(e).__name__, str(e))

    resultado["conversation_id"] = conversation_id
    return resultado


# Texto de cada falha do motor, por motor (main.py também usa daqui).
mensagem_erro_motor = motor_ia.mensagem_erro_motor


# "nome" entra no system do chat: trocar invalida o prefixo aquecido.
CHAVES_QUE_REAQUECEM = ("motor_ia", "modelo_ollama", "nome", "acoes_pc_ativas")


def ferramentas_do_chat() -> list[dict]:
    """A lista oferecida ao modelo. Também é a do aquecimento: se diferissem, o Ollama releria tudo."""
    pc = pc_chat.ativo()
    return ferramentas.oferecidas(pc, pc and pc_instalar.disponivel())


def system_chat(pc: bool | None = None) -> str:
    """System do chat com ferramentas, em qualquer motor (e usado no aquecimento).

    Não muda de uma mensagem para outra (a data vai na mensagem): assim o
    Ollama reaproveita a leitura do prefixo system + ferramentas. `pc`: com ou sem as
    ações do PC; None usa o que está ligado agora.
    """
    pc = pc_chat.ativo() if pc is None else pc
    quando_usar = i18n.t("ollama_system_com_pc" if pc else "ollama_system_secretario")
    return i18n.t("ollama_system", nome=config.get_setting("nome", "Zane"), ferramentas=quando_usar)


def _historico_chat(conversation_id: str) -> list[dict]:
    """Histórico recente da conversa como turnos user/assistant (formato aceito pelos três motores)."""
    papeis = {"usuario": "user", "zane": "assistant"}
    try:
        return [{"role": papeis.get(m["role"], "user"), "content": m["content"]}
                for m in conversation.obter_historico_recente(conversation_id)]
    except Exception as e:
        logger.warning(f"Não foi possível carregar o histórico para o modelo local: {e}")
        return []


def _prompt_chat(text: str, context: str) -> str:
    linha_data = ferramentas.linha_data_atual(datetime.now().astimezone())
    return f"{linha_data}\n\n{motor_ia.montar_prompt(text, context)}"


def _modelo_em_uso() -> str | None:
    """Modelo do motor escolhido, para o log, sem ir à rede.

    O estado() do Ollama e do servidor compatível com OpenAI faz requisições
    a cada chamada; o nome do modelo já está nas configurações.
    """
    motor = motor_ia.motor_atual()
    if motor == "ollama":
        return ia_local.modelo()
    if motor == "openai_compativel":
        return config.get_setting("openai_modelo", "") or None
    return motor_ia.adaptador(motor).estado()["modelo"]


def aquecer_motor_em_segundo_plano() -> None:
    """Pede ao motor para carregar o modelo e o prefixo do chat sem travar quem chamou.

    Só o Ollama faz algo; os outros adaptadores devolvem False na hora.
    Roda no boot do backend e quando o motor ou o modelo mudam. Desligado com
    ZANE_AQUECER_MODELO=0 (testes). Falhas só vão para o log.
    """
    if os.environ.get("ZANE_AQUECER_MODELO") == "0":
        return
    adaptador = motor_ia.adaptador()

    def _aquecer():
        try:
            ok = adaptador.aquecer(system_chat(), ferramentas_do_chat())
            if ok:
                logger.info("Modelo aquecido.")
            elif adaptador is ia_local:
                logger.info("Aquecimento do modelo local não respondeu.")
        except Exception as e:
            logger.warning(f"Aquecimento do motor de IA falhou: {e}")

    threading.Thread(target=_aquecer, name="aquecer-modelo", daemon=True).start()


# Configurações que o chat não muda, nem por comando direto: o aceite de
# privacidade do Claude e o da Wikipédia online só valem dados na tela de
# aceite, e o arquivo da Wikipédia só se escolhe em Configurações.
CHAVES_SO_PELA_TELA = ("privacidade_claude_aceita", "fonte_online_aceita", "fonte_zim_arquivo", "convites_automaticos",
                       "acoes_pc_ativas")


def _aplicar_configuracao(text: str, key: str, value: str, source: str) -> dict:
    # Todas as chaves são minúsculas: sem isso, "configure MOTOR_IA para x"
    # criava uma chave nova e respondia como se tivesse dado certo.
    key = key.lower()
    if key in CHAVES_SO_PELA_TELA:
        response = i18n.t("config_protegida_resposta")
        command_id = log_command(text, "local", response, source="config_protegida")
        return {"route": "local", "source": "config_protegida", "response": response, "command_id": command_id}
    try:
        result = config.set_setting(key, value)
    except ValueError as e:
        response = i18n.t("config_valor_invalido", erro=str(e))
        command_id = log_command(text, "local", response, source="config_invalida")
        return {"route": "local", "source": "config_invalida", "response": response, "command_id": command_id}
    if result["key"] in CHAVES_QUE_REAQUECEM:
        aquecer_motor_em_segundo_plano()
    response = i18n.t("config_set_resposta", key=result["key"], value=result["value"])
    command_id = log_command(text, "local", response, source=source)
    return {"route": "local", "source": source, "response": response, "command_id": command_id}


def _ler_configuracao(text: str, key: str, source: str) -> dict:
    key = key.lower()
    value = config.get_setting(key, i18n.t("config_valor_nao_definido"))
    response = i18n.t("config_get_resposta", key=key, value=value)
    command_id = log_command(text, "local", response, source=source)
    return {"route": "local", "source": source, "response": response, "command_id": command_id}


def _normalizar(texto: str) -> str:
    """Minúsculas, sem acento, sem pontuação e com espaços simples ("Não!" -> "nao")."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", sem_acento).split())


def _resposta_a_acao_pendente(text: str, conversation_id: str, origem: str) -> dict | None:
    """Passo 0: "sim"/"não" com uma proposta pendente nesta conversa. None = segue o fluxo."""
    if not conversation_id:
        return None
    normalizado = _normalizar(text)
    if normalizado not in _CONFIRMA and normalizado not in _CANCELA:
        return None
    pendente = acoes.pendente_mais_recente(conversation_id)
    if not pendente:
        return None

    if origem == "voz" and pendente["tipo"] != "enviar_email":
        response = i18n.t("confirmar_por_voz")
        command_id = log_command(text, "local", response, source="confirmar_por_voz")
        return {"route": "local", "source": "confirmar_por_voz", "response": response,
                "command_id": command_id, "acao_pendente": pendente}

    if pendente["tipo"] == "enviar_email" and normalizado in _CONFIRMA:
        # O cartão pode ter edições que só o painel conhece: e-mail só sai pelo botão.
        response = i18n.t("email_confirmar_no_cartao")
        command_id = log_command(text, "local", response, source="confirmar_no_cartao")
        return {"route": "local", "source": "confirmar_no_cartao", "response": response, "command_id": command_id}

    if pendente["tipo"] == "desmarcar_evento" and normalizado in _AMBIGUAS_AO_DESMARCAR:
        # "cancela" aqui tanto pode ser "cancela o evento" quanto "deixa pra lá".
        response = i18n.t("desmarcar_ambiguo", descricao=pendente["descricao"])
        command_id = log_command(text, "local", response, source="acao_proposta")
        return {"route": "local", "source": "acao_proposta", "response": response, "command_id": command_id,
                "acao_pendente": pendente}

    resultado = acoes.confirmar(pendente["id"]) if normalizado in _CONFIRMA else acoes.cancelar(pendente["id"])
    # falhou, ja_resolvida e nao_encontrada: a mensagem de acoes já diz o que houve.
    source = _SOURCE_DA_ACAO.get(resultado["status"], "acao_falhou")
    command_id = log_command(text, "local", resultado["response"], source=source)
    resposta = {"route": "local", "source": source, "response": resultado["response"], "command_id": command_id}
    # O painel acompanha a instalação deste cartão.
    return {**resposta, "instalando": pendente["id"]} if resultado["status"] == "instalando" else resposta


def _registrar_treino(text: str, historico: str, ferramenta: str, argumentos: dict, valido: bool,
                      motivo: str | None, desfecho: str) -> int | None:
    # O registro de treino é um extra: se falhar, a resposta segue normalmente.
    try:
        return registro_treino.registrar(text, historico, ferramenta, argumentos, valido, motivo, desfecho)
    except Exception as e:
        logger.warning(f"Não foi possível gravar o registro de treino: {e}")
        log_error("orchestrator.registro_treino", type(e).__name__, str(e))
        return None


def mensagem_erro_agenda(erro: google_agenda.ErroAgenda) -> str:
    return i18n.t(next((c for exc, c in _ERROS_LEITURA_AGENDA if isinstance(erro, exc)), "agenda_leitura_falhou"))


def _lembretes(text: str) -> dict | None:
    """Cria, mostra, conclui, adia ou apaga lembretes. None = não é sobre eles."""
    try:
        r = lembretes.responder(text, datetime.now().astimezone())
    except google_agenda.ErroAgenda as e:  # "30 minutos antes do dentista" lê a agenda
        r = {"response": mensagem_erro_agenda(e), "lista": False}
    if r is None:
        return None
    source = "lembretes" if r["lista"] else "lembrete"
    command_id = log_command(text, "local", r["response"], source=source)
    resposta = {"route": "local", "source": source, "response": r["response"], "command_id": command_id}
    return {**resposta, "_fora_do_historico": "historico_lembretes_omitidos"} if r["lista"] else resposta


def _sobre_voce(text: str) -> dict | None:
    """Guarda, mostra ou esquece o que a pessoa contou sobre ela. None = outro assunto."""
    r = sobre_voce.responder(text)
    if r is None:
        return None
    # O fato só existe na tabela dele: nem o pedido nem a resposta vão para o log ou o
    # histórico. Assim "esquece" apaga de verdade, e o Claude não recebe pela conversa.
    aviso = i18n.t("historico_sobre_voce_omitido")
    command_id = log_command(aviso, "local", aviso, source="sobre_voce")
    return {"route": "local", "source": "sobre_voce", "response": r, "command_id": command_id, "_sem_historico": True}


def _com_lembretes(response: str, dias: list | None, agora: datetime) -> str:
    """Junta à agenda as tarefas dos mesmos dias."""
    extra = lembretes.do_periodo(dias, agora) if dias else ""
    return f"{response}\n\n{extra}" if extra else response


def _ver_agenda(text: str) -> dict | None:
    """Mostra os compromissos direto à pessoa. None = não é uma pergunta sobre a agenda dela."""
    agora = datetime.now().astimezone()
    try:
        response = agenda_do_dia.responder(text, agora)
    except google_agenda.ErroAgenda as e:
        response = mensagem_erro_agenda(e)
    if response is None:
        return None
    response = _com_lembretes(response, agenda_do_dia.dias_da_pergunta(text, agora), agora)
    command_id = log_command(text, "local", response, source="agenda")
    return {"route": "local", "source": "agenda", "response": response, "command_id": command_id,
            "_fora_do_historico": "historico_agenda_omitida"}


def _ver_resumo_emails(text: str, contexto_curto_prazo: str) -> dict:
    """Devolve o resumo salvo direto à pessoa, sem voltar ao modelo (decisão 7 do spec)."""
    if not gmail_imap.configurado():
        response = i18n.t("gmail_nao_configurado")
    else:
        registro = resumo_email.ultimo()
        response = resumo_email.formatar(registro) if registro else i18n.t("resumo_email_nenhum")
    # "Meu resumo da manhã" traz também a agenda de hoje; "o que chegou no e-mail?", só os e-mails.
    if google_agenda.conectado() and not re.search(r"\be ?mails?\b|\bcheg|\binbox\b", _normalizar(text)):
        agora = datetime.now().astimezone()
        try:
            agenda = agenda_do_dia.formatar(agenda_do_dia.hoje(agora), [agora.date()])
        except google_agenda.ErroAgenda as e:
            agenda = mensagem_erro_agenda(e)
        response = f"{agenda}\n\n{response}"
    if not re.search(r"\be ?mails?\b|\bcheg|\binbox\b", _normalizar(text)):
        hoje = datetime.now().astimezone()
        tarefas = lembretes.do_periodo([hoje.date()], hoje)
        response = f"{tarefas}\n\n{response}" if tarefas else response
    # Só o pedido e o nome da ferramenta: nunca o conteúdo dos e-mails.
    _registrar_treino(text, contexto_curto_prazo, "ver_resumo_emails", {}, True, None, "executado")
    command_id = log_command(text, "local", response, source="resumo_emails")
    return {"route": "local", "source": "resumo_emails", "response": response, "command_id": command_id,
            "_fora_do_historico": "historico_resumo_omitido"}


def _aviso_de_conflito(novo: dict, eventos: list[dict] | None = None) -> str:
    """Uma linha com o que já está marcado nesse horário, ou "". Numa série, confere só a primeira vez."""
    if eventos is None:
        try:
            if not google_agenda.conectado():
                return ""
            eventos = google_agenda.listar_eventos(novo["inicio"], dias=(novo["fim"] - novo["inicio"]).days + 1)
        except google_agenda.ErroAgenda:
            return ""  # sem ler a agenda, a proposta segue sem o aviso
    outros = remarcar_evento.conflitos(novo, eventos)
    if not outros:
        return ""
    nomes = "; ".join(ferramentas.descrever_evento(e, i18n.locale_atual()) for e in outros[:MAX_OPCOES])
    return i18n.t("remarcar_conflito", outros=nomes) + "\n"


def _propor_evento(text: str, argumentos: dict, contexto_curto_prazo: str, conversation_id: str) -> dict:
    """Valida o pedido do modelo e guarda uma proposta. Nenhum evento é criado aqui."""
    agora = datetime.now().astimezone()
    # Daqui em diante (inclusive no registro de treino) vale a versão conferida com o pedido.
    argumentos = corrige_evento.corrigir(argumentos, text, agora, mes_primeiro=i18n.locale_atual() == "en")
    evento, motivo = ferramentas.validar_evento(argumentos, agora)
    if evento is None:
        _registrar_treino(text, contexto_curto_prazo, "criar_evento", argumentos, False, motivo, "invalido")
        response = i18n.t("evento_pedir_correcao", motivo=i18n.t(motivo))
        command_id = log_command(text, "local", response, source="acao_invalida")
        return {"route": "local", "source": "acao_invalida", "response": response, "command_id": command_id}

    descricao = ferramentas.descrever_evento(evento, i18n.locale_atual())
    registro_id = _registrar_treino(text, contexto_curto_prazo, "criar_evento", argumentos, True, None, "pendente")
    acao = acoes.propor(conversation_id, evento, descricao, registro_id)
    response = _aviso_de_conflito(evento) + i18n.t("evento_confirmar", descricao=descricao)
    command_id = log_command(text, "local", response, source="acao_proposta")
    return {"route": "local", "source": "acao_proposta", "response": response, "command_id": command_id,
            "acao_pendente": acao}


_ERROS_LEITURA_AGENDA = (
    (google_agenda.NaoConectado, "agenda_nao_conectada"),
    (google_agenda.TokenRevogado, "agenda_token_revogado"),
    (google_agenda.SemConexao, "agenda_sem_conexao"),
)
MAX_OPCOES = 5


# "Não vou mais no dentista", "a reunião com o João foi cancelada": só vale se o evento está na agenda.
_RE_CONTA_QUE_CAIU = re.compile(
    r"^\W*(?:zane\W+)?(?:(?:eu )?nao (?:vou|posso|consigo)(?: mais)?(?: poder)?(?: mais)? (?:ir )?(?:mais )?(?:n?[ao]s?|para?|pr[ao]|em) (?P<a>.+)"
    r"|nao vai (?:mais )?(?:ter|haver|rolar)(?: mais)? (?P<b>.+)|(?:cancelaram|desmarcaram) (?P<c>.+)"
    r"|(?P<d>(?:o|a|os|as|meu|minha) .{2,60}?) (?:(?:foi|esta|ficou|ta) (?:cancelad|desmarcad)[oa]s?|caiu|nao vai (?:mais )?(?:ter|acontecer|rolar)(?: mais)?))\W*$")


def _pedido_claro_de_desmarcar(text: str) -> bool:
    """O pedido diz o que desmarcar (ou que o evento caiu): não precisa do modelo."""
    if ferramentas.enderecos_em(text):
        return False
    normal = _normalizar(text)
    if _RE_PEDE_DESMARCAR.search(normal):
        # "Cancela tudo de amanhã": mostra o que há no dia.
        return bool(busca_evento.palavras(text) or (re.search(r"\btudo\b", normal) and busca_evento.dias_no_texto(text, datetime.now().date())))
    caiu = _RE_CONTA_QUE_CAIU.match(normal)
    return bool(caiu) and _evento_com_esse_nome(text, {"evento": next(g for g in caiu.groups() if g)})


def _serie_inteira(text: str, achados: list[dict]) -> dict | None:
    """"desmarca todas as academias": o evento que representa a série, se todos os achados são dela."""
    series = {e.get("serie") for e in achados}
    if len(series) != 1 or None in series or not re.search(r"\b(todas?|todos?|serie|sempre|all|every|series)\b", _normalizar(text)):
        return None
    return {**achados[0], "id": series.pop()}


def _opcoes(eventos: list[dict], locale: str) -> str:
    linhas = [f"• {ferramentas.descrever_evento(e, locale)}" for e in eventos[:MAX_OPCOES]]
    if len(eventos) > MAX_OPCOES:
        linhas.append(i18n.t("desmarcar_mais_opcoes", qtd=len(eventos) - MAX_OPCOES))
    return "\n".join(linhas)


def _propor_desmarcar(text: str, argumentos: dict | None, contexto_curto_prazo: str, conversation_id: str) -> dict:
    """Procura o evento na agenda e propõe apagá-lo. Nada é apagado aqui.

    `argumentos` None = o pedido não passou pelo modelo, então não vai para o registro de treino.
    """
    def registrar(valido: bool, motivo: str | None, desfecho: str) -> int | None:
        if argumentos is None:
            return None
        return _registrar_treino(text, contexto_curto_prazo, "desmarcar_evento", argumentos, valido, motivo, desfecho)

    def sem_proposta(motivo: str, response: str) -> dict:
        registrar(False, motivo, "invalido")
        command_id = log_command(text, "local", response, source="acao_invalida")
        return {"route": "local", "source": "acao_invalida", "response": response, "command_id": command_id}

    agora = datetime.now().astimezone()
    locale = i18n.locale_atual()
    titulo = (argumentos or {}).get("titulo")
    try:
        eventos = google_agenda.listar_eventos(agora)
    except google_agenda.ErroAgenda as e:
        return sem_proposta(type(e).__name__, mensagem_erro_agenda(e))

    situacao, achados = busca_evento.procurar(
        eventos, titulo if isinstance(titulo, str) else "", text, agora, mes_primeiro=locale == "en")
    serie = _serie_inteira(text, achados)
    if serie:
        situacao, achados = "um", [serie]
    if situacao == "varios":
        return sem_proposta("desmarcar_varios", i18n.t("desmarcar_varios", opcoes=_opcoes(achados, locale)))
    if situacao != "um":
        chave = "desmarcar_" + situacao
        return sem_proposta(chave, i18n.t(chave))

    evento = achados[0]
    descricao = ferramentas.descrever_evento(evento, locale)
    registro_id = registrar(True, None, "pendente")
    acao = acoes.propor(conversation_id, evento, descricao, registro_id, tipo="desmarcar_evento")
    response = i18n.t("desmarcar_confirmar", descricao=descricao)
    if serie:
        response = i18n.t("desmarcar_serie") + "\n" + response
    command_id = log_command(text, "local", response, source="acao_proposta")
    return {"route": "local", "source": "acao_proposta", "response": response, "command_id": command_id,
            "acao_pendente": acao}


def _evento_com_esse_nome(text: str, pedido: dict) -> bool:
    """O que a pessoa quer remarcar está na agenda, com todas as palavras que ela disse?"""
    nomes = busca_evento.palavras(pedido["evento"])
    if not nomes or re.search(r"\b(lembretes?|tarefas?|reminders?|tasks?)\b", _normalizar(text)):
        return False
    try:
        return any(nomes <= busca_evento.palavras(e["titulo"]) for e in google_agenda.listar_eventos(datetime.now().astimezone()))
    except google_agenda.ErroAgenda:
        return False


def _propor_remarcar(text: str, pedido: dict, conversation_id: str) -> dict | None:
    """Procura o evento e propõe o novo horário. None = era outro assunto ("passa o prazo para sexta")."""
    def sem_proposta(response: str) -> dict:
        command_id = log_command(text, "local", response, source="acao_invalida")
        return {"route": "local", "source": "acao_invalida", "response": response, "command_id": command_id}

    agora = datetime.now().astimezone()
    locale = i18n.locale_atual()
    try:
        eventos = google_agenda.listar_eventos(agora)
    except google_agenda.ErroAgenda as e:
        return sem_proposta(mensagem_erro_agenda(e)) if pedido["claro"] else None

    situacao, achados = remarcar_evento.achar(pedido, eventos, agora, mes_primeiro=locale == "en")
    if situacao == "varios":
        return sem_proposta(i18n.t("desmarcar_varios", opcoes=_opcoes(achados, locale)))
    if situacao != "um":
        return sem_proposta(i18n.t("remarcar_" + situacao)) if pedido["claro"] else None
    novo, motivo = remarcar_evento.novo_horario(pedido, achados[0], agora, mes_primeiro=locale == "en")
    if novo is None:
        return sem_proposta(i18n.t(motivo))

    descricao = ferramentas.descrever_evento(novo, locale)
    acao = acoes.propor(conversation_id, novo, descricao, None, tipo="remarcar_evento")
    response = i18n.t("remarcar_confirmar", antes=ferramentas.descrever_evento(achados[0], locale), descricao=descricao)
    response = _aviso_de_conflito(novo, eventos) + response
    command_id = log_command(text, "local", response, source="acao_proposta")
    return {"route": "local", "source": "acao_proposta", "response": response, "command_id": command_id,
            "acao_pendente": acao}


def _alega_acao_que_nao_fez(resposta: str) -> bool:
    normal = _normalizar(resposta)
    if _RE_PROMETE_LEMBRAR.search(normal):
        return True
    if _RE_ALEGA_ACAO_NO_PC.search(normal):
        return True
    return bool(_RE_ALEGA_ACAO.search(normal) and _RE_AGENDA_OU_EMAIL.search(normal))


def _resposta_erro_motor(text: str, erro: ErroMotorIA, motor: str | None = None) -> dict:
    """Registra a falha do motor e responde com o texto do motor que falhou (o do chat, se omitido)."""
    logger.warning(f"Motor de IA falhou ({type(erro).__name__}): {erro}")
    log_error("orchestrator.motor", type(erro).__name__, str(erro))
    response = mensagem_erro_motor(erro, motor)
    command_id = log_command(text, "local", response, source="erro_motor")
    return {"route": "local", "source": "erro_motor", "response": response, "command_id": command_id}


def _propor_email(text: str, argumentos: dict, contexto_curto_prazo: str, conversation_id: str) -> dict:
    """Guarda o rascunho do modelo como proposta. Nada é enviado aqui."""
    if not gmail_imap.configurado():
        response = i18n.t("gmail_nao_configurado")
        command_id = log_command(text, "local", response, source="acao_invalida")
        return {"route": "local", "source": "acao_invalida", "response": response, "command_id": command_id}

    try:
        historico = conversation.obter_historico_recente(conversation_id)
    except Exception as e:
        logger.warning(f"Não foi possível procurar o destinatário no histórico: {e}")
        historico = []
    anteriores = [m["content"] for m in historico if m["role"] == "usuario"]
    email = None
    para, motivo = ferramentas.destinatario(argumentos, text, anteriores)
    if para:
        try:
            rascunho = redator_email.escrever(text, historico, conversation_id, para)
            email, motivo = ferramentas.validar_email({"para": para, **rascunho})
        except redator_email.FaltaConteudo as e:
            motivo = e.chave
        except ErroMotorIA as e:
            # O redator pode usar outro motor que o do chat (Claude sem aceite -> Ollama).
            return _resposta_erro_motor(text, e, motor_ia.motor_para_emails())
    # O registro de treino nunca guarda o texto de um e-mail, nem os nossos.
    registrados = {"para": argumentos.get("para")}
    if email is None:
        _registrar_treino(text, contexto_curto_prazo, "escrever_email", registrados, False, motivo, "invalido")
        response = i18n.t(motivo)
        command_id = log_command(text, "local", response, source="acao_invalida")
        return {"route": "local", "source": "acao_invalida", "response": response, "command_id": command_id}

    registro_id = _registrar_treino(text, contexto_curto_prazo, "escrever_email", registrados, True, None, "pendente")
    descricao = i18n.t("email_descricao", para=email["para"], assunto=email["assunto"])
    acao = acoes.propor(conversation_id, email, descricao, registro_id, tipo="enviar_email")
    redator_email.lembrar(conversation_id, email)
    response = i18n.t("email_conferir", para=email["para"])
    if not config.get_setting("nome_usuario", ""):
        response += "\n" + i18n.t("email_dica_nome")
    command_id = log_command(text, "local", response, source="acao_proposta")
    return {"route": "local", "source": "acao_proposta", "response": response, "command_id": command_id,
            "acao_pendente": acao}


def _resolver(text: str, contexto_curto_prazo: str = "", conversation_id: str = None, origem: str = "texto",
              ao_receber=None) -> dict:

    # 0. Resposta a uma proposta de evento pendente - antes de tudo, e fora
    # do cache e da memória.
    resposta_acao = _resposta_a_acao_pendente(text, conversation_id, origem)
    if resposta_acao:
        return resposta_acao

    # 0.03 "desfaz" e "o 2", respondendo a uma ação do PC.
    resposta_pc = pc_chat.resposta_curta(text, conversation_id)
    if resposta_pc:
        return resposta_pc

    # 0.05 Lembretes e tarefas: locais, por código. Antes da agenda, para
    # "cancela o lembrete da luz" não ir procurar um evento no Google.
    # Menos "adia o dentista" com o dentista na agenda: aí é o evento, com confirmação.
    pedido_remarcar = remarcar_evento.ler(text) if conversation_id and motor_ia.e_local() else None
    e_da_agenda = bool(pedido_remarcar) and _evento_com_esse_nome(text, pedido_remarcar)
    resposta_lembrete = None if e_da_agenda else _lembretes(text)
    if resposta_lembrete:
        return resposta_lembrete

    # 0.07 "Guarda que eu não como carne", "o que você sabe sobre mim?": por código, no banco local.
    resposta_sobre = _sobre_voce(text)
    if resposta_sobre:
        return resposta_sobre

    # 0.1 Pedido claro para desmarcar um evento: o código acha sozinho, sem
    # esperar o modelo e sem risco de uma memória antiga responder no lugar.
    if conversation_id and motor_ia.e_local() and _pedido_claro_de_desmarcar(text):
        return _propor_desmarcar(text, None, contexto_curto_prazo, conversation_id)

    # 0.15 Remarcar ("passa o dentista para sexta às 15h"): sem isso o modelo criava
    # um segundo evento e deixava o antigo na agenda.
    if pedido_remarcar:
        resposta_remarcar = _propor_remarcar(text, pedido_remarcar, conversation_id)
        if resposta_remarcar:
            return resposta_remarcar

    # 0.2 Pergunta sobre a agenda ("o que tenho amanhã?", "quando é o dentista?"):
    # também por código. O 3B não chama ferramenta para isso e inventa horários.
    if motor_ia.e_local():
        resposta_agenda = _ver_agenda(text)
        if resposta_agenda:
            return resposta_agenda

    # 1. Comando de configuração explícito - resolvido 100% localmente
    set_match = SET_PATTERN.search(text)
    if set_match and not set_match.group(1).startswith("_"):
        return _aplicar_configuracao(text, set_match.group(1), set_match.group(2).strip(), "config_set")

    get_match = GET_PATTERN.search(text)
    if get_match:
        return _ler_configuracao(text, get_match.group(1), "config_get")

    # 2. Cache de respostas exatas (perguntas idênticas recentes) - mais
    # barato e instantâneo que a busca por similaridade na memória.
    # Pergunta pessoal com fatos guardados vai sempre ao modelo: a resposta antiga pode
    # ser de antes de a pessoa corrigir ou apagar um fato.
    # Pedido de ação no PC também: "abre o Firefox" não pode virar uma lembrança.
    pedido_pc = pc_chat.pula_cache_e_memoria(text)
    pessoal = pedido_pc or sobre_voce.pergunta_pessoal(text)
    cache_hit = None if pessoal else response_cache.get_cached(text)
    if cache_hit:
        response = cache_hit["resposta"]
        metadata_cache = dict(cache_hit.get("metadata") or {})
        # Chaves internas do cache (resposta aprovada com 👍): ficam no log, não na resposta.
        memoria_do_cache = metadata_cache.pop("memory_id", None)
        metadata_cache.pop("origem", None)
        command_id = log_command(text, "local", response, source="cache_hit", memory_id=memoria_do_cache,
                                 fonte=metadata_cache.get("fonte"))
        return {
            "route": "local",
            "source": "cache_hit",
            "response": response,
            "command_id": command_id,
            **metadata_cache,
        }

    # 3. Consulta a memória já existente (limiar ajustado automaticamente por feedback)
    limiar = float(config.get_setting("limiar_memoria", "0.2"))
    qtd_contexto = int(config.get_setting("memoria_contexto_qtd", "3"))
    known = []
    try:
        known = memory.recall(text, n_results=qtd_contexto)
    except MemoriaPreparando:
        logger.info("Memória ainda em preparo, seguindo sem ela.")
    except Exception as e:
        # Memória vetorial indisponível (ex: sem internet na primeira execução
        # e o modelo de embeddings ainda não foi baixado). O Zane degrada com
        # elegância: segue sem memória em vez de quebrar o pipeline.
        logger.warning(f"Memória vetorial indisponível, seguindo sem ela: {e}")
        log_error("orchestrator.memory_recall", type(e).__name__, str(e))

    relevant = [] if pessoal else [m for m in known if m["distance"] < limiar]

    if relevant:
        best = relevant[0]
        response = best["text"]
        fonte_memoria = fonte_consulta.da_memoria(best.get("metadata") or {})
        command_id = log_command(
            text, "local", response, source="memory_hit", memory_id=best["id"], fonte=fonte_memoria
        )
        return {
            "route": "local",
            "source": "memory_hit",
            "response": response,
            "memory_hit": True,
            "command_id": command_id,
            "fonte": fonte_memoria,
        }

    # 4. A regex não reconheceu nada e a memória não sabe - tenta uma
    # classificação leve (e cacheada) via motor de IA para pegar comandos de
    # configuração ditos de forma natural ("pode trocar o nome pra Jarvis?").
    # Só age se o motor apontar uma configuração que existe e não é protegida.
    if not pedido_pc and config.recurso_ligado("roteamento_inteligente_ativo"):
        classificacao = intent_router.classificar_intencao(text)
        if classificacao["intencao"] == "config_set" and classificacao.get("valor") is not None:
            return _aplicar_configuracao(text, classificacao["chave"], classificacao["valor"], "config_set_ia")
        if classificacao["intencao"] == "config_get":
            return _ler_configuracao(text, classificacao["chave"], "config_get_ia")

    # 5. Decide se recorre ao motor de IA
    usar_motor = config.get_setting("usar_ia_externa", "true") == "true"
    if not usar_motor:
        response = i18n.t("no_route_resposta")
        command_id = log_command(text, "local", response, source="no_route")
        return {"route": "local", "source": "no_route", "response": response, "command_id": command_id}

    if motor_ia.motor_atual() == "claude" and not external_ai.chave_configurada():
        response = i18n.t("claude_sem_chave_resposta")
        command_id = log_command(text, "local", response, source="claude_sem_chave")
        return {"route": "local", "source": "claude_sem_chave", "response": response, "command_id": command_id}
    # Motor externo (o Claude, pago): a resposta é confiável o bastante para ir
    # direto à memória e conta no limite diário. Motor local, não.
    motor_externo = not motor_ia.e_local()
    route, source, origem = ("external", "external", "ia_externa") if motor_externo else ("local", "ia_local", "ia_local")

    context_partes = []
    if contexto_curto_prazo:
        context_partes.append(f"{i18n.t('contexto_historico_label')}:\n{contexto_curto_prazo}")
    conhecimento_partes = []
    # Só vai para o contexto o que tem a ver com a pergunta: a busca sempre
    # devolve as N mais próximas, mesmo sem relação nenhuma, e um modelo
    # local pequeno tende a responder ao contexto em vez da pergunta.
    limiar_contexto = float(config.get_setting("limiar_contexto_memoria", "0.4"))
    conhecimento = [m for m in known if m["distance"] < limiar_contexto]
    if conhecimento:
        conhecimento_partes.append(f"{i18n.t('contexto_conhecimento_label')}:\n" + "\n".join(m["text"] for m in conhecimento))
    sobre_a_pessoa = sobre_voce.contexto(motor_ia.e_local())
    if sobre_a_pessoa:
        conhecimento_partes.insert(0, sobre_a_pessoa)
    context = "\n\n".join(context_partes + conhecimento_partes)
    # No chat com ferramentas o histórico vai como turnos de conversa, não no texto.
    context_chat = "\n\n".join(conhecimento_partes)

    # 5.1 Limite diário de custo - só faz sentido para o Claude, que é pago.
    # Os motores locais rodam no PC e não têm custo por chamada.
    limite_dia = int(config.get_setting("limite_chamadas_externas_dia", "0"))
    if motor_externo and limite_dia > 0:
        usadas_hoje = contar_chamadas_externas_hoje()
        if usadas_hoje >= limite_dia:
            response = i18n.t("limite_custo_atingido", limite=limite_dia, usadas=usadas_hoje)
            command_id = log_command(text, "local", response, source="limite_custo_atingido")
            return {
                "route": "local",
                "source": "limite_custo_atingido",
                "response": response,
                "command_id": command_id,
            }

    pesquisa_web = config.get_setting("pesquisa_web_ativa", "false") == "true"

    pesquisa_info = {}
    com_ferramentas = not pesquisa_web
    trechos = []
    try:
        if com_ferramentas:
            # 5.15 Fonte de consulta (Wikipédia): o trecho vai na mensagem, junto do
            # conhecimento, nunca no system (o Ollama reaproveita o prefixo).
            trechos = fonte_consulta.consultar(text)
            if trechos:
                context_chat = "\n\n".join(p for p in (context_chat, fonte_consulta.bloco_contexto(trechos, text)) if p)
            # 5.2 Chat com ferramentas, em qualquer motor. Sem chamada, o texto
            # segue como rascunho. Com a auto-crítica ligada o texto ainda vai
            # ser revisado: o rascunho não pode aparecer no painel.
            adaptador = motor_ia.adaptador()
            historico = _historico_chat(conversation_id) if contexto_curto_prazo else []
            tools = ferramentas_do_chat()
            aviso_pc = pc_chat.aviso_para_o_modelo(text)
            def _conversar():
                prompt = "\n\n".join(p for p in (_prompt_chat(text, context_chat), aviso_pc) if p)
                if ao_receber is not None and not config.recurso_ligado("autocritica_ativa"):
                    return adaptador.conversar_stream(prompt, system_chat(), tools, ao_receber,
                                                      historico=historico)
                return adaptador.conversar(prompt, system_chat(), tools, historico=historico)

            try:
                resposta_modelo = _conversar()
            except RespostaVazia:
                logger.info("Resposta vazia do motor; tentando mais uma vez.")
                resposta_modelo = _conversar()
            chamada = (resposta_modelo["chamadas"] or [None])[0]
            if chamada and chamada["nome"] == "ver_resumo_emails":
                return _ver_resumo_emails(text, contexto_curto_prazo)
            if chamada and chamada["nome"] == "criar_evento":
                return _propor_evento(text, chamada["argumentos"], contexto_curto_prazo, conversation_id)
            if chamada and chamada["nome"] == "desmarcar_evento":
                return _propor_desmarcar(text, chamada["argumentos"], contexto_curto_prazo, conversation_id)
            if chamada and chamada["nome"] == "escrever_email":
                return _propor_email(text, chamada["argumentos"], contexto_curto_prazo, conversation_id)
            if chamada and chamada["nome"] in pc_conferir.NOMES and pc_chat.ativo():
                return pc_chat.executar(chamada["nome"], chamada["argumentos"], text, conversation_id)
            draft_response = resposta_modelo["conteudo"]
            if not draft_response:
                # Só chamou uma ferramenta que não existe, sem texto nenhum.
                raise ErroMotorIA(f"Ferramenta desconhecida: {chamada['nome'] if chamada else '?'}")
        else:
            try:
                pesquisa = web_research.pesquisar_e_concluir(text)
                draft_response = pesquisa.get("resposta") or i18n.t("pesquisa_sem_info")
                pesquisa_info = {
                    "confianca": pesquisa.get("confianca"),
                    "fontes_concordam": pesquisa.get("fontes_concordam"),
                    "qtd_fontes": len(pesquisa.get("fontes", [])),
                    "observacao_pesquisa": pesquisa.get("observacao"),
                }
            except RuntimeError:
                # SEARCH_API_KEY não configurada - segue com o motor, sem busca
                draft_response = motor_ia.perguntar(text, context=context)
    except ErroMotorIA as e:
        # Falha do motor (qualquer um): mensagem que diz o que fazer. Com motor
        # local, nunca recorre ao Claude.
        return _resposta_erro_motor(text, e)
    except Exception as e:
        # Qualquer outra falha de rede/API é registrada para diagnóstico, e o
        # usuário recebe uma resposta clara em vez de um erro 500 genérico.
        logger.error(f"Falha ao chamar o motor de IA/pesquisa para comando: {text[:200]!r}", exc_info=True)
        log_error("orchestrator.external", type(e).__name__, str(e))
        response = i18n.t("erro_externo_resposta")
        command_id = log_command(text, "local", response, source="erro_externo")
        return {"route": "local", "source": "erro_externo", "response": response, "command_id": command_id}

    revisado = False
    response = draft_response
    if config.recurso_ligado("autocritica_ativa"):
        try:
            critique = self_critique.review_response(text, draft_response, context=context)
            response = critique["final_response"]
            revisado = critique["revisado"]
        except Exception as e:
            # A revisão é um extra: se falhar, o rascunho já é uma resposta válida.
            logger.warning(f"Auto-crítica falhou, entregando o rascunho: {e}")
            log_error("orchestrator.autocritica", type(e).__name__, str(e))

    # Texto do modelo nunca executa nada: se ele diz que executou, a pessoa é avisada.
    if _alega_acao_que_nao_fez(response):
        response = f"{response}\n\n{i18n.t('aviso_nada_foi_feito')}"
        source = "ia_local_sem_acao" if not motor_externo else source

    # Linha "Segundo a Wikipédia": só se o texto final (depois da autocrítica) usou o trecho.
    fonte = fonte_consulta.fonte_usada(response, text, trechos)

    # 6. Aprende com o resultado (já revisado) - guarda no cache e na memória local.
    # Resposta do modelo local só é guardada depois de um 👍 (ver
    # self_improvement.record_feedback): o 3B erra fatos com confiança, e um
    # erro guardado voltaria como "lembrança" sem passar pelo modelo.
    new_memory_id = None
    memoria_pendente = False
    if motor_externo:
        metadata = {"origem": origem, "pergunta": text, "revisado_por_autocritica": revisado}
        metadata.update(pesquisa_info)
        metadata.update(fonte_consulta.para_memoria(fonte))
        try:
            response_cache.set_cached(text, response, metadata={**pesquisa_info, **({"fonte": fonte} if fonte else {})})
        except Exception as e:
            logger.warning(f"Não foi possível salvar no cache de respostas: {e}")
            log_error("orchestrator.cache_set", type(e).__name__, str(e))
        try:
            new_memory_id = memory.remember(response, metadata=metadata, pergunta=text)
        except MemoriaPreparando:
            memoria_pendente = True
        except Exception as e:
            memoria_pendente = True
            # Mesmo que a memória esteja indisponível, a resposta já obtida não
            # deve se perder - ela entra na memória no próximo preparo.
            logger.warning(f"Não foi possível salvar na memória vetorial: {e}")
            log_error("orchestrator.memory_remember", type(e).__name__, str(e))

    command_id = log_command(text, route, response, source=source, memory_id=new_memory_id,
                             usou_historico=bool(contexto_curto_prazo),
                             modelo=_modelo_em_uso(),
                             memoria_pendente=memoria_pendente, fonte=fonte)

    return {
        "route": route,
        "source": source,
        "response": response,
        "command_id": command_id,
        "revisado_por_autocritica": revisado,
        "fonte": fonte,
        **pesquisa_info,
    }
