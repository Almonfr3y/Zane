"""
Orquestrador do Zane.

Esta é a peça central: recebe um comando (texto, vindo de voz ou de texto
direto), decide se resolve sozinho (configurações, cache, memória já
conhecida) ou se precisa recorrer a uma IA externa, e sempre guarda o
resultado na memória local antes de responder.

Fluxo:
  1. É um comando de configuração? -> resolve local, no banco SQLite.
  2. É uma pergunta IDÊNTICA a uma recente (cache)? -> responde na hora,
     sem gastar nada, sem nem consultar a memória vetorial.
  3. Já existe conhecimento PARECIDO na memória (busca por similaridade)?
     -> usa isso.
  4. Ainda assim precisa de raciocínio externo? -> chama a IA externa,
     incluindo o histórico recente DESTA conversa como contexto (memória
     de curto prazo) - só se 'usar_ia_externa' estiver habilitado.
  5. Guarda o resultado no cache, na memória e no histórico da conversa,
     e responde.
"""
import re
import logging
from app import config, memory, external_ai, self_critique, web_research, response_cache, conversation, i18n, intent_router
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


def handle_command(text: str, conversation_id: str = None) -> dict:
    """
    Ponto de entrada público. Gerencia o conversation_id (gera um novo se
    não vier nenhum) e o histórico de curto prazo em torno da resolução
    real do comando, feita em _resolver().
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

    resultado = _resolver(text, contexto_curto_prazo)

    try:
        conversation.adicionar_mensagem(conversation_id, "usuario", text)
        conversation.adicionar_mensagem(conversation_id, "zane", resultado.get("response", ""))
    except Exception as e:
        logger.warning(f"Não foi possível salvar no histórico de conversa: {e}")
        log_error("orchestrator.conversation_save", type(e).__name__, str(e))

    resultado["conversation_id"] = conversation_id
    return resultado


def _resolver(text: str, contexto_curto_prazo: str = "") -> dict:

    # 1. Comando de configuração - resolvido 100% localmente
    set_match = SET_PATTERN.search(text)
    if set_match and not set_match.group(1).startswith("_"):
        key, value = set_match.group(1), set_match.group(2).strip()
        result = config.set_setting(key, value)
        response = i18n.t("config_set_resposta", key=result["key"], value=result["value"])
        command_id = log_command(text, "local", response, source="config_set")
        return {"route": "local", "source": "config_set", "response": response, "command_id": command_id}

    get_match = GET_PATTERN.search(text)
    if get_match:
        key = get_match.group(1)
        value = config.get_setting(key, i18n.t("config_valor_nao_definido"))
        response = i18n.t("config_get_resposta", key=key, value=value)
        command_id = log_command(text, "local", response, source="config_get")
        return {"route": "local", "source": "config_get", "response": response, "command_id": command_id}

    # 1.1 A regex não reconheceu nada - tenta uma classificação leve (e
    # cacheada) via IA para pegar comandos de configuração ditos de forma
    # natural ("pode trocar o nome pra Jarvis?"). Só age se a IA apontar
    # uma chave de configuração que realmente existe.
    if config.get_setting("roteamento_inteligente_ativo", "true") == "true":
        classificacao = intent_router.classificar_intencao(text)
        if classificacao["intencao"] == "config_set" and classificacao.get("valor") is not None:
            result = config.set_setting(classificacao["chave"], classificacao["valor"])
            response = i18n.t("config_set_resposta", key=result["key"], value=result["value"])
            command_id = log_command(text, "local", response, source="config_set_ia")
            return {"route": "local", "source": "config_set_ia", "response": response, "command_id": command_id}
        if classificacao["intencao"] == "config_get":
            key = classificacao["chave"]
            value = config.get_setting(key, i18n.t("config_valor_nao_definido"))
            response = i18n.t("config_get_resposta", key=key, value=value)
            command_id = log_command(text, "local", response, source="config_get_ia")
            return {"route": "local", "source": "config_get_ia", "response": response, "command_id": command_id}

    # 2. Cache de respostas exatas (perguntas idênticas recentes) - mais
    # barato e instantâneo que a busca por similaridade na memória.
    cache_hit = response_cache.get_cached(text)
    if cache_hit:
        response = cache_hit["resposta"]
        command_id = log_command(text, "local", response, source="cache_hit")
        return {
            "route": "local",
            "source": "cache_hit",
            "response": response,
            "command_id": command_id,
            **cache_hit.get("metadata", {}),
        }

    # 3. Consulta a memória já existente (limiar ajustado automaticamente por feedback)
    limiar = float(config.get_setting("limiar_memoria", "0.2"))
    qtd_contexto = int(config.get_setting("memoria_contexto_qtd", "3"))
    known = []
    try:
        known = memory.recall(text, n_results=qtd_contexto)
    except Exception as e:
        # Memória vetorial indisponível (ex: sem internet na primeira execução
        # e o modelo de embeddings não foi pré-cacheado na imagem). O Zane
        # degrada com elegância: segue sem memória em vez de quebrar o pipeline.
        logger.warning(f"Memória vetorial indisponível, seguindo sem ela: {e}")
        log_error("orchestrator.memory_recall", type(e).__name__, str(e))

    relevant = [m for m in known if m["distance"] < limiar]

    if relevant:
        best = relevant[0]
        response = best["text"]
        command_id = log_command(
            text, "local", response, source="memory_hit", memory_id=best["id"]
        )
        return {
            "route": "local",
            "source": "memory_hit",
            "response": response,
            "memory_hit": True,
            "command_id": command_id,
        }

    # 4. Decide se delega para IA externa
    usar_externa = config.get_setting("usar_ia_externa", "true") == "true"
    if not usar_externa:
        response = i18n.t("no_route_resposta")
        command_id = log_command(text, "local", response, source="no_route")
        return {"route": "local", "source": "no_route", "response": response, "command_id": command_id}

    context_partes = []
    if contexto_curto_prazo:
        context_partes.append(f"{i18n.t('contexto_historico_label')}:\n{contexto_curto_prazo}")
    if known:
        context_partes.append(f"{i18n.t('contexto_conhecimento_label')}:\n" + "\n".join(m["text"] for m in known))
    context = "\n\n".join(context_partes)

    # 4.1 Limite diário de custo - protege o CLIENTE contra conta descontrolada de API
    limite_dia = int(config.get_setting("limite_chamadas_externas_dia", "0"))
    if limite_dia > 0:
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

    pesquisa_info = {}
    try:
        if config.get_setting("pesquisa_web_ativa", "false") == "true":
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
                # SEARCH_API_KEY não configurada - cai de volta para a IA externa sem busca
                draft_response = external_ai.ask_external_ai(text, context=context)
        else:
            draft_response = external_ai.ask_external_ai(text, context=context)
    except Exception as e:
        # Qualquer falha de rede/API aqui é registrada para diagnóstico, e o
        # usuário recebe uma resposta clara em vez de um erro 500 genérico.
        logger.error(f"Falha ao chamar IA externa/pesquisa para comando: {text[:200]!r}", exc_info=True)
        log_error("orchestrator.external", type(e).__name__, str(e))
        response = i18n.t("erro_externo_resposta")
        command_id = log_command(text, "local", response, source="erro_externo")
        return {"route": "local", "source": "erro_externo", "response": response, "command_id": command_id}

    revisado = False
    response = draft_response
    if config.get_setting("autocritica_ativa", "true") == "true":
        critique = self_critique.review_response(text, draft_response, context=context)
        response = critique["final_response"]
        revisado = critique["revisado"]

    # 5. Aprende com o resultado (já revisado) - guarda no cache e na memória local
    metadata = {"origem": "ia_externa", "pergunta": text, "revisado_por_autocritica": revisado}
    metadata.update(pesquisa_info)

    try:
        response_cache.set_cached(text, response, metadata=pesquisa_info)
    except Exception as e:
        logger.warning(f"Não foi possível salvar no cache de respostas: {e}")
        log_error("orchestrator.cache_set", type(e).__name__, str(e))

    new_memory_id = None
    try:
        new_memory_id = memory.remember(response, metadata=metadata, pergunta=text)
    except Exception as e:
        # Mesmo que a memória esteja indisponível, a resposta já obtida não
        # deve se perder - só não fica salva para consulta futura.
        logger.warning(f"Não foi possível salvar na memória vetorial: {e}")
        log_error("orchestrator.memory_remember", type(e).__name__, str(e))

    command_id = log_command(text, "external", response, source="external", memory_id=new_memory_id)

    return {
        "route": "external",
        "source": "external",
        "response": response,
        "command_id": command_id,
        "revisado_por_autocritica": revisado,
        **pesquisa_info,
    }
