"""
Servidor do Zane - roda inteiramente no seu computador/servidor.

Endpoints:
  POST /command          -> envia um comando de texto, o Zane decide o que fazer
  GET  /settings         -> lista todas as configurações atuais
  POST /settings         -> altera uma configuração diretamente (sem precisar de voz)
  POST /memory/search    -> busca na memória de conhecimento do Zane
  GET  /health           -> verifica se o servidor está de pé (não exige licença/API key)
  GET  /license-status   -> verifica o status da licença (não exige API key)

Todos os outros endpoints exigem:
  1. O header 'X-API-Key' com a chave definida em API_KEY no .env
  2. Só com ZANE_EXIGIR_LICENCA=1: uma licença válida em LICENSE_KEY no .env
"""
from dotenv import load_dotenv
load_dotenv()

from datetime import datetime, timedelta
import os
import sys
import re
import threading
import time
from contextlib import asynccontextmanager
import logging
import traceback
from fastapi import FastAPI, HTTPException, Depends, Header, Request, File, Form, UploadFile
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse, Response, StreamingResponse
import json
import queue
import html as _html
from fastapi.staticfiles import StaticFiles
from app import config, external_ai, ia_local, motor_ia, motor_openai, memory, modelo_memoria, self_improvement, self_modification, licensing, rate_limit, web_research, response_cache, conversation, voice, i18n, env_arquivo, gmail_imap, resumo_email, agendador, aviso_compromisso, google_agenda, acoes, agenda_do_dia, convites, lembretes, sobre_voce, fonte_download, fonte_zim, pc_chat, pc_instalar
from app.auth import exigir_api_key
from app.erros_motor import ErroMotorIA
from app.logging_config import setup_logging, instalar_filtro_callback_google
from app.database import (
    init_db, get_strategy_log, contar_chamadas_externas_hoje,
    log_error, contar_erros_24h, get_recent_errors, get_connection,
)
from app import orchestrator
from app.orchestrator import handle_command, mensagem_erro_motor
from app.self_improvement import record_feedback
from app.models import (
    CommandRequest, CommandResponse, SettingUpdate, FeedbackRequest,
    ProposeChangeRequest, GenerateChangeRequest, ApproveChangeRequest, RejectChangeRequest,
    RevertChangeRequest, ResearchResponse, ConversationClearRequest, EmailEditado, FatoNovo, LembreteNovo, LembreteAdiar, LembreteAvisado, CompromissoAvisado,
)

setup_logging()
logger = logging.getLogger("zane")

VERSAO = "1.5.0"
START_TIME = time.time()

@asynccontextmanager
async def lifespan(_app):
    startup()
    agendador.iniciar()
    orchestrator.aquecer_motor_em_segundo_plano()
    modelo_memoria.preparar_em_segundo_plano(memory.pasta_modelos(), self_improvement.concluir_preparo_da_memoria)
    yield


instalar_filtro_callback_google()  # code/state do OAuth nunca vão para o access log

app = FastAPI(
    title="Zane",
    description="Agente de IA pessoal - roda no seu próprio servidor",
    lifespan=lifespan,
)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

ROTAS_LIVRES_DE_LICENCA = {"/health", "/license-status", "/", "/setup", "/setup-info", "/docs", "/openapi.json", "/redoc"}
PREFIXOS_LIVRES = ("/static",)
# O painel consulta o progresso do download a cada 2 s: sem esta exceção, só
# essa consulta gastaria metade do limite padrão de 60 requisições por minuto.
ROTAS_LIVRES_DE_LIMITE = {"/health", "/ollama/status", "/memoria/status", "/pc/instalacao"}
ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")


def startup():
    init_db()
    config.ensure_defaults()

    # Auto-gera API_KEY se ainda não foi definida (primeiro start)
    api_key_env = os.getenv("API_KEY", "").strip()
    if not api_key_env:
        import secrets
        api_key_gerada = secrets.token_urlsafe(32)
        # Salva no .env para persistir entre reinícios
        try:
            env_arquivo.gravar("API_KEY", api_key_gerada, ENV_PATH)
            app.state.api_key_gerada = api_key_gerada
            logger.info("API_KEY gerada automaticamente e salva no .env")
        except Exception as e:
            os.environ["API_KEY"] = api_key_gerada
            app.state.api_key_gerada = api_key_gerada
            logger.warning(f"API_KEY gerada mas não foi possível salvar no .env: {e}")
    else:
        app.state.api_key_gerada = None

    limite_env = os.getenv("LIMITE_CHAMADAS_EXTERNAS_DIA")
    if limite_env is not None:
        config.set_setting("limite_chamadas_externas_dia", limite_env)

    removidas = response_cache.limpar_cache_expirado()
    if removidas:
        logger.info(f"Cache: {removidas} entrada(s) expirada(s) removida(s) no startup.")

    resultado = licensing.verificar_licenca_do_ambiente()
    app.state.licenca = resultado
    if resultado.get("exigida") is False:
        logger.info("Licença não exigida.")
    elif resultado["valida"]:
        logger.info(f"Licença válida - cliente: {resultado['cliente']}")
        if resultado.get("aviso_expiracao"):
            logger.warning(
                f"Licença expira em {resultado['dias_restantes']} dia(s) - "
                f"renove com o vendedor antes do vencimento para evitar interrupção."
            )
    else:
        logger.warning(
            f"Licença inválida ({resultado['motivo']}). A API ficará bloqueada até "
            f"configurar LICENSE_KEY corretamente no .env."
        )


@app.exception_handler(Exception)
async def tratar_erro_nao_esperado(request: Request, exc: Exception):
    """
    Captura qualquer erro não tratado, registra com stack trace completo
    (no log e no banco, para aparecer em /diagnostics) e responde de forma
    genérica - sem expor detalhes internos ao cliente.
    """
    logger.error(f"Erro não tratado em {request.url.path}: {exc}", exc_info=True)
    log_error(request.url.path, type(exc).__name__, traceback.format_exc())
    return JSONResponse(
        status_code=500,
        content={"detail": "Erro interno - já registrado nos logs do Zane para diagnóstico."},
    )


@app.middleware("http")
async def aplicar_limite_de_uso(request: Request, call_next):
    if request.url.path in ROTAS_LIVRES_DE_LIMITE or request.url.path.startswith(PREFIXOS_LIVRES):
        return await call_next(request)

    origem = request.client.host if request.client else "desconhecido"
    if not rate_limit.permitido(origem):
        return JSONResponse(
            status_code=429,
            content={"detail": "Limite de requisições excedido. Aguarde um pouco antes de tentar novamente."},
        )
    return await call_next(request)


@app.middleware("http")
async def checar_licenca(request: Request, call_next):
    if request.url.path in ROTAS_LIVRES_DE_LICENCA or request.url.path.startswith(PREFIXOS_LIVRES):
        return await call_next(request)

    # Revalida a cada requisição (verificação criptográfica offline é da
    # ordem de microssegundos) - assim a licença expira de fato no momento
    # certo, mesmo num servidor que fique de pé por dias sem reiniciar.
    licenca = licensing.verificar_licenca_do_ambiente()
    app.state.licenca = licenca
    if not licenca.get("valida"):
        return JSONResponse(
            status_code=402,
            content={
                "detail": "Licença inválida ou ausente.",
                "motivo": (licenca or {}).get("motivo", "LICENSE_KEY não configurada"),
            },
        )
    return await call_next(request)


@app.get("/health")
def health():
    return {"status": "ok", "agente": config.get_setting("nome", "Zane"), "versao": VERSAO}


def _anthropic_configurada() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY", "").strip())


@app.get("/setup-info")
def setup_info():
    """
    Estado da primeira abertura: qual motor está escolhido, se ele está pronto
    (Ollama rodando com o modelo baixado, ou chave do Claude salva) e a API_KEY
    gerada no primeiro start. Não requer autenticação - é chamado pela tela de
    boas-vindas. Nunca devolve a chave da Anthropic, só se ela existe.
    """
    motor = motor_ia.motor_atual()
    status_ollama = ia_local.status()
    anthropic_ok = _anthropic_configurada()
    pronto = bool(motor_ia.adaptador().estado()["pronto"])
    return {
        "motor_ia": motor,
        "motor_pronto": pronto,
        "primeiro_start": not pronto,
        "ollama": status_ollama,
        "anthropic_configurada": anthropic_ok,
        "api_key_gerada": getattr(app.state, "api_key_gerada", None),
    }


@app.post("/setup")
async def setup(dados: dict, x_api_key: str = Header(default="")):
    """
    Salva a ANTHROPIC_API_KEY no .env. A primeira chave entra sem
    autenticação (tela de boas-vindas). Trocar uma chave já salva exige a
    chave de acesso local, para nenhum outro processo do PC trocá-la.
    """
    if _anthropic_configurada():
        await exigir_api_key(x_api_key)

    anthropic_key = (dados.get("anthropic_api_key") or "").strip()
    # Formato estrito: a chave vai para uma linha do .env, então quebra de
    # linha ou espaço permitiriam injetar outras variáveis (ex: OLLAMA_URL).
    if not re.fullmatch(r"sk-[A-Za-z0-9_\-]+", anthropic_key):
        raise HTTPException(status_code=400, detail="Chave da Anthropic inválida. Deve começar com 'sk-'.")

    try:
        env_arquivo.gravar("ANTHROPIC_API_KEY", anthropic_key, ENV_PATH)
        external_ai._client = None  # a próxima chamada usa a chave nova
        app.state.api_key_gerada = None  # não mostrar mais no painel
        logger.info("ANTHROPIC_API_KEY configurada pelo painel.")
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Não foi possível salvar: {e}")


# Campo do corpo -> (variável do .env, validador que devolve o valor limpo ou None)
def _senha_app(v: str):
    v = re.sub(r"\s+", "", v)
    return v if re.fullmatch(r"[a-zA-Z]{16}", v) else None


_CREDENCIAIS = {
    "gmail_endereco": ("GMAIL_ENDERECO", lambda v: v.strip() if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v.strip()) else None),
    "gmail_senha_app": ("GMAIL_SENHA_APP", _senha_app),
    "google_client_id": ("GOOGLE_CLIENT_ID", lambda v: v.strip() if re.fullmatch(r"\S+\.apps\.googleusercontent\.com", v.strip()) else None),
    "google_client_secret": ("GOOGLE_CLIENT_SECRET", lambda v: v.strip() if re.fullmatch(r"\S+", v.strip()) else None),
}


def _resultado_acao(resultado: dict):
    if resultado["status"] == "nao_encontrada":
        raise HTTPException(status_code=404, detail=resultado["response"])
    return resultado


@app.post("/acoes/{acao_id}/confirmar", dependencies=[Depends(exigir_api_key)])
def confirmar_acao(acao_id: str, email: EmailEditado | None = None):
    return _resultado_acao(acoes.confirmar(acao_id, email.model_dump() if email else None))


@app.post("/acoes/{acao_id}/cancelar", dependencies=[Depends(exigir_api_key)])
def cancelar_acao(acao_id: str):
    return _resultado_acao(acoes.cancelar(acao_id))


@app.get("/pc/instalacao", dependencies=[Depends(exigir_api_key)])
def pc_instalacao():
    """A instalação de aplicativo em andamento, ou a última desde que o Zane abriu."""
    return pc_instalar.andamento()


@app.post("/pc/movimentos/{movimento_id}/desfazer", dependencies=[Depends(exigir_api_key)])
def pc_desfazer(movimento_id: int):
    desfeito, response = pc_chat.desfazer(movimento_id)
    return {"desfeito": desfeito, "response": response}


@app.post("/credenciais", dependencies=[Depends(exigir_api_key)])
def salvar_credenciais(dados: dict):
    """Grava no .env as credenciais do Gmail e do Google enviadas (subconjunto). Valida tudo antes de gravar."""
    validados = []
    for campo, (variavel, validar) in _CREDENCIAIS.items():
        if campo not in dados:
            continue
        valor = dados[campo]
        limpo = validar(valor) if isinstance(valor, str) else None
        if limpo is None:
            raise HTTPException(status_code=400, detail=i18n.t(f"credencial_{campo}_invalido"))
        validados.append((variavel, limpo))
    try:
        for variavel, limpo in validados:
            env_arquivo.gravar(variavel, limpo, ENV_PATH)
    except Exception:
        logger.warning("Falha ao gravar credenciais no .env")
        raise HTTPException(status_code=500, detail=i18n.t("credencial_nao_salva"))
    if any(campo.startswith("gmail_") for campo in dados):
        # As credenciais já foram gravadas e continuam gravadas mesmo se o teste falhar.
        try:
            gmail_imap.testar_conexao()
        except gmail_imap.CredenciaisInvalidas:
            raise HTTPException(status_code=400, detail=i18n.t("gmail_erro_credenciais"))
        except gmail_imap.ImapDesligado:
            raise HTTPException(status_code=400, detail=i18n.t("gmail_erro_imap_desligado"))
        except gmail_imap.SemConexao:
            raise HTTPException(status_code=400, detail=i18n.t("gmail_erro_sem_conexao"))
        except gmail_imap.ErroGmail:
            raise HTTPException(status_code=400, detail=i18n.t("gmail_erro_sem_conexao"))
    return {"status": "ok"}


@app.get("/resumo-email/ultimo", dependencies=[Depends(exigir_api_key)])
def resumo_email_ultimo():
    """O resumo de e-mails mais recente (ok ou erro), ou {} se ainda não houve nenhum."""
    return resumo_email.ultimo() or {}


@app.post("/resumo-email/gerar", status_code=202, dependencies=[Depends(exigir_api_key)])
def resumo_email_gerar():
    """Dispara a geração do resumo numa thread; 409 se já houver uma em andamento."""
    if resumo_email.em_andamento():
        raise HTTPException(status_code=409, detail=i18n.t("resumo_email_em_andamento"))
    threading.Thread(target=resumo_email.gerar, daemon=True).start()
    return {"status": "iniciado"}


@app.get("/google/conectar", dependencies=[Depends(exigir_api_key)])
def google_conectar(request: Request):
    """Devolve a URL de consentimento do Google (o painel abre no navegador)."""
    if not (os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip()):
        raise HTTPException(status_code=400, detail=i18n.t("google_cliente_nao_configurado"))
    return {"url": google_agenda.url_de_consentimento(str(request.base_url) + "google/callback")}


@app.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    """
    Volta do navegador depois do consentimento. Sem X-API-Key (quem chama é
    o navegador, vindo do Google); a proteção é o `state` de uso único.
    """
    def pagina(titulo: str, texto: str, status: int):
        corpo = (
            "<!doctype html><html><head><meta charset=\"utf-8\"><title>Zane</title></head>"
            f"<body style=\"font-family:sans-serif;max-width:32rem;margin:4rem auto\">"
            f"<h2>{_html.escape(titulo)}</h2><p>{_html.escape(texto)}</p></body></html>"
        )
        return HTMLResponse(corpo, status_code=status)

    if error:
        # nunca ecoa o texto vindo da query: só mensagens do i18n
        chave = "google_callback_negado" if error == "access_denied" else "google_callback_falhou"
        return pagina(i18n.t("google_callback_erro_titulo"), i18n.t(chave), 400)
    try:
        google_agenda.concluir(code, state, str(request.base_url) + "google/callback")
    except ValueError:
        return pagina(i18n.t("google_callback_erro_titulo"), i18n.t("google_callback_state_invalido"), 400)
    except google_agenda.ErroAgenda:
        return pagina(i18n.t("google_callback_erro_titulo"), i18n.t("google_callback_falhou"), 502)
    return pagina(i18n.t("google_callback_ok_titulo"), i18n.t("google_callback_ok_texto"), 200)


@app.get("/agenda/hoje", dependencies=[Depends(exigir_api_key)])
def agenda_hoje():
    """Compromissos de hoje, lidos da agenda na hora (cartão "Resumo da manhã")."""
    if not google_agenda.conectado():
        return {"conectada": False, "eventos": [], "erro": None}
    try:
        eventos = agenda_do_dia.hoje(datetime.now().astimezone())
    except google_agenda.ErroAgenda as e:
        return {"conectada": google_agenda.conectado(), "eventos": [], "erro": orchestrator.mensagem_erro_agenda(e)}
    return {"conectada": True, "erro": None,
            "eventos": [{"titulo": e["titulo"] or i18n.t("agenda_sem_titulo"), "inicio": e["inicio"].isoformat(),
                         "fim": e["fim"].isoformat(), "dia_inteiro": e["dia_inteiro"]} for e in eventos]}


@app.get("/agenda/avisos", dependencies=[Depends(exigir_api_key)])
def agenda_para_avisar():
    """Compromissos que estão para começar e ainda não foram avisados. O desktop confirma em /avisado."""
    return aviso_compromisso.para_avisar(datetime.now().astimezone())


@app.post("/agenda/avisos/avisado", dependencies=[Depends(exigir_api_key)])
def agenda_avisado(aviso: CompromissoAvisado):
    return {"marcado": aviso_compromisso.marcar_avisado(aviso.id, aviso.inicio)}


@app.get("/convites", dependencies=[Depends(exigir_api_key)])
def convites_recentes():
    """Reuniões recebidas por e-mail nos últimos dias: as adicionadas à agenda e as que ficaram de fora."""
    return convites.recentes()


@app.post("/convites/{convite_id}/desfazer", dependencies=[Depends(exigir_api_key)])
def convite_desfazer(convite_id: int):
    try:
        convite = convites.desfazer(convite_id)
    except google_agenda.ErroAgenda as e:
        raise HTTPException(status_code=502, detail=orchestrator.mensagem_erro_agenda(e))
    if convite is None:
        raise HTTPException(status_code=404, detail=i18n.t("convite_nao_existe"))
    return convite


@app.get("/lembretes", dependencies=[Depends(exigir_api_key)])
def lembretes_abertos():
    """Lembretes e tarefas em aberto, dos atrasados aos sem data."""
    return lembretes.abertos(datetime.now().astimezone())


@app.get("/lembretes/avisos", dependencies=[Depends(exigir_api_key)])
def lembretes_para_avisar():
    """Os que venceram e ainda não foram avisados. O desktop avisa e confirma em /avisado."""
    return lembretes.para_avisar(datetime.now().astimezone())


@app.post("/lembretes", status_code=201, dependencies=[Depends(exigir_api_key)])
def lembrete_novo(novo: LembreteNovo):
    lembrete, erro = lembretes.criar_da_frase(novo.texto, datetime.now().astimezone())
    if erro:
        raise HTTPException(status_code=400, detail=i18n.t(erro))
    return lembrete


def _lembrete_ou_404(lembrete):
    if lembrete is None:
        raise HTTPException(status_code=404, detail=i18n.t("lembrete_nao_existe"))
    return lembrete


@app.post("/lembretes/{lembrete_id}/feito", dependencies=[Depends(exigir_api_key)])
def lembrete_feito(lembrete_id: int):
    return _lembrete_ou_404(lembretes.concluir(lembrete_id, datetime.now().astimezone()))


@app.post("/lembretes/{lembrete_id}/adiar", dependencies=[Depends(exigir_api_key)])
def lembrete_adiar(lembrete_id: int, pedido: LembreteAdiar):
    agora = datetime.now().astimezone()
    return _lembrete_ou_404(lembretes.adiar(lembrete_id, agora + timedelta(minutes=pedido.minutos), True, agora))


@app.post("/lembretes/{lembrete_id}/avisado", dependencies=[Depends(exigir_api_key)])
def lembrete_avisado(lembrete_id: int, aviso: LembreteAvisado):
    return {"marcado": lembretes.marcar_avisado(lembrete_id, aviso.quando)}


@app.delete("/lembretes/{lembrete_id}", dependencies=[Depends(exigir_api_key)])
def lembrete_apagar(lembrete_id: int):
    return _lembrete_ou_404(lembretes.apagar(lembrete_id))


@app.get("/sobre-voce", dependencies=[Depends(exigir_api_key)])
def sobre_voce_listar():
    """O que a pessoa pediu para guardar sobre ela."""
    return sobre_voce.todos()


@app.post("/sobre-voce", status_code=201, dependencies=[Depends(exigir_api_key)])
def sobre_voce_guardar(novo: FatoNovo):
    r = sobre_voce.guardar(novo.texto)
    if r["situacao"] in ("segredo", "longo", "cheio"):
        raise HTTPException(status_code=400, detail=i18n.t(f"sobre_{r['situacao']}", limite=sobre_voce.MAX_TEXTO))
    return r


@app.delete("/sobre-voce/{fato_id}", dependencies=[Depends(exigir_api_key)])
def sobre_voce_apagar(fato_id: int):
    if not sobre_voce.apagar(fato_id):
        raise HTTPException(status_code=404, detail=i18n.t("sobre_nao_achei"))
    return {"apagado": True}


@app.post("/google/desconectar", dependencies=[Depends(exigir_api_key)])
def google_desconectar():
    google_agenda.desconectar()
    return {"status": "desconectado"}


@app.get("/credenciais/estado", dependencies=[Depends(exigir_api_key)])
def estado_credenciais():
    """Quais credenciais estão configuradas. Nunca devolve segredos."""
    endereco = os.getenv("GMAIL_ENDERECO", "").strip()
    return {
        "gmail_configurado": bool(endereco and os.getenv("GMAIL_SENHA_APP", "").strip()),
        "gmail_endereco": endereco or None,
        "google_cliente_configurado": bool(
            os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
        ),
        "google_agenda_conectada": google_agenda.conectado(),
    }


@app.get("/ollama/status", dependencies=[Depends(exigir_api_key)])
def ollama_status():
    """Estado do Ollama, do modelo e do download (o painel consulta a cada 2 s)."""
    return ia_local.status()


@app.get("/motor/modelos", dependencies=[Depends(exigir_api_key)])
def motor_modelos(motor: str | None = None):
    """Modelos que o motor oferece (o atual, se `motor` for omitido). Servidor fora = lista vazia."""
    if motor is not None and motor not in motor_ia.MOTORES:
        raise HTTPException(status_code=422, detail=f"Motor inválido: {motor}. Use um de: {', '.join(motor_ia.MOTORES)}.")
    try:
        return {"modelos": motor_ia.adaptador(motor).listar_modelos()}
    except Exception:
        return {"modelos": []}


@app.post("/motor/testar", dependencies=[Depends(exigir_api_key)])
def motor_testar():
    """Testa o servidor compatível com OpenAI configurado: conexão, modelos e suporte a ferramentas.

    Servidor fora não é erro de HTTP: a tela mostra a falha e nada é gravado.
    Sem modelo escolhido, só lista os modelos (para a pessoa escolher um).
    """
    try:
        modelos = motor_openai.listar_modelos()
        aceita = motor_openai.testar_ferramentas()
    except motor_openai.SemModeloEscolhido:
        return {"conectou": True, "ferramentas": "", "modelos": modelos}
    except Exception as e:
        # Só o tipo: a mensagem pode trazer o endereço ou a resposta do servidor.
        logger.warning(f"Teste do servidor compatível com OpenAI falhou ({type(e).__name__}).")
        return {"conectou": False, "ferramentas": "", "modelos": []}
    return {"conectou": True, "ferramentas": "sim" if aceita else "nao", "modelos": modelos}


@app.post("/ollama/baixar-modelo", dependencies=[Depends(exigir_api_key)])
def ollama_baixar_modelo():
    """Começa a baixar o modelo configurado em segundo plano. Não abre um segundo download."""
    return ia_local.baixar_modelo()


# ---------- Fonte de consulta (Wikipédia) ----------
# Docs: docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md

@app.get("/fonte/status", dependencies=[Depends(exigir_api_key)])
def fonte_status():
    arquivo = config.get_setting("fonte_zim_arquivo", "")
    return {
        "fonte_consulta": config.get_setting("fonte_consulta", "modelo"),
        "fonte_zim_arquivo": arquivo,
        "arquivo_existe": bool(arquivo) and os.path.isfile(arquivo),
        "online_aceita": config.get_setting("fonte_online_aceita", "false") == "true",
        "download": fonte_download.status(),
    }


@app.post("/fonte/escolher", dependencies=[Depends(exigir_api_key)])
def fonte_escolher(dados: dict):
    """Escolhe a fonte. A online só com o aviso de privacidade aceito nesta mesma chamada (ou antes)."""
    fonte = str(dados.get("fonte", ""))
    if fonte not in config.FONTES_VALIDAS:
        raise HTTPException(status_code=400, detail=f"Fonte inválida: {fonte!r}.")
    if fonte == "wikipedia_online":
        if dados.get("aceito_online") is True:
            config.set_setting("fonte_online_aceita", "true")
        elif config.get_setting("fonte_online_aceita", "false") != "true":
            raise HTTPException(status_code=400, detail="Aceite o aviso de privacidade da Wikipédia online.")
    config.set_setting("fonte_consulta", fonte)
    return fonte_status()


@app.post("/fonte/baixar", dependencies=[Depends(exigir_api_key)])
def fonte_baixar(dados: dict):
    variante = str(dados.get("variante", ""))
    if variante not in fonte_download.VARIANTES:
        raise HTTPException(status_code=400, detail=f"Variante inválida: {variante!r}.")
    return fonte_download.iniciar(variante)


@app.post("/fonte/cancelar", dependencies=[Depends(exigir_api_key)])
def fonte_cancelar():
    fonte_download.cancelar()
    return {"status": "ok"}


@app.post("/fonte/usar-arquivo", dependencies=[Depends(exigir_api_key)])
def fonte_usar_arquivo(dados: dict):
    """Usa um .zim que a pessoa já tem no computador."""
    caminho = os.path.expanduser(str(dados.get("caminho", "")).strip())
    if not caminho.endswith(".zim") or not os.path.isfile(caminho) or not fonte_zim.arquivo_valido(caminho):
        raise HTTPException(status_code=400, detail="Esse caminho não é um arquivo .zim da Wikipédia que abra.")
    config.set_setting("fonte_zim_arquivo", caminho)
    config.set_setting("fonte_consulta", "wikipedia_offline")
    return fonte_status()


@app.get("/fonte/artigo/{caminho:path}")
def fonte_artigo(caminho: str):
    """Artigo (e o CSS dele) do arquivo da Wikipédia, para o link "Segundo a Wikipédia".

    Sem chave: abre no navegador, e o conteúdo é a Wikipédia pública. O sandbox
    impede qualquer script do arquivo de rodar na origem do painel.
    """
    achado = fonte_zim.item(config.get_setting("fonte_zim_arquivo", ""), caminho)
    if achado is None:
        raise HTTPException(status_code=404, detail="Artigo não encontrado.")
    conteudo, tipo = achado
    return Response(content=conteudo, media_type=tipo or "application/octet-stream",
                    headers={"Content-Security-Policy": "sandbox", "Cache-Control": "no-cache",
                             "X-Content-Type-Options": "nosniff"})


@app.get("/memoria/status", dependencies=[Depends(exigir_api_key)])
def memoria_status():
    """Preparo do modelo da memória na primeira abertura (o painel mostra o progresso)."""
    return modelo_memoria.status()


@app.get("/")
def painel():
    """Painel web do Zane - onboarding sem fricção, sem precisar de curl/terminal."""
    # no-cache: o navegador pode guardar a página, mas confere com o servidor
    # a cada abertura; sem isso o Electron mostrava o painel antigo por horas.
    return FileResponse(os.path.join(STATIC_DIR, "index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/license-status")
def license_status():
    return licensing.verificar_licenca_do_ambiente()


@app.post("/command", response_model=CommandResponse, dependencies=[Depends(exigir_api_key)])
def command(req: CommandRequest):
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="Texto do comando vazio.")
    result = handle_command(req.text, conversation_id=req.conversation_id)
    return result


TIMEOUT_STREAM_S = 360


@app.post("/command/stream", dependencies=[Depends(exigir_api_key)])
def command_stream(req: CommandRequest):
    """Como /command, mas em NDJSON: {"tipo": "pedaco", "texto"} enquanto o
    motor de IA escreve e, no fim, {"tipo": "fim", "resultado": <o JSON de
    /command>} — ou {"tipo": "erro", "detail"} se algo inesperado quebrar."""
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="Texto do comando vazio.")
    fila = queue.Queue()

    def trabalhar():
        try:
            resultado = orchestrator.handle_command(
                req.text, conversation_id=req.conversation_id,
                ao_receber=lambda texto: fila.put({"tipo": "pedaco", "texto": texto}),
            )
            fila.put({"tipo": "fim", "resultado": CommandResponse(**resultado).model_dump()})
        except Exception as exc:
            logger.error(f"Erro não tratado em /command/stream: {exc}", exc_info=True)
            log_error("/command/stream", type(exc).__name__, traceback.format_exc())
            fila.put({"tipo": "erro", "detail": "Erro interno - já registrado nos logs do Zane para diagnóstico."})

    threading.Thread(target=trabalhar, name="command-stream", daemon=True).start()

    def linhas():
        while True:
            try:
                # Folga sobre o timeout do Ollama (300 s): se o trabalho sumir
                # sem entregar o fim, a conexão não fica pendurada para sempre.
                item = fila.get(timeout=TIMEOUT_STREAM_S)
            except queue.Empty:
                item = {"tipo": "erro", "detail": "Tempo esgotado esperando a resposta."}
            yield json.dumps(item, ensure_ascii=False) + "\n"
            if item["tipo"] != "pedaco":
                return

    return StreamingResponse(linhas(), media_type="application/x-ndjson")


@app.post("/conversation/clear", dependencies=[Depends(exigir_api_key)])
def conversation_clear(req: ConversationClearRequest):
    """Limpa o histórico de uma conversa específica (ex: botão 'Nova conversa' no painel)."""
    removidas = conversation.limpar_conversa(req.conversation_id)
    return {"status": "ok", "mensagens_removidas": removidas}


@app.get("/settings", dependencies=[Depends(exigir_api_key)])
def get_settings():
    todas = config.get_all_settings()
    if sys.platform != "linux":
        todas.pop("acoes_pc_ativas", None)  # as ações do PC só existem no Linux
    return todas


@app.post("/settings", dependencies=[Depends(exigir_api_key)])
def update_setting(update: SettingUpdate):
    try:
        resultado = config.set_setting(update.key, update.value)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if resultado["key"] in orchestrator.CHAVES_QUE_REAQUECEM:
        orchestrator.aquecer_motor_em_segundo_plano()
    return resultado


@app.post("/memory/search", dependencies=[Depends(exigir_api_key)])
def search_memory(req: CommandRequest):
    try:
        results = memory.recall(req.text, n_results=5)
    except modelo_memoria.MemoriaPreparando as e:
        raise HTTPException(status_code=503, detail=str(e))
    return {"results": results}


@app.post("/research", response_model=ResearchResponse, dependencies=[Depends(exigir_api_key)])
def research(req: CommandRequest):
    """
    Pesquisa explícita na web: busca múltiplas fontes, compara o que dizem
    entre si, e retorna uma conclusão com nível de confiança e a lista de
    fontes usadas. Requer SEARCH_API_KEY configurada no .env.
    """
    if not req.text or not req.text.strip():
        raise HTTPException(status_code=400, detail="Texto da pesquisa vazio.")
    try:
        return web_research.pesquisar_e_concluir(req.text)
    except ErroMotorIA as e:
        raise HTTPException(status_code=503, detail=mensagem_erro_motor(e))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/voice-status")
def voice_status():
    """
    Verifica se o Whisper está disponível para comandos de voz.
    Não requer API key — o painel usa para decidir se mostra o botão de microfone.
    """
    disponivel = voice.whisper_disponivel()
    return {
        "disponivel": disponivel,
        "modelo": voice.modelo_configurado() if disponivel else None,
        "instrucao": (
            None if disponivel else
            "Para ativar voz: pip install openai-whisper && sudo apt install ffmpeg"
        ),
    }


@app.post("/voice-command", dependencies=[Depends(exigir_api_key)])
async def voice_command(
    audio: UploadFile = File(...),
    conversation_id: str = Form(default=None),
):
    """
    Recebe um arquivo de áudio (gravado pelo painel ou qualquer cliente),
    transcreve com Whisper local, processa o texto normalmente pelo
    orquestrador, e retorna a resposta em texto (o painel fala em voz alta
    usando a Web Speech API do navegador — sem TTS no servidor).
    """
    if not voice.whisper_disponivel():
        raise HTTPException(
            status_code=503,
            detail="Whisper não está instalado no servidor. Instale com: pip install openai-whisper",
        )

    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Arquivo de áudio vazio.")

    try:
        texto = voice.transcribe_audio(audio_bytes, filename=audio.filename or "audio.webm")
    except Exception as e:
        logger.error(f"Erro na transcrição de voz: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Erro na transcrição: {e}")

    if not texto:
        return {"texto_transcrito": "", "response": "", "route": "local", "source": "voz_vazia"}

    # origem="voz": a transcrição pode ouvir "sim" errado, então voz não confirma eventos.
    resultado = handle_command(texto, conversation_id=conversation_id, origem="voz")
    resultado["texto_transcrito"] = texto
    return resultado


@app.post("/feedback", dependencies=[Depends(exigir_api_key)])
def feedback(req: FeedbackRequest):
    """
    Avalia uma resposta anterior do Zane (rating: 1 bom, -1 ruim, 0 neutro).
    Isso alimenta o ciclo de auto-aprimoramento: ajusta a confiança da
    memória usada, recalibra o limiar de quando confiar na memória, e
    dispara a análise de ajuste de estratégia.
    """
    return record_feedback(req.command_id, req.rating)


@app.get("/strategy-log", dependencies=[Depends(exigir_api_key)])
def strategy_log():
    """Histórico de mudanças de estratégia que o próprio Zane decidiu fazer."""
    return {"mudancas": get_strategy_log()}


@app.get("/usage", dependencies=[Depends(exigir_api_key)])
def usage():
    """Acompanhamento de custo: quantas chamadas à IA externa já foram feitas hoje."""
    limite = int(config.get_setting("limite_chamadas_externas_dia", "0"))
    usadas = contar_chamadas_externas_hoje()
    return {
        "chamadas_externas_hoje": usadas,
        "limite_diario": limite if limite > 0 else None,
        "limite_atingido": limite > 0 and usadas >= limite,
    }


def _tamanho_pasta_mb(caminho: str) -> float:
    total = 0
    for raiz, _, arquivos in os.walk(caminho):
        for nome in arquivos:
            try:
                total += os.path.getsize(os.path.join(raiz, nome))
            except OSError:
                pass
    return round(total / (1024 * 1024), 2)


@app.get("/diagnostics", dependencies=[Depends(exigir_api_key)])
def diagnostics():
    """
    Saúde da instância: uptime, se o banco e a memória estão acessíveis,
    espaço em disco usado, e quantos erros aconteceram nas últimas 24h.
    Pensado para você (vendedor/dono) verificar a instância sem precisar
    acessar o servidor do cliente diretamente.
    """
    db_ok = True
    modo_banco = None
    try:
        config.get_setting("nome")
        with get_connection() as conn:
            modo_banco = conn.execute("PRAGMA journal_mode").fetchone()[0]
    except Exception:
        db_ok = False

    memory_ok = True
    try:
        memory.get_collection()
    except Exception:
        memory_ok = False

    return {
        "versao": VERSAO,
        "uptime_segundos": round(time.time() - START_TIME, 1),
        "banco_de_dados_ok": db_ok,
        "banco_de_dados_modo": modo_banco,  # "wal" = concorrência melhorada
        "memoria_vetorial_ok": memory_ok,
        "disco_usado_mb": _tamanho_pasta_mb("./data"),
        "erros_ultimas_24h": contar_erros_24h(),
        "licenca": licensing.verificar_licenca_do_ambiente(),
        "ollama": ia_local.status(),
    }


@app.get("/diagnostics/errors", dependencies=[Depends(exigir_api_key)])
def diagnostics_errors():
    """Lista os últimos erros registrados (tratados ou não), mais recentes primeiro."""
    return {"erros": get_recent_errors()}


@app.get("/cache/stats", dependencies=[Depends(exigir_api_key)])
def cache_stats():
    """Quantas respostas estão em cache agora, e por quanto tempo cada uma vale."""
    return response_cache.estatisticas()


@app.post("/cache/clear", dependencies=[Depends(exigir_api_key)])
def cache_clear():
    """Limpa entradas expiradas do cache (ou tudo, se o cache estiver desativado)."""
    removidas = response_cache.limpar_cache_expirado()
    return {"status": "ok", "entradas_removidas": removidas}


# --- Auto-modificação de código: propor/testar é automático, aplicar exige humano ---

@app.post("/self-modify/generate", dependencies=[Depends(exigir_api_key)])
def self_modify_generate(req: GenerateChangeRequest):
    """O Zane redige uma proposta de mudança de código a partir de uma instrução. Não aplica nada."""
    try:
        return self_modification.generate_change_proposal(req.file_path, req.instruction)
    except self_modification.RequerClaude:
        raise HTTPException(status_code=409, detail=i18n.t("auto_modificacao_requer_claude"))


@app.post("/self-modify/propose", dependencies=[Depends(exigir_api_key)])
def self_modify_propose(req: ProposeChangeRequest):
    """Você mesmo envia o conteúdo de uma mudança para ser testada em sandbox. Não aplica nada."""
    return self_modification.propose_change(req.file_path, req.new_content, req.description)


@app.get("/self-modify/pending", dependencies=[Depends(exigir_api_key)])
def self_modify_pending():
    """Lista mudanças propostas aguardando revisão/aprovação humana."""
    return {"pendentes": self_modification.list_pending_changes()}


@app.get("/self-modify/{change_id}", dependencies=[Depends(exigir_api_key)])
def self_modify_detail(change_id: int):
    """Detalhe de uma proposta específica, incluindo o diff completo."""
    change = self_modification.get_change(change_id)
    if not change:
        raise HTTPException(status_code=404, detail="Mudança não encontrada.")
    return change


@app.post("/self-modify/approve", dependencies=[Depends(exigir_api_key)])
def self_modify_approve(req: ApproveChangeRequest):
    """
    ÚNICO endpoint que aplica uma mudança de código de fato.
    Exige 'approved_by' explícito - é o ponto de controle humano obrigatório.
    """
    return self_modification.approve_change(req.change_id, req.approved_by)


@app.post("/self-modify/reject", dependencies=[Depends(exigir_api_key)])
def self_modify_reject(req: RejectChangeRequest):
    return self_modification.reject_change(req.change_id, req.motivo)


@app.get("/self-modify/applied/list", dependencies=[Depends(exigir_api_key)])
def self_modify_applied():
    """Lista mudanças aplicadas (e já revertidas), para saber o que dá pra desfazer."""
    return {"mudancas": self_modification.list_applied_changes()}


@app.post("/self-modify/revert", dependencies=[Depends(exigir_api_key)])
def self_modify_revert(req: RevertChangeRequest):
    """
    Reverte uma auto-modificação de código já aplicada, num comando único -
    sem precisar localizar o backup manualmente em data/code_backups/.

    Com 'change_id': reverte essa mudança específica (só se for a mais
    recente aplicada naquele arquivo). Sem 'change_id': reverte a mudança
    mais recente aplicada (em todo o projeto, ou só em 'file_path' se informado).
    """
    if req.change_id:
        return self_modification.revert_change(req.change_id, req.revertido_por)
    return self_modification.revert_last_change(req.revertido_por, req.file_path)
