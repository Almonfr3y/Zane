"""
Ambiente isolado da prova: o Zane de verdade (orchestrator.handle_command),
num banco temporário, com memória vetorial desligada, agenda e Gmail falsos.
Nenhum evento, e-mail ou dado do Zane instalado é tocado.

`isolar_banco()` precisa rodar antes de qualquer `import app`, porque o
banco e a memória leem o caminho no import.
"""
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, time as hora, timedelta
from pathlib import Path

import requests


def isolar_banco() -> str:
    pasta = tempfile.mkdtemp(prefix="zane-prova-")
    os.environ["ZANE_DB_PATH"] = os.path.join(pasta, "zane.db")
    os.environ["ZANE_MEMORY_PATH"] = os.path.join(pasta, "memory")
    return pasta


def limpar(pasta: str) -> None:
    """Apaga o banco temporário (tem os textos dos pedidos reais)."""
    shutil.rmtree(pasta, ignore_errors=True)


def _proibido(nome: str):
    def falha(*a, **k):
        raise AssertionError(f"a prova não pode chamar {nome}")
    return falha


def eventos_falsos(agora: datetime) -> list[dict]:
    """Os 4 eventos da agenda falsa, relativos a `agora` (no formato de google_agenda._ler_evento)."""
    fuso = agora.tzinfo
    hoje = agora.date()

    def em(dias: int, h: int) -> datetime:
        return datetime.combine(hoje + timedelta(days=dias), hora(h), fuso)

    ate_sexta = (4 - hoje.weekday()) % 7 or 7
    meia_noite = datetime.combine(hoje + timedelta(days=5), hora.min, fuso)
    return [
        {"id": "falso-dentista", "titulo": "Dentista", "inicio": em(1, 15), "fim": em(1, 16), "dia_inteiro": False},
        {"id": "falso-reuniao", "titulo": "Reunião com o João", "inicio": em(ate_sexta, 10),
         "fim": em(ate_sexta, 11), "dia_inteiro": False},
        {"id": "falso-academia", "titulo": "Academia", "inicio": em(2, 7), "fim": em(2, 8), "dia_inteiro": False},
        {"id": "falso-aniversario", "titulo": "Aniversário da Ana", "inicio": meia_noite,
         "fim": meia_noite + timedelta(days=1), "dia_inteiro": True},
    ]


def _agora() -> datetime:
    return datetime.now().astimezone()


def _listar_eventos(agora: datetime, dias: int = 365) -> list[dict]:
    fim = agora + timedelta(days=dias)
    return [e for e in eventos_falsos(_agora()) if e["fim"] > agora and e["inicio"] < fim]


# Quantos artigos a fonte achou no último pedido (a prova mede a busca, não só a linha).
_artigos = {"ultimo": 0}


def preparar(modelo: str | None = None, trocar=setattr, fonte: str = "modelo", zim: str | None = None) -> None:
    """Configura o Zane para a prova. `trocar` é setattr (script) ou monkeypatch.setattr (testes).

    `fonte`: modelo | offline | online (fonte de consulta); offline precisa de `zim`.
    """
    from app import config, gmail_imap, gmail_smtp, google_agenda, memory, resumo_email
    from app.database import init_db

    init_db()
    config.ensure_defaults()
    config.set_setting("motor_ia", "ollama")
    if modelo:
        config.set_setting("modelo_ollama", modelo)
    if fonte == "offline":
        if not zim:
            raise ValueError("A prova com a fonte offline precisa do arquivo .zim (--zim).")
        config.set_setting("fonte_zim_arquivo", zim)
        config.set_setting("fonte_consulta", "wikipedia_offline")
    elif fonte == "online":
        config.set_setting("fonte_online_aceita", "true")
        config.set_setting("fonte_consulta", "wikipedia_online")
    elif fonte != "modelo":
        raise ValueError(f"Fonte inválida: {fonte!r}.")
    from app import fonte_consulta
    consultar_original = fonte_consulta.consultar

    def consultar_contando(texto):
        trechos = consultar_original(texto)
        _artigos["ultimo"] = len(trechos)
        return trechos

    trocar(fonte_consulta, "consultar", consultar_contando)
    trocar(memory, "recall", lambda *a, **k: [])
    trocar(memory, "remember", lambda *a, **k: None)
    trocar(google_agenda, "conectado", lambda: True)
    trocar(google_agenda, "listar_eventos", _listar_eventos)
    trocar(google_agenda, "criar_evento", _proibido("google_agenda.criar_evento"))
    trocar(google_agenda, "apagar_evento", _proibido("google_agenda.apagar_evento"))
    trocar(google_agenda, "mover_evento", _proibido("google_agenda.mover_evento"))
    trocar(gmail_imap, "configurado", lambda: True)
    trocar(gmail_smtp, "enviar", _proibido("gmail_smtp.enviar"))
    trocar(resumo_email, "ultimo", lambda: None)


def memoria_modelo_gb(nome: str) -> float | None:
    """Memória que o modelo carregado ocupa no Ollama, ou None se não der para medir."""
    from app import ia_local
    try:
        modelos = requests.get(ia_local.url_base() + "/api/ps", timeout=ia_local.TIMEOUT_STATUS).json()["models"]
        return next((m["size"] / 1e9 for m in modelos if m["name"] == nome), None)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


def _acao(acao_pendente: dict | None) -> tuple[str | None, dict | None]:
    if not acao_pendente:
        return None, None
    from app.database import get_connection
    with get_connection() as conn:
        linha = conn.execute("SELECT tipo, argumentos FROM acoes_pendentes WHERE id = ?",
                             (acao_pendente["id"],)).fetchone()
    return (linha["tipo"], json.loads(linha["argumentos"])) if linha else (None, None)


def executar(texto: str) -> dict:
    """Roda um pedido numa conversa nova e devolve o que a prova corrige."""
    from app import orchestrator
    from app.database import get_connection

    with get_connection() as conn:
        try:
            conn.execute("DELETE FROM response_cache")
            conn.commit()
        except Exception:
            pass
    _artigos["ultimo"] = 0
    inicio = time.time()
    try:
        resultado = orchestrator.handle_command(texto)
        tipo, dados = _acao(resultado.get("acao_pendente"))
    except Exception as e:  # um item com problema não pode derrubar uma prova de uma hora
        resultado, tipo, dados = {"source": "erro_prova", "response": f"{type(e).__name__}: {e}"}, None, None
    segundos = time.time() - inicio
    return {"source": resultado.get("source"), "response": resultado.get("response") or "",
            "segundos": segundos, "acao_tipo": tipo, "acao_dados": dados, "fonte": resultado.get("fonte"),
            "artigos": _artigos["ultimo"]}


# ---------- Bloco `pc`: home, aplicativos e pacotes falsos ----------

_PASTAS_PC = ("Downloads", "Documentos/Faculdade", "Documentos/Trabalho", "Documentos/Receitas", "Documentos/Contratos",
              "Imagens", "Músicas", "Vídeos", "Área de trabalho", "Projetos")
_ARQUIVOS_PC = ("Downloads/boleto.pdf", "Downloads/boleto internet.pdf", "Downloads/currículo.pdf", "Downloads/foto praia.jpg",
                "Downloads/orçamento.xlsx", "Downloads/matrícula.pdf", "Downloads/nota fiscal notebook.pdf",
                "Downloads/certificado inglês.pdf", "Downloads/planilha gastos.xlsx", "Documentos/relatório estágio.docx",
                "Documentos/contrato aluguel.pdf", "Documentos/declaração imposto.pdf", "Documentos/lista compras.txt",
                "Documentos/seguro carro.pdf", "Documentos/receita bolo cenoura.txt", "Documentos/apresentação história.pptx")
_APPS_PC = {"Firefox": "navegador;internet;", "Calculadora": "", "Spotify": "música;", "Steam": "jogos;", "GIMP": "imagem;",
            "Visual Studio Code": "vscode;", "Terminal": "console;", "OBS Studio": "obs;", "Discord": "",
            "VLC media player": "vídeo;", "Configurações do Sistema": "ajustes;"}
_XDG_PC = {"DOWNLOAD": "Downloads", "DOCUMENTS": "Documentos", "PICTURES": "Imagens", "MUSIC": "Músicas",
           "VIDEOS": "Vídeos", "DESKTOP": "Área de trabalho"}
_pc = {"casa": None, "chamada": None}


def _refazer_casa() -> None:
    """Cada pedido começa com a home inteira, mesmo que o anterior tenha movido algo."""
    casa = _pc["casa"]
    shutil.rmtree(casa, ignore_errors=True)
    for pasta in _PASTAS_PC:
        (casa / pasta).mkdir(parents=True)
    for arquivo in _ARQUIVOS_PC:
        (casa / arquivo).write_text(arquivo)


def _procurar_pacote(nome: str) -> tuple[list[dict], bool]:
    return [{"id": nome.lower().replace(" ", "-"), "nome": nome, "origem": "pacman", "versao": "1", "tamanho": "1 MB",
             "descricao": "", "instalado": False}], True


def preparar_pc(pasta: str, trocar=setattr) -> None:
    """Depois de preparar(): nada é aberto, instalado nem movido fora de `pasta`."""
    from app import config, pc_apps, pc_arquivos, pc_chat, pc_conferir, pc_instalar

    config.set_setting("acoes_pc_ativas", "true")
    _pc["casa"] = Path(pasta) / "casa"
    apps = Path(pasta) / "aplicativos"
    apps.mkdir()
    for nome, chaves in _APPS_PC.items():
        (apps / f"{nome}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={nome}\nKeywords={chaves}\n")
    trocar(pc_arquivos, "casa", lambda: _pc["casa"])
    trocar(pc_arquivos, "_pasta_xdg", lambda nome: _pc["casa"] / _XDG_PC[nome])
    trocar(pc_apps, "_pastas", lambda: [apps])
    trocar(pc_apps, "_abrir", lambda argv: True)
    trocar(pc_instalar, "disponivel", lambda: True)
    trocar(pc_instalar, "procurar", _procurar_pacote)
    trocar(pc_instalar, "completar", lambda pacote: pacote)
    for nome in ("_consultar", "_instalar", "iniciar"):
        trocar(pc_instalar, nome, _proibido(f"pc_instalar.{nome}"))
    executar_original = pc_chat.executar

    def anotando(nome, argumentos, *resto):
        _pc["chamada"] = pc_conferir.resolver(nome, argumentos, resto[0])
        return executar_original(nome, argumentos, *resto)

    trocar(pc_chat, "executar", anotando)
    _refazer_casa()


def executar_pc(texto: str) -> dict:
    """executar(), mais a ferramenta do PC que o modelo chamou e os argumentos."""
    _refazer_casa()
    _pc["chamada"] = None
    resultado = executar(texto)
    nome, argumentos = _pc["chamada"] or (None, None)
    return {**resultado, "ferramenta": nome, "argumentos": argumentos}
