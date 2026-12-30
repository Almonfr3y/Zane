"""
Configurações do Zane.

Atende ao requisito: "Zane deve poder alterar as próprias configurações
diretamente por comando de voz". Qualquer configuração lida ou escrita aqui
fica no banco local (SQLite) - nenhuma chamada externa é necessária para
ler ou alterar settings.
"""
import re

from app.database import get_connection
from app.relogio import agora_utc

# Configurações padrão do Zane. Adicione novas chaves aqui conforme o
# projeto evoluir (ex: volume_voz, idioma, modo_economia, etc).
DEFAULT_SETTINGS = {
    "nome": "Zane",
    "nome_usuario": "",               # nome de quem usa o Zane: assina os e-mails (vazio = sem assinatura)
    "idioma": "pt-BR",
    "modo_resposta": "voz_e_texto",   # voz_e_texto | apenas_texto | apenas_voz
    "usar_ia_externa": "true",        # permite desligar a delegação externa
    "limite_confianca_local": "0.6",  # reservado para decisões futuras de delegação
    "limiar_memoria": "0.2",          # distância de cosseno máxima p/ aceitar resposta de memória (ajustado por feedback)
    "autocritica_ativa": "auto",      # auto | true | false - revisa a resposta antes de entregar (auto: só com o Claude)
    "limiar_contexto_memoria": "0.4",  # distância máxima p/ uma memória entrar no contexto da IA (sem relação = fora)
    "memoria_contexto_qtd": "3",      # qtd de memórias enviadas como contexto p/ IA externa (ajustado por estratégia)
    "pesquisa_web_ativa": "false",    # se "true", usa busca na web + síntese de fontes em vez de só a IA externa
    "limite_chamadas_externas_dia": "0",  # 0 = sem limite; protege contra custo descontrolado de API
    "cache_ttl_minutos": "60",        # cache de respostas exatas repetidas (0 = desativado)
    "memoria_curto_prazo_qtd_mensagens": "6",  # mensagens recentes da conversa atual incluídas como contexto (0 = desativado)
    "roteamento_inteligente_ativo": "auto",  # auto | true | false - IA reconhece comandos de config ditos de forma natural (auto: só com o Claude)
    "motor_ia": "ollama",             # ollama (IA local, padrão) | openai_compativel (LM Studio etc.) | claude (exige ANTHROPIC_API_KEY)
    "modelo_ollama": "qwen3:4b-instruct",  # modelo usado pelo Ollama quando motor_ia=ollama
    "ollama_manter_carregado_min": "30",  # minutos que o modelo fica na RAM após o último uso (-1 = sempre, 0 = padrão do Ollama)
    "openai_url": "http://localhost:1234/v1",  # endereço do servidor compatível com OpenAI (motor_ia=openai_compativel)
    "openai_modelo": "",              # modelo usado no servidor compatível com OpenAI ("" = ainda não escolhido)
    "openai_ferramentas": "",         # "" (não testado) | sim | nao - se o modelo compatível aceita ferramentas
    "privacidade_claude_aceita": "false",  # true | false - aviso de privacidade do Claude aceito (libera e-mails no Claude)
    "resumo_email_ativo": "true",     # true | false - resumo diário dos e-mails da aba Principal
    "resumo_email_horario": "06:00",  # HH:MM (hora local) do resumo diário
    "resumo_email_max": "20",         # máximo de e-mails resumidos por vez (1 a 50)
    "convites_automaticos": "false",  # true | false - põe na agenda, sem confirmar, as reuniões recebidas por e-mail
    "convites_intervalo_min": "15",   # minutos entre as checagens de convites (5 a 120)
    "aviso_compromisso_min": "10",    # minutos de antecedência do aviso de compromisso (0 = desligado, até 120)
    "acoes_pc_ativas": "true",        # true | false - abrir, buscar, mover e instalar no computador pelo chat (só Linux)
    "fonte_consulta": "modelo",       # modelo | wikipedia_offline | wikipedia_online - consulta antes de responder
    "fonte_zim_arquivo": "",          # caminho do .zim da Wikipédia ("" = nenhum)
    "fonte_online_aceita": "false",   # true | false - aviso de privacidade da Wikipédia online aceito
}

FONTES_VALIDAS = ("modelo", "wikipedia_offline", "wikipedia_online")

MOTORES_VALIDOS = ("ollama", "openai_compativel", "claude")

# Trocar o modelo ou o servidor compatível com OpenAI zera `openai_ferramentas`.
CHAVES_QUE_ZERAM_FERRAMENTAS = ("openai_modelo", "openai_url")

# Recursos que fazem uma chamada extra ao motor por pergunta. Em "auto",
# ficam ligados com o Claude e desligados com o Ollama: num PC sem GPU cada
# chamada extra ao modelo local custa de 20 a 60 s (teste manual, dez/2026).
RECURSOS_AUTO = ("autocritica_ativa", "roteamento_inteligente_ativo")
VALORES_RECURSO_AUTO = ("auto", "true", "false")


# Chaves internas (começam com "_"): guardadas no mesmo lugar, mas não
# aparecem para o usuário nem podem ser alteradas por comando.
VERSAO_MEMORIA_ATUAL = "2"


def ensure_defaults():
    """Garante que toda configuração padrão exista no banco e aplica migrações."""
    with get_connection() as conn:
        _migrar_motor_ia(conn)
        for key, value in DEFAULT_SETTINGS.items():
            row = conn.execute("SELECT 1 FROM settings WHERE key = ?", (key,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (key, value, agora_utc().isoformat()),
                )
        conn.commit()
    _migrar_limiar_memoria()
    _migrar_recursos_auto()


def _migrar_motor_ia(conn):
    """
    Quem já usava o Zane com o Claude continua no Claude ao atualizar: só uma
    instalação nova (banco sem configurações) ou sem chave vai para o Ollama.
    """
    from app.external_ai import chave_configurada  # import local: external_ai também depende de config
    if conn.execute("SELECT 1 FROM settings WHERE key = 'motor_ia'").fetchone():
        return
    instalacao_antiga = conn.execute("SELECT 1 FROM settings LIMIT 1").fetchone() is not None
    if instalacao_antiga and chave_configurada():
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES ('motor_ia', 'claude', ?)",
            (agora_utc().isoformat(),),
        )


def _migrar_limiar_memoria():
    """
    A versão 2 da memória mede distância de cosseno com outro modelo, então o
    limiar antigo (outra escala) não vale mais: volta ao padrão uma única vez.
    """
    if get_setting("_versao_memoria") == VERSAO_MEMORIA_ATUAL:
        return
    _gravar("limiar_memoria", DEFAULT_SETTINGS["limiar_memoria"])
    _gravar("_versao_memoria", VERSAO_MEMORIA_ATUAL)


def _migrar_recursos_auto():
    """
    Antes da versão 1.1.0 o padrão era "true". Uma única vez, "true" vira
    "auto" (igual ao "true" com o Claude); "false" escolhido é mantido.
    """
    if get_setting("_recursos_auto") == "1":
        return
    for chave in RECURSOS_AUTO:
        if get_setting(chave) == "true":
            _gravar(chave, "auto")
    _gravar("_recursos_auto", "1")


def recurso_ligado(chave: str) -> bool:
    """Diz se a auto-crítica ou o roteador inteligente rodam agora, seguindo o motor no "auto"."""
    valor = get_setting(chave, "auto")
    if valor == "auto":
        return get_setting("motor_ia", "ollama") == "claude"
    return valor == "true"


def normalizar_url_openai(valor: str) -> str:
    """Tira espaços e barra final, acrescenta /v1 se faltar; só aceita http(s).

    Quem cola o endpoint inteiro (".../v1/chat/completions") fica só com a base.
    """
    url = str(valor).strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[:-len("/chat/completions")].rstrip("/")
    if not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", url):
        raise ValueError(f"Endereço inválido: '{valor}'. Use http:// ou https:// (ex: http://localhost:1234/v1).")
    if not url.endswith("/v1"):
        url += "/v1"
    return url


def get_setting(key: str, default: str = None) -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def get_all_settings() -> dict:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows if not r["key"].startswith("_")}


def set_setting(key: str, value: str) -> dict:
    if key.startswith("_"):
        raise ValueError(f"'{key}' é uma configuração interna e não pode ser alterada.")
    if key == "idioma":
        from app.i18n import normalizar_locale  # import local: i18n também importa config
        value = normalizar_locale(value)
    if key == "nome_usuario":
        value = " ".join(str(value).split())  # uma linha só: vai no remetente do e-mail
        if len(value) > 80 or re.search(r"[<>\"@\[\]]", value):
            raise ValueError(f"Valor inválido para {key}. Use só o seu nome, com até 80 letras.")
    if key == "motor_ia":
        value = str(value).strip().lower()
        if value not in MOTORES_VALIDOS:
            raise ValueError(
                f"Valor inválido para motor_ia: '{value}'. Use {' ou '.join(MOTORES_VALIDOS)}."
            )
    if key == "openai_url":
        value = normalizar_url_openai(value)
    if key == "openai_ferramentas":
        value = str(value).strip().lower()
        if value not in ("", "sim", "nao"):
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use sim, nao ou vazio.")
    if key == "fonte_consulta":
        value = str(value).strip().lower()
        if value not in FONTES_VALIDAS:
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use {', '.join(FONTES_VALIDAS)}.")
    if key in ("privacidade_claude_aceita", "fonte_online_aceita", "acoes_pc_ativas"):
        value = str(value).strip().lower()
        if value not in ("true", "false"):
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use true ou false.")
    if key in RECURSOS_AUTO:
        value = str(value).strip().lower()
        if value not in VALORES_RECURSO_AUTO:
            raise ValueError(
                f"Valor inválido para {key}: '{value}'. Use {', '.join(VALORES_RECURSO_AUTO)}."
            )
    if key == "convites_automaticos":
        value = str(value).strip().lower()
        if value not in ("true", "false"):
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use true ou false.")
        if value == "true" and get_setting(key) != "true":
            _gravar("_convites_ultimo_uid", "")  # só valem os e-mails que chegarem de agora em diante
    if key == "convites_intervalo_min":
        texto = str(value).strip()
        if not re.fullmatch(r"\d{1,3}", texto) or not 5 <= int(texto) <= 120:
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use minutos de 5 a 120.")
        value = str(int(texto))
    if key == "aviso_compromisso_min":
        texto = str(value).strip()
        if not re.fullmatch(r"\d{1,3}", texto) or int(texto) > 120:
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use minutos de 0 (desligado) a 120.")
        value = str(int(texto))
    if key == "resumo_email_ativo":
        value = str(value).strip().lower()
        if value not in ("true", "false"):
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use true ou false.")
    if key == "resumo_email_horario":
        value = str(value).strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use HH:MM (ex: 06:00).")
    if key == "ollama_manter_carregado_min":
        texto = str(value).strip()
        if not re.fullmatch(r"-1|\d{1,4}", texto) or int(texto) > 1440:
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use minutos de 0 a 1440, ou -1 para sempre.")
        value = str(int(texto))
    if key == "resumo_email_max":
        texto = str(value).strip()
        if not re.fullmatch(r"\d{1,3}", texto) or not 1 <= int(texto) <= 50:
            raise ValueError(f"Valor inválido para {key}: '{value}'. Use um número de 1 a 50.")
        value = str(int(texto))
    if key in CHAVES_QUE_ZERAM_FERRAMENTAS and value != get_setting(key):
        # Outro modelo ou outro servidor: o teste de ferramentas antigo não vale mais.
        _gravar("openai_ferramentas", "")
    return _gravar(key, value)


def _gravar(key: str, value: str) -> dict:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), agora_utc().isoformat()),
        )
        conn.commit()
    return {"key": key, "value": value}
