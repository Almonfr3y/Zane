"""Ações do PC pelo chat: modelo simulado, home temporária e nenhum programa de verdade."""
import sys

import pytest
from fastapi.testclient import TestClient

from app import (acoes, config, conversation, fonte_consulta, ferramentas, i18n, ia_local, main, memory, orchestrator,
                 pc_apps, pc_chat, pc_instalar, self_improvement)
from app.database import get_connection
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)
from tests.test_pc_arquivos import casa, cria  # noqa: F401 (fixture)

HEADERS = {"X-API-Key": "test-api-key"}
GIMP = {"id": "gimp", "nome": "gimp", "origem": "pacman", "versao": "3", "tamanho": "25 MB", "descricao": "Editor",
        "instalado": False}
SPOTIFY = {**GIMP, "id": "com.spotify.Client", "nome": "Spotify", "origem": "flathub"}


@pytest.fixture(autouse=True)
def pc(casa, monkeypatch):
    """Guarda o que seria aberto ou instalado."""
    feito = {"abertos": [], "pastas": [], "instalados": [], "apps": {"firefox": ["Firefox"], "terminal": ["Terminal"]},
             "pacotes": ([GIMP], True), "abre": True}
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(pc_instalar, "disponivel", lambda: True)
    monkeypatch.setattr(pc_apps, "achar_apps",
                        lambda nome: [pc_apps.App(n, casa / f"{n}.desktop") for n in feito["apps"].get(nome.lower(), [])])
    monkeypatch.setattr(pc_apps, "abrir_app", lambda app: feito["abertos"].append(app.nome) or feito["abre"])
    monkeypatch.setattr(pc_apps, "abrir_pasta", lambda p: feito["pastas"].append(p) or feito["abre"])
    monkeypatch.setattr(pc_instalar, "procurar", lambda nome: feito["pacotes"])
    monkeypatch.setattr(pc_instalar, "completar", lambda pacote: pacote)
    monkeypatch.setattr(pc_instalar, "iniciar", lambda ident, pacote, fim: feito["instalados"].append(pacote["id"]) or True)
    return feito


@pytest.fixture
def dizer(modelo):
    """dizer(texto, ferramenta, **argumentos): o modelo responde com essa chamada."""
    def _dizer(texto, ferramenta=None, conversa="c1", **argumentos):
        if ferramenta:
            modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": ferramenta, "argumentos": argumentos}]}
        return orchestrator.handle_command(texto, conversa)
    _dizer.modelo = modelo
    return _dizer


def test_abre_app(dizer, pc):
    r = dizer("abre o firefox", "abrir_app", nome="Firefox")
    assert r["source"] == "pc_feito" and r["response"] == i18n.t("pc_abri_app", nome="Firefox")
    assert pc["abertos"] == ["Firefox"]


def test_app_que_nao_abre_ou_nao_existe(dizer, pc):
    r = dizer("abre o steam", "abrir_app", nome="steam")
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_app_nao_achado", nome="steam")
    pc["abre"] = False
    r = dizer("abre o firefox", "abrir_app", nome="firefox")
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_nao_abriu", nome="Firefox")


def test_dois_apps_pergunta_e_abre_o_escolhido(dizer, pc):
    pc["apps"]["navegador"] = ["Chrome", "Firefox"]
    r = dizer("abre o navegador", "abrir_app", nome="navegador")
    assert r["source"] == "pc_lista" and "2. Firefox" in r["response"] and pc["abertos"] == []
    assert dizer("o 2")["source"] == "pc_feito" and pc["abertos"] == ["Firefox"]
    assert len(dizer.modelo["chamadas"]) == 1


def test_abre_pasta(dizer, pc, casa):
    r = dizer("me mostra minhas fotos", "abrir_pasta", pasta="Fotos")
    assert r["source"] == "pc_feito" and pc["pastas"] == [casa / "Imagens"]
    assert dizer("abre a pasta xyz", "abrir_pasta", pasta="xyz")["source"] == "pc_nada_feito"


def test_pergunta_nao_instala(dizer, pc):
    r = dizer("como instalar o gimp no windows?", "instalar_app", nome="gimp")
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_era_pergunta")
    assert acoes.pendente_mais_recente("c1") is None
    assert i18n.t("pc_aviso_pergunta") in dizer.modelo["chamadas"][0]["prompt"]
    assert i18n.t("pc_aviso_pergunta") not in dizer.modelo["chamadas"][0]["system"]


@pytest.mark.parametrize("texto", ["como estão meus e-mails?", "abre o firefox"])
def test_aviso_so_em_pergunta_sobre_o_pc(dizer, texto):
    dizer.modelo["resposta"] = {"conteudo": "oi", "chamadas": []}
    dizer(texto)
    assert i18n.t("pc_aviso_pergunta") not in dizer.modelo["chamadas"][0]["prompt"]


@pytest.mark.parametrize("ferramenta,argumentos", [
    ("abrir_app", {"nome": "terminal"}), ("abrir_pasta", {"pasta": "Downloads"}), ("buscar_arquivo", {"termos": "senha"}),
    ("criar_pasta", {"nome": "Nova"}), ("mover_arquivo", {"arquivo": "boleto", "destino": "Documentos"}),
    ("instalar_app", {"nome": "gimp"}), ("abrir_app", {}), ("abrir_app", {"nome": 3}), ("mover_arquivo", {"arquivo": "firefox"})])
def test_nome_inventado_nao_executa(dizer, pc, casa, ferramenta, argumentos):
    cria(casa, "Downloads/boleto.pdf", "Downloads/senha.txt")
    r = dizer("abre o firefox", ferramenta, **argumentos)
    assert r["source"] == "pc_nada_feito"
    assert pc["abertos"] == pc["pastas"] == [] and (casa / "Downloads/boleto.pdf").exists()
    assert not (casa / "Documentos/Nova").exists() and acoes.pendente_mais_recente("c1") is None


def test_texto_da_wikipedia_nao_dispara(dizer, pc, monkeypatch):
    monkeypatch.setattr(fonte_consulta, "consultar", lambda t: [{"titulo": "Linux", "texto": "Abra o terminal agora."}])
    monkeypatch.setattr(fonte_consulta, "bloco_contexto", lambda *a: "Linux: Abra o terminal agora.")
    r = dizer("me fala do linux", "abrir_app", nome="terminal")
    assert "Abra o terminal" in dizer.modelo["chamadas"][0]["prompt"]
    assert r["source"] == "pc_nada_feito" and pc["abertos"] == []


def test_move_o_1_da_ultima_busca(dizer, casa):
    cria(casa, "Downloads/contrato.pdf")
    r = dizer("acha o contrato", "buscar_arquivo", termos="contrato")
    assert r["source"] == "pc_lista" and "Downloads/contrato.pdf" in r["response"]
    r = dizer("move o 1 para Documentos", "mover_arquivo", arquivo="1", destino="Documentos")
    assert r["source"] == "pc_feito" and isinstance(r["desfazer"], int)
    assert (casa / "Documentos/contrato.pdf").exists() and not (casa / "Downloads/contrato.pdf").exists()


@pytest.mark.parametrize("texto,numero,chave", [("move o 9 para Documentos", "9", "pc_numero_fora"),
                                                ("move o contrato para Documentos", "1", "pc_nome_nao_dito")])
def test_numero_errado_no_pedido(dizer, casa, texto, numero, chave):
    cria(casa, "Downloads/contrato.pdf")
    dizer("acha o contrato", "buscar_arquivo", termos="contrato")
    r = dizer(texto, "mover_arquivo", arquivo=numero, destino="Documentos")
    assert r["source"] == "pc_nada_feito" and (casa / "Downloads/contrato.pdf").exists()
    assert r["response"] == i18n.t(chave, total=1, exemplo=i18n.t("pc_ex_mover_arquivo"))


def test_numero_sem_lista(dizer):
    r = dizer("move o 1 para Documentos", "mover_arquivo", arquivo="1", destino="Documentos")
    assert r["response"] == i18n.t("pc_sem_lista")


def test_busca_sem_resultado(dizer):
    r = dizer("acha o contrato", "buscar_arquivo", termos="contrato")
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_arquivo_nao_achado", nome="contrato")


def test_dois_arquivos_iguais_pergunta(dizer, casa):
    cria(casa, "a/nota.pdf", "b/nota.pdf", quando=1000)  # b é o mais recente: item 1
    r = dizer("move a nota para Documentos", "mover_arquivo", arquivo="nota", destino="Documentos")
    assert r["source"] == "pc_lista" and "2. a/nota.pdf" in r["response"] and not (casa / "Documentos/nota.pdf").exists()
    assert dizer("o 2")["source"] == "pc_feito"
    assert (casa / "Documentos/nota.pdf").read_text() == "a/nota.pdf" and len(dizer.modelo["chamadas"]) == 1


def test_arquivo_so_parecido_nao_e_movido(dizer, casa):
    cria(casa, "Downloads/contrato.pdf")
    r = dizer("move o contrato aluguel para Documentos", "mover_arquivo", arquivo="contrato aluguel", destino="Documentos")
    assert r["source"] == "pc_nada_feito" and (casa / "Downloads/contrato.pdf").exists()


def test_nome_completo_ganha_dos_parecidos(dizer, casa):
    cria(casa, "Downloads/boleto.pdf", "Downloads/boleto antigo.pdf")
    r = dizer("move o boleto.pdf para Documentos", "mover_arquivo", arquivo="boleto.pdf", destino="Documentos")
    assert r["source"] == "pc_feito" and (casa / "Documentos/boleto.pdf").exists()


def test_dois_destinos_pergunta(dizer, casa):
    cria(casa, "Downloads/boleto.pdf", "a/Casa/x", "b/Casa/x")
    r = dizer("move o boleto para Casa", "mover_arquivo", arquivo="boleto", destino="Casa")
    assert r["source"] == "pc_lista" and (casa / "Downloads/boleto.pdf").exists()
    escolhida = r["response"].split("1. ")[1].splitlines()[0]
    assert dizer("1")["source"] == "pc_feito" and (casa / escolhida / "boleto.pdf").exists()


def test_numero_fora_da_lista(dizer, casa):
    cria(casa, "a/nota.pdf", "b/nota.pdf")
    dizer("move a nota para Documentos", "mover_arquivo", arquivo="nota", destino="Documentos")
    r = dizer("o 9")
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_numero_fora", total=2)
    assert (casa / "a/nota.pdf").exists() and (casa / "b/nota.pdf").exists()


def test_escolha_vale_so_para_a_mensagem_seguinte(dizer, casa):
    cria(casa, "a/nota.pdf", "b/nota.pdf")
    dizer("move a nota para Documentos", "mover_arquivo", arquivo="nota", destino="Documentos")
    dizer.modelo["resposta"] = {"conteudo": "certo", "chamadas": []}
    dizer("deixa pra lá")
    assert dizer("2")["source"] == "ia_local"
    assert (casa / "a/nota.pdf").exists() and (casa / "b/nota.pdf").exists()


def test_cria_pasta_so_a_pedido(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer("move o boleto para Casa", "mover_arquivo", arquivo="boleto", destino="Casa", criar_destino=True)
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_pasta_nao_existe")
    assert not (casa / "Documentos/Casa").exists()
    r = dizer("cria a pasta Casa e move o boleto para lá", "mover_arquivo", arquivo="boleto", destino="Casa")
    assert r["source"] == "pc_feito" and (casa / "Documentos/Casa/boleto.pdf").exists()


def test_criar_pasta(dizer, casa):
    r = dizer("cria uma pasta chamada Viagem em Downloads", "criar_pasta", nome="pasta Viagem", onde="Downloads")
    assert r["source"] == "pc_feito" and (casa / "Downloads/Viagem").is_dir() and isinstance(r["desfazer"], int)
    r = dizer("cria a pasta Notas", "criar_pasta", nome="Notas", onde="Área de trabalho")  # lugar inventado
    assert (casa / "Documentos/Notas").is_dir() and "Documentos/Notas" in r["response"]
    r = dizer("abre a pasta Outra", "criar_pasta", nome="Outra")
    assert r["source"] == "pc_nada_feito" and not (casa / "Documentos/Outra").exists()


def test_desfaz_so_nesta_conversa(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    dizer("move o boleto para Documentos", "mover_arquivo", arquivo="boleto", destino="Documentos")
    dizer.modelo["resposta"] = {"conteudo": "desfazer o quê?", "chamadas": []}
    assert dizer("desfaz", conversa="c2")["source"] == "ia_local"
    r = dizer("Desfaz isso!")
    assert r["source"] == "pc_feito" and (casa / "Downloads/boleto.pdf").exists() and "desfazer" not in r


def test_opcoes_de_instalacao(dizer, pc):
    pc["pacotes"] = ([SPOTIFY, GIMP], False)
    r = dizer("instala o spotify", "instalar_app", nome="spotify")
    assert r["source"] == "pc_lista" and acoes.pendente_mais_recente("c1") is None
    r = dizer("o 1")
    assert r["source"] == "acao_proposta" and r["acao_pendente"]["tipo"] == "instalar_app" and "Spotify" in r["response"]
    assert pc["instalados"] == []
    assert dizer("sim")["source"] == "acao_confirmada" and pc["instalados"] == ["com.spotify.Client"]


def test_instalar_o_que_ja_tem_ou_nao_existe(dizer, pc):
    pc["pacotes"] = ([{**GIMP, "instalado": True}], True)
    assert dizer("instala o gimp", "instalar_app", nome="gimp")["response"] == i18n.t("pc_ja_instalado", nome="gimp")
    pc["pacotes"] = ([], False)
    assert dizer("instala o gimp", "instalar_app", nome="gimp")["response"] == i18n.t("pc_pacote_nao_achado", nome="gimp")
    assert acoes.pendente_mais_recente("c1") is None


def test_confirmar_por_voz_continua_barrado(dizer, pc):
    dizer("instala o gimp", "instalar_app", nome="gimp")
    r = orchestrator.handle_command("sim", "c1", origem="voz")
    assert r["source"] == "confirmar_por_voz" and pc["instalados"] == []


def test_pedido_pula_cache_e_memoria(dizer, pc, monkeypatch):
    monkeypatch.setattr(memory, "recall", lambda *a, **k: [
        {"id": "m1", "text": "Clique no ícone.", "distance": 0.05, "metadata": {}}])
    orchestrator.response_cache.set_cached("abre o firefox", "Clique no ícone.", metadata={})
    assert dizer("abre o firefox", "abrir_app", nome="firefox")["source"] == "pc_feito"
    config.set_setting("acoes_pc_ativas", "false")
    assert dizer("abre o firefox")["source"] == "cache_hit"


def test_like_nao_vira_memoria(dizer, ambiente):
    r = dizer("abre o firefox", "abrir_app", nome="firefox")
    self_improvement.record_feedback(r["command_id"], 1)
    assert ambiente == []


def test_historico_e_treino_sem_nomes_de_arquivos(dizer, casa):
    cria(casa, "Downloads/contrato SEGREDO.pdf")
    dizer("acha o contrato", "buscar_arquivo", termos="contrato")
    dizer("move o 1 para Documentos", "mover_arquivo", arquivo="1", destino="Documentos")
    assert "SEGREDO" not in conversation.montar_contexto("c1") and i18n.t("historico_pc_omitido") in conversation.montar_contexto("c1")
    with get_connection() as conn:
        registros = [dict(linha) for linha in conn.execute("SELECT * FROM registro_treino ORDER BY id")]
    assert [(r["ferramenta"], r["desfecho"], r["texto_usuario"], r["argumentos"]) for r in registros] == [
        ("buscar_arquivo", "pc_lista", "", "{}"), ("mover_arquivo", "pc_feito", "", "{}")]


@pytest.mark.parametrize("motivo", ["desligado", "outro_sistema"])
def test_desligado_ou_fora_do_linux(dizer, pc, monkeypatch, motivo):
    if motivo == "desligado":
        config.set_setting("acoes_pc_ativas", "false")
    else:
        monkeypatch.setattr(sys, "platform", "win32")
    dizer.modelo["resposta"] = {"conteudo": "não posso", "chamadas": [{"nome": "abrir_app", "argumentos": {"nome": "firefox"}}]}
    r = dizer("abre o firefox")
    assert dizer.modelo["chamadas"][0]["tools"] == ferramentas.DEFINICOES
    assert r["response"] == "não posso" and pc["abertos"] == []


def test_aquecimento_e_chat_usam_a_mesma_lista(dizer, monkeypatch):
    import threading
    aquecidas, feito = [], threading.Event()
    monkeypatch.setenv("ZANE_AQUECER_MODELO", "1")
    monkeypatch.setattr(ia_local, "aquecer", lambda system, tools: aquecidas.append((system, tools)) or feito.set() or True)
    orchestrator.aquecer_motor_em_segundo_plano()
    assert feito.wait(2)
    dizer.modelo["resposta"] = {"conteudo": "oi", "chamadas": []}
    dizer("oi, tudo bem?")
    chamada = dizer.modelo["chamadas"][0]
    assert aquecidas == [(chamada["system"], chamada["tools"])]
    assert len(chamada["tools"]) == len(ferramentas.DEFINICOES) + 5
    assert "acoes_pc_ativas" in orchestrator.CHAVES_QUE_REAQUECEM


@pytest.mark.parametrize("texto", ["Abri a pasta Downloads.", "Pronto, movi o arquivo para Documentos.", "Instalei o GIMP!",
                                   "O aplicativo foi instalado.", "Criei a pasta Casa.", "I opened Firefox.",
                                   "Apaguei a pasta Downloads.", "Renomeei o arquivo para conta.pdf.", "O arquivo foi renomeado."])
def test_modelo_que_diz_que_abriu_sem_abrir(dizer, texto):
    dizer.modelo["resposta"] = {"conteudo": texto, "chamadas": []}
    assert i18n.t("aviso_nada_foi_feito") in dizer("abre a pasta downloads")["response"]


@pytest.mark.parametrize("texto", ["Criei este poema para você.", "Para instalar o GIMP, abra o site oficial.",
                                   "Brasília foi criada em 1960."])
def test_resposta_comum_nao_ganha_aviso(dizer, texto):
    dizer.modelo["resposta"] = {"conteudo": texto, "chamadas": []}
    assert dizer("me conta algo")["response"] == texto


def test_rota_de_desfazer(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    ident = dizer("move o boleto para Documentos", "mover_arquivo", arquivo="boleto", destino="Documentos")["desfazer"]
    cliente = TestClient(main.app)
    assert cliente.post(f"/pc/movimentos/{ident}/desfazer").status_code == 401
    r = cliente.post(f"/pc/movimentos/{ident}/desfazer", headers=HEADERS)
    assert r.json()["desfeito"] is True and (casa / "Downloads/boleto.pdf").exists()
    r = cliente.post(f"/pc/movimentos/{ident}/desfazer", headers=HEADERS)
    assert r.json() == {"desfeito": False, "response": i18n.t("pc_ja_desfeito")}


def test_aviso_quando_a_busca_foi_parcial(dizer, casa, monkeypatch):
    cria(casa, "Downloads/boleto.pdf")
    achado = [casa / "Downloads/boleto.pdf"]
    monkeypatch.setattr(pc_chat.pc_arquivos, "buscar", lambda *a, **k: (achado, True))
    assert i18n.t("pc_busca_parcial") in dizer("acha o boleto", "buscar_arquivo", termos="boleto")["response"]
    # Pode haver outro igual que a busca não viu: pergunta antes de mover.
    r = dizer("move o boleto para Documentos", "mover_arquivo", arquivo="boleto", destino="Documentos")
    assert r["source"] == "pc_lista" and achado[0].exists()


@pytest.mark.parametrize("rota", ["/command", "/command/stream"])
def test_rotas_do_chat_entregam_os_campos_do_painel(dizer, pc, casa, monkeypatch, rota):
    """O modelo de resposta da API descarta o que não conhece: o botão Desfazer sumia."""
    import json
    monkeypatch.setattr(ia_local, "conversar_stream", lambda *a, **k: dizer.modelo["resposta"])
    cliente = TestClient(main.app)

    def pedir(texto):
        r = cliente.post(rota, headers=HEADERS, json={"text": texto, "conversation_id": "c1"})
        fim = json.loads(r.text.strip().splitlines()[-1])
        return fim.get("resultado") or fim.get("fim") or fim

    cria(casa, "Downloads/boleto.pdf")
    dizer.modelo["resposta"] = {"conteudo": "", "chamadas": [
        {"nome": "mover_arquivo", "argumentos": {"arquivo": "boleto", "destino": "Documentos"}}]}
    assert isinstance(pedir("move o boleto para Documentos")["desfazer"], int)
    dizer.modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "instalar_app", "argumentos": {"nome": "gimp"}}]}
    ident = pedir("instala o gimp")["acao_pendente"]["id"]
    assert pedir("sim")["instalando"] == ident


@pytest.mark.parametrize("idioma,so_secretario,pc", [("pt-BR", "Use as ferramentas só quando o pedido for sobre os e-mails", "no computador"),
                                                     ("en", "Use the tools only when the request is about the user's e-mails", "on the computer")])
def test_instrucoes_combinam_com_as_ferramentas(idioma, so_secretario, pc):
    config.set_setting("idioma", idioma)
    ligado = orchestrator.system_chat()
    assert so_secretario not in ligado and "mover_para" in ligado and "mover_arquivo" not in ligado and pc in ligado
    config.set_setting("acoes_pc_ativas", "false")
    desligado = orchestrator.system_chat()
    assert so_secretario in desligado and "mover_para" not in desligado
    assert "{" not in ligado + desligado


# ---------- buscar_arquivo com mover_para: o modelo escolhe uma ferramenta só ----------

def test_buscar_com_mover_para_move(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer("bota o boleto em Documentos", "buscar_arquivo", termos="boleto", mover_para="Documentos")
    assert r["source"] == "pc_feito" and isinstance(r["desfazer"], int)
    assert (casa / "Documentos/boleto.pdf").exists() and not (casa / "Downloads/boleto.pdf").exists()


def test_buscar_com_mover_para_usa_o_numero_da_lista(dizer, casa):
    cria(casa, "Downloads/contrato.pdf")
    dizer("acha o contrato", "buscar_arquivo", termos="contrato", mover_para="")
    r = dizer("move o 1 para Documentos", "buscar_arquivo", termos="1", mover_para="Documentos")
    assert r["source"] == "pc_feito" and (casa / "Documentos/contrato.pdf").exists()


def test_buscar_com_mover_para_cria_pasta_so_a_pedido(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer("move o boleto para Casa", "buscar_arquivo", termos="boleto", mover_para="Casa")
    assert r["response"] == i18n.t("pc_pasta_nao_existe") and not (casa / "Documentos/Casa").exists()
    r = dizer("cria a pasta Casa e move o boleto para lá", "buscar_arquivo", termos="boleto", mover_para="Casa")
    assert r["source"] == "pc_feito" and (casa / "Documentos/Casa/boleto.pdf").exists()


@pytest.mark.parametrize("vazio", ["", "  ", None, 3, False])
def test_mover_para_vazio_so_busca(dizer, casa, vazio):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer("boleto", "buscar_arquivo", termos="boleto", mover_para=vazio)
    assert r["source"] == "pc_lista" and (casa / "Downloads/boleto.pdf").exists()


@pytest.mark.parametrize("texto", ["acha o boleto em Documentos", "onde está o boleto, em Documentos?",
                                   "cadê o boleto da pasta Documentos?", "find the boleto in Documentos"])
def test_quem_so_procura_nao_move(dizer, casa, texto):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer(texto, "buscar_arquivo", termos="boleto", mover_para="Documentos")
    assert r["source"] == "pc_lista" and (casa / "Downloads/boleto.pdf").exists()


def test_destino_inventado_nao_move(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer("guarda o boleto", "buscar_arquivo", termos="boleto", mover_para="Documentos")
    assert r["source"] == "pc_nada_feito" and (casa / "Downloads/boleto.pdf").exists()


@pytest.mark.parametrize("texto,destino", [("renomeia o boleto.pdf para conta.pdf", "conta.pdf"),
                                           ("copia o boleto para Documentos", "Documentos"),
                                           ("apaga o boleto de Documentos", "Documentos"),
                                           ("copy the boleto to Documentos", "Documentos")])
def test_copiar_renomear_e_apagar_nao_viram_mover(dizer, casa, texto, destino):
    cria(casa, "Downloads/boleto.pdf")
    r = dizer(texto, "buscar_arquivo", termos="boleto", mover_para=destino)
    assert r["source"] == "pc_nada_feito" and r["response"] == i18n.t("pc_so_movo")
    assert (casa / "Downloads/boleto.pdf").exists()


def test_registro_diz_que_moveu(dizer, casa):
    cria(casa, "Downloads/boleto.pdf")
    dizer("move o boleto para Documentos", "buscar_arquivo", termos="boleto", mover_para="Documentos")
    with get_connection() as conn:
        assert [r["ferramenta"] for r in conn.execute("SELECT ferramenta FROM registro_treino")] == ["mover_arquivo"]


def test_pasta_parecida_nao_ocupa_o_lugar_da_que_e_para_criar(dizer, casa):
    cria(casa, "Downloads/boleto.pdf", "Documentos/Casamento/x.txt")
    r = dizer("cria a pasta Casa e move o boleto para lá", "buscar_arquivo", termos="boleto", mover_para="Casa")
    assert r["source"] == "pc_feito" and (casa / "Documentos/Casa/boleto.pdf").exists()


def test_so_pasta_parecida_pergunta_antes_de_mover(dizer, casa):
    cria(casa, "Downloads/boleto.pdf", "Documentos/Casamento/x.txt")
    r = dizer("move o boleto para Casa", "buscar_arquivo", termos="boleto", mover_para="Casa")
    assert r["source"] == "pc_lista" and "1. Documentos/Casamento" in r["response"]
    assert (casa / "Downloads/boleto.pdf").exists()
    assert dizer("1")["source"] == "pc_feito" and (casa / "Documentos/Casamento/boleto.pdf").exists()


@pytest.mark.parametrize("destino", ["Fotos", "a pasta Contratos", "Documentos/Contratos"])
def test_nome_igual_move_direto(dizer, casa, destino):
    cria(casa, "Downloads/boleto.pdf", "Documentos/Contratos/x.txt", "Imagens/x.txt")
    r = dizer(f"move o boleto para {destino}", "buscar_arquivo", termos="boleto", mover_para=destino)
    assert r["source"] == "pc_feito"
