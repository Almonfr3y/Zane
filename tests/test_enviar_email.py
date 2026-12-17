"""Escrever e enviar e-mail novo: rascunho, confirmação e SMTP. Nada sai de verdade."""
import smtplib
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import acoes, config, conversation, ferramentas, gmail_imap, gmail_smtp, i18n, ia_local, main, orchestrator, redator_email, relogio
from app.database import get_connection
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

HEADERS = {"X-API-Key": "chave-email-teste"}
EMAIL = {"para": "ana@exemplo.com", "assunto": "Atraso", "corpo": "Oi, Ana.\n\nVou atrasar CORPO-SECRETO."}
PEDIDO = "escreve um e-mail para ana@exemplo.com avisando que vou atrasar"


@pytest.fixture(autouse=True)
def enviados(monkeypatch):
    lista = []
    monkeypatch.setenv("GMAIL_ENDERECO", "eu@gmail.com")
    monkeypatch.setenv("GMAIL_SENHA_APP", "senha-secreta")
    monkeypatch.setattr(gmail_smtp, "enviar", lambda dados: lista.append(dados))
    return lista


@pytest.fixture(autouse=True)
def redator(monkeypatch):
    """Segunda chamada ao modelo: guarda o que recebeu e devolve `resposta`."""
    estado = {"resposta": {k: EMAIL[k] for k in ("assunto", "corpo")}, "pedidos": []}

    def perguntar_json(prompt, system, esquema, opcoes, historico=None):
        estado["pedidos"].append(prompt)
        if isinstance(estado["resposta"], Exception):
            raise estado["resposta"]
        return estado["resposta"]
    monkeypatch.setattr(ia_local, "perguntar_json", perguntar_json)
    return estado


def _chamada(para=EMAIL["para"]):
    return {"conteudo": "", "chamadas": [{"nome": "escrever_email", "argumentos": {"para": para}}]}


def _propor(modelo, conv="c1"):
    modelo["resposta"] = _chamada()
    return orchestrator.handle_command(PEDIDO, conv)["acao_pendente"]


def _banco_inteiro():
    with get_connection() as conn:
        return "\n".join(conn.iterdump())


def _status(acao_id):
    with get_connection() as conn:
        return conn.execute("SELECT status FROM acoes_pendentes WHERE id = ?", (acao_id,)).fetchone()[0]


# ---------- rascunho ----------

def test_pedido_vira_rascunho_sem_enviar(modelo, enviados):
    modelo["resposta"] = _chamada()
    r = orchestrator.handle_command(PEDIDO, "c1")
    assert r["source"] == "acao_proposta" and r["acao_pendente"]["email"] == EMAIL
    assert "CORPO-SECRETO" not in r["response"] and enviados == []


def test_endereco_inventado_pelo_modelo_e_recusado(modelo, enviados, redator):
    modelo["resposta"] = _chamada(para="ana.silva@gmail.com")
    r = orchestrator.handle_command("manda um e-mail pra Ana dizendo que vou atrasar", "c1")
    assert r["source"] == "acao_invalida" and r["response"] == i18n.t("email_sem_destinatario")
    assert "acao_pendente" not in r and redator["pedidos"] == []  # nem gasta tempo escrevendo


def test_endereco_do_pedido_vence_o_do_modelo(modelo):
    modelo["resposta"] = _chamada(para="ana@exemplo.com.br")
    assert orchestrator.handle_command(PEDIDO, "c1")["acao_pendente"]["email"]["para"] == "ana@exemplo.com"


def test_endereco_digitado_antes_na_conversa_vale_mas_o_dito_pelo_zane_nao(modelo):
    conversation.adicionar_mensagem("c1", "usuario", "o e-mail dela é ana@exemplo.com")
    conversation.adicionar_mensagem("c2", "zane", "talvez seja ana@exemplo.com")
    modelo["resposta"] = _chamada()
    assert "acao_pendente" in orchestrator.handle_command("manda um e-mail pra ela", "c1")
    assert "acao_pendente" not in orchestrator.handle_command("manda um e-mail pra ela", "c2")


def test_dois_enderecos_no_pedido(modelo):
    modelo["resposta"] = _chamada()
    r = orchestrator.handle_command("escreve para ana@exemplo.com e bia@exemplo.com", "c1")
    assert r["response"] == i18n.t("email_um_destinatario")


def test_sem_gmail_configurado(modelo, monkeypatch):
    monkeypatch.delenv("GMAIL_SENHA_APP")
    modelo["resposta"] = _chamada()
    assert orchestrator.handle_command(PEDIDO, "c1")["response"] == i18n.t("gmail_nao_configurado")


@pytest.mark.parametrize("extra,motivo", [
    ({"para": "ana"}, "email_endereco_invalido"),
    ({"para": "ana@exemplo.com\nBcc: x@y.com"}, "email_endereco_invalido"),
    ({"para": "ana@exemplo.com, x@y.com"}, "email_endereco_invalido"),
    ({"assunto": " \n "}, "email_sem_assunto"),
    ({"assunto": None}, "email_sem_assunto"),
    ({"corpo": ""}, "email_sem_corpo"),
    ({"corpo": "x" * 20001}, "email_longo_demais"),
])
def test_validar_email_recusa(extra, motivo):
    assert ferramentas.validar_email({**EMAIL, **extra}) == (None, motivo)


def test_assunto_fica_numa_linha_so():
    email, _ = ferramentas.validar_email({**EMAIL, "assunto": "Oi\r\nBcc: x@y.com"})
    assert email["assunto"] == "Oi Bcc: x@y.com"


def test_ponto_final_da_frase_nao_entra_no_endereco():
    assert ferramentas.enderecos_em("Escreve para ana@exemplo.com. E avisa Ana@Exemplo.com") == ["ana@exemplo.com"]


# ---------- confirmação ----------

@pytest.mark.parametrize("origem", ["texto", "voz"])
def test_sim_digitado_ou_falado_nao_envia(modelo, enviados, origem):
    a = _propor(modelo)
    r = orchestrator.handle_command("sim", "c1", origem=origem)
    assert r["source"] == "confirmar_no_cartao" and enviados == [] and _status(a["id"]) == "pendente"


def test_nao_digitado_cancela_e_apaga_o_texto(modelo, enviados):
    a = _propor(modelo)
    r = orchestrator.handle_command("não", "c1")
    assert r["response"] == i18n.t("email_cancelada") and enviados == []
    assert acoes.confirmar(a["id"])["status"] == "ja_resolvida" and enviados == []
    assert "CORPO-SECRETO" not in _banco_inteiro()


def test_envia_o_texto_editado_uma_vez_e_apaga(modelo, enviados):
    a = _propor(modelo)
    editado = {"para": "bia@exemplo.com", "assunto": "Novo", "corpo": "Texto meu"}
    assert acoes.confirmar(a["id"], editado)["status"] == "confirmada"
    assert acoes.confirmar(a["id"], editado)["status"] == "ja_resolvida"
    assert enviados == [editado] and "CORPO-SECRETO" not in _banco_inteiro()


def test_edicao_invalida_nao_gasta_a_proposta(modelo, enviados):
    a = _propor(modelo)
    r = acoes.confirmar(a["id"], {**EMAIL, "corpo": " "})
    assert r["status"] == "invalida" and r["pode_tentar"] and enviados == []
    assert acoes.confirmar(a["id"], EMAIL)["status"] == "confirmada"


def test_dois_cliques_ao_mesmo_tempo_enviam_um(modelo, monkeypatch):
    a = _propor(modelo)
    enviados, barreira = [], threading.Barrier(2)
    monkeypatch.setattr(gmail_smtp, "enviar", lambda d: enviados.append(d))

    def clicar():
        barreira.wait()
        acoes.confirmar(a["id"], EMAIL)
    ts = [threading.Thread(target=clicar) for _ in range(2)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(enviados) == 1


def test_expira_em_uma_hora_e_apaga(modelo, enviados, monkeypatch):
    a = _propor(modelo)
    agora = relogio.agora_utc()
    monkeypatch.setattr(relogio, "agora_utc", lambda: agora + timedelta(minutes=59))
    assert acoes.expirar_vencidas() == 0
    monkeypatch.setattr(relogio, "agora_utc", lambda: agora + timedelta(minutes=61))
    assert acoes.confirmar(a["id"])["response"] == i18n.t("email_expirada")
    assert enviados == [] and "CORPO-SECRETO" not in _banco_inteiro()


def test_proposta_nova_apaga_o_texto_da_anterior(modelo, redator):
    a = _propor(modelo)
    redator["resposta"] = {"assunto": "Outro", "corpo": "outro"}
    orchestrator.handle_command(PEDIDO, "c1")
    assert _status(a["id"]) == "substituida" and "CORPO-SECRETO" not in _banco_inteiro()


@pytest.mark.parametrize("erro,chave", [
    (gmail_smtp.SemConexao("x"), "gmail_erro_sem_conexao"),
    (gmail_smtp.CredenciaisInvalidas("x"), "gmail_erro_credenciais"),
    (gmail_smtp.DestinatarioRecusado("x"), "email_destinatario_recusado"),
    (gmail_smtp.ErroEnvio("x"), "email_falhou"),
])
def test_falha_certa_deixa_tentar_de_novo(modelo, monkeypatch, erro, chave):
    a = _propor(modelo)

    def falha(_):
        raise erro
    monkeypatch.setattr(gmail_smtp, "enviar", falha)
    r = acoes.confirmar(a["id"], EMAIL)
    assert (r["status"], r["pode_tentar"], r["response"]) == ("falhou", True, i18n.t(chave))
    monkeypatch.setattr(gmail_smtp, "enviar", lambda d: None)
    assert acoes.confirmar(a["id"], EMAIL)["status"] == "confirmada"


@pytest.mark.parametrize("erro", [gmail_smtp.EnvioIncerto("x"), RuntimeError("CORPO-SECRETO")])
def test_envio_incerto_nao_deixa_reenviar(modelo, monkeypatch, erro):
    a = _propor(modelo)

    def falha(_):
        raise erro
    monkeypatch.setattr(gmail_smtp, "enviar", falha)
    r = acoes.confirmar(a["id"], EMAIL)
    assert r["response"] == i18n.t("email_envio_incerto") and "pode_tentar" not in r
    assert acoes.confirmar(a["id"], EMAIL)["status"] == "ja_resolvida"
    assert "CORPO-SECRETO" not in _banco_inteiro()


def test_rota_envia_o_texto_do_cartao(modelo, enviados, monkeypatch):
    monkeypatch.setenv("API_KEY", HEADERS["X-API-Key"])
    a = _propor(modelo)
    cliente = TestClient(main.app)
    url = f"/acoes/{a['id']}/confirmar"
    assert cliente.post(url, json=EMAIL).status_code in (401, 403)
    assert cliente.post(url, headers=HEADERS, json={"para": "x"}).status_code == 422
    r = cliente.post(url, headers=HEADERS, json={**EMAIL, "assunto": "Editado"})
    assert r.json()["status"] == "confirmada" and enviados[0]["assunto"] == "Editado"


# ---------- SMTP ----------

class _Servidor:
    def __init__(self, no_login=None, no_envio=None):
        self.no_login, self.no_envio, self.msg = no_login, no_envio, None

    def __call__(self, host, porta, **kw):
        self.destino = (host, porta, kw)
        return self

    def login(self, usuario, senha):
        if self.no_login:
            raise self.no_login

    def send_message(self, msg):
        if self.no_envio:
            raise self.no_envio
        self.msg = msg

    def quit(self):
        raise smtplib.SMTPServerDisconnected("quit")  # nunca pode virar falha de envio

    def close(self):
        pass


@pytest.fixture
def enviar_real(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("gmail_smtp_real", gmail_smtp.__file__)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    def preparar(servidor):
        monkeypatch.setattr(smtplib, "SMTP_SSL", servidor)
        return modulo
    return preparar


def test_smtp_monta_a_mensagem(enviar_real):
    s = _Servidor()
    enviar_real(s).enviar({**EMAIL, "assunto": "Atenção", "corpo": "Olá, é amanhã."})
    assert s.destino[:2] == ("smtp.gmail.com", 465)
    assert (s.msg["From"], s.msg["To"], s.msg["Subject"]) == ("eu@gmail.com", "ana@exemplo.com", "Atenção")
    assert s.msg.get_content().strip() == "Olá, é amanhã." and s.msg["Message-ID"].endswith("@gmail.com>")


@pytest.mark.parametrize("kw,nome", [
    ({"no_login": smtplib.SMTPAuthenticationError(535, b"x")}, "CredenciaisInvalidas"),
    ({"no_login": TimeoutError()}, "SemConexao"),
    ({"no_envio": smtplib.SMTPRecipientsRefused({})}, "DestinatarioRecusado"),
    ({"no_envio": smtplib.SMTPDataError(552, b"x")}, "ErroEnvio"),
    ({"no_envio": smtplib.SMTPServerDisconnected("x")}, "EnvioIncerto"),
    ({"no_envio": TimeoutError()}, "EnvioIncerto"),
])
def test_smtp_traduz_erros(enviar_real, kw, nome):
    modulo = enviar_real(_Servidor(**kw))
    with pytest.raises((modulo.ErroEnvio, modulo.EnvioIncerto)) as e:
        modulo.enviar(EMAIL)
    assert type(e.value).__name__ == nome and "senha-secreta" not in str(e.value)


# ---------- redator ----------

def _falou(*textos):
    return [{"role": "usuario", "content": x} for x in textos]


@pytest.mark.parametrize("marca", ["[Seu nome]", "[Seu Nome]", "[Your name]", "[Nome]"])
def test_rascunho_sai_sem_campo_de_nome_para_preencher(redator, marca):
    redator["resposta"] = {"assunto": "Oi", "corpo": f"Oi [turma].\nAbraços,\n{marca}"}
    assert redator_email.escrever(PEDIDO, [])["corpo"] == "Oi [turma].\n\nAbraços,"


def test_pedido_completo_nao_leva_o_resto_da_conversa(redator):
    redator_email.escrever(PEDIDO, _falou("qual a capital da Austrália?"))
    assert redator["pedidos"] == [PEDIDO]


def test_so_o_endereco_leva_o_pedido_anterior(redator):
    redator_email.escrever("ana@exemplo.com", _falou("manda um e-mail pra Ana dizendo que vou atrasar"))
    assert "vou atrasar" in redator["pedidos"][0] and "ana@exemplo.com" in redator["pedidos"][0]


def test_modelo_falha_ao_escrever(modelo, redator, enviados):
    redator["resposta"] = ia_local.TempoEsgotado("x")
    modelo["resposta"] = _chamada()
    r = orchestrator.handle_command(PEDIDO, "c1")
    assert r["source"] == "erro_motor" and enviados == []


def test_erro_do_redator_com_claude_sem_aceite_cita_o_ollama(monkeypatch, redator, enviados):
    from app import motor_claude
    config.set_setting("motor_ia", "claude")
    monkeypatch.setattr(motor_claude, "conversar", lambda prompt, system, tools, historico=None: _chamada())
    redator["resposta"] = ia_local.OllamaIndisponivel("recusada")
    r = orchestrator.handle_command(PEDIDO, "c1")
    assert r["source"] == "erro_motor" and enviados == []
    assert r["response"] == i18n.t("erro_motor_ollama_indisponivel")


def test_erro_do_redator_com_claude_e_aceite_cita_o_claude(monkeypatch, enviados):
    from app import motor_claude
    config.set_setting("motor_ia", "claude")
    config.set_setting("privacidade_claude_aceita", "true")
    monkeypatch.setattr(motor_claude, "conversar", lambda prompt, system, tools, historico=None: _chamada())

    def demorou(*a, **k):
        raise ia_local.TempoEsgotado("x")
    monkeypatch.setattr(motor_claude, "perguntar_json", demorou)
    r = orchestrator.handle_command(PEDIDO, "c1")
    assert r["source"] == "erro_motor" and r["response"] == i18n.t("erro_motor_tempo_esgotado_claude")


def test_modelo_devolve_corpo_vazio(modelo, redator):
    redator["resposta"] = {"assunto": "Oi", "corpo": ""}
    modelo["resposta"] = _chamada()
    assert orchestrator.handle_command(PEDIDO, "c1")["response"] == i18n.t("email_sem_corpo")


@pytest.mark.parametrize("conteudo", ["", '{"assunto": "x"', "[1]"])
def test_json_ruim_vira_erro_do_motor(monkeypatch, conteudo):
    monkeypatch.undo()  # usa a perguntar_json de verdade
    monkeypatch.setattr(ia_local, "_chat", lambda *a, **k: {"content": conteudo})
    with pytest.raises(ia_local.ErroMotorIA):
        ia_local.perguntar_json("p", "s", {}, {})


# ---------- quem escreve, texto pronto e lacunas (casos reais de 16/12) ----------

@pytest.fixture
def chamadas_redator(monkeypatch):
    """Como `redator`, mas com respostas em fila e guardando system e exemplos."""
    estado = {"respostas": [], "chamadas": []}

    def perguntar_json(prompt, system, esquema, opcoes, historico=None):
        estado["chamadas"].append({"prompt": prompt, "system": system, "exemplos": historico})
        return estado["respostas"].pop(0)
    monkeypatch.setattr(ia_local, "perguntar_json", perguntar_json)
    return estado


ZANE_DISSE = [{"role": "usuario", "content": "quem é você?"}, {"role": "zane", "content": "Eu sou Zane, seu assistente."}]


@pytest.mark.parametrize("texto", [
    "escreva um email para ana@exemplo.com explicando quem voce é", "escreve para ana@exemplo.com se apresentando",
    "manda um email pra ana@exemplo.com sobre você", "Zane, você pode escrever para ana@exemplo.com dizendo o que você faz?"])
def test_email_sobre_o_zane_usa_fatos_e_assina_como_zane(chamadas_redator, texto):
    config.set_setting("nome_usuario", "Miguel")
    chamadas_redator["respostas"] = [{"assunto": "Oi", "corpo": "Olá, Ana.\n\nEu sou o Zane, assistente.\n\nAtenciosamente"}]
    email = redator_email.escrever(texto, [], "c1", "ana@exemplo.com")
    assert email["corpo"].endswith("Atenciosamente\nZane")
    chamada = chamadas_redator["chamadas"][0]
    assert "não é Miguel" in chamada["system"] and "<" not in chamada["exemplos"][1]["content"]


def test_email_do_zane_para_o_proprio_dono(chamadas_redator):
    chamadas_redator["respostas"] = [{"assunto": "Oi", "corpo": "Oi"}]
    redator_email.escrever("escreva para eu@gmail.com explicando quem você é", [], "c1", "eu@gmail.com")
    assert "próprio dono" in chamadas_redator["chamadas"][0]["system"]


@pytest.mark.parametrize("texto", [PEDIDO, "Zane, você pode escrever para ana@exemplo.com avisando que vou atrasar?"])
def test_email_comum_assina_com_o_nome_do_usuario(chamadas_redator, texto):
    config.set_setting("nome_usuario", "Caio Prado")
    chamadas_redator["respostas"] = [{"assunto": "Atraso", "corpo": "Olá, Ana.\n\nVou atrasar.\n\nAbraços,\n[Seu nome]"}]
    assert redator_email.escrever(texto, [])["corpo"] == "Olá, Ana.\n\nVou atrasar.\n\nAbraços,\nCaio Prado"


@pytest.mark.parametrize("corpo,esperado", [
    ("Olá Ana, Vou atrasar. Atenciosamente, Miguel", "Olá Ana,\n\nVou atrasar.\n\nAtenciosamente,\nMiguel"),
    ("Olá, Ana.\n\nVou atrasar.\n\nAbraços,\nMiguel", "Olá, Ana.\n\nVou atrasar.\n\nAbraços,\nMiguel"),
    ("Olá, Ana.\nVou atrasar.", "Olá, Ana.\n\nVou atrasar.\n\nMiguel"),
    ("Olá, Ana.\n\nVou atrasar.\n\nAtenciosamente, Miguel", "Olá, Ana.\n\nVou atrasar.\n\nAtenciosamente,\nMiguel"),
    ("Olá, Professor Carlos. Preciso de prazo.\n\nAtenciosamente, [Nome]", "Olá, Professor Carlos.\n\nPreciso de prazo.\n\nAtenciosamente,\nMiguel"),
    ("Olá, tudo bem? Vou atrasar.", "Olá, tudo bem? Vou atrasar.\n\nMiguel"),
    ("Olá, equipe RH. Segue o currículo.", "Olá, equipe RH.\n\nSegue o currículo.\n\nMiguel"),
    ("Vou atrasar.\n\nObrigado!", "Vou atrasar.\n\nObrigado!\nMiguel"),
    ("", "")])
def test_assinatura_e_formato(corpo, esperado):
    assert redator_email._assinar(corpo, "Miguel") == esperado


def test_lacuna_faz_escrever_de_novo(chamadas_redator):
    ruim = "Olá Miguel,\n\nMeu nome é [Seu nome], e sou um(a) [Seu Cargo/Profissão]."
    chamadas_redator["respostas"] = [{"assunto": "Oi", "corpo": ruim}, {"assunto": "Oi", "corpo": "Olá.\n\nVou atrasar."}]
    assert "[" not in redator_email.escrever(PEDIDO, [])["corpo"]
    assert "[Seu nome]" in chamadas_redator["chamadas"][1]["system"]


def test_lacuna_que_sobra_bloqueia_o_envio_ate_editar(modelo, enviados, redator):
    redator["resposta"] = {"assunto": "Oi", "corpo": "Sou um(a) [Seu Cargo/Profissão]."}
    modelo["resposta"] = _chamada()
    a = orchestrator.handle_command(PEDIDO, "c1")["acao_pendente"]
    r = acoes.confirmar(a["id"], a["email"])
    assert r["status"] == "invalida" and r["pode_tentar"] and "[Seu Cargo/Profissão]" in r["response"] and enviados == []
    assert acoes.confirmar(a["id"], {**a["email"], "corpo": "Sou estudante."})["status"] == "confirmada"


@pytest.mark.parametrize("texto,tem", [
    ("Meu nome é , e sou aluno", True), ("[Your Name]", True), ("Seu nome", True), ("Data: ____", True), ("<nome>", True),
    ("Meu nome é Miguel, e sou aluno", False), ("Segue o item [1] da lista [turma B]", False), ("Qual é seu nome?", False),
    ("Eu sou Zane.", False)])
def test_lacuna_em(texto, tem):
    assert bool(ferramentas.lacuna_em(texto)) is tem


def test_envie_este_texto_manda_a_ultima_resposta_sem_mudar(chamadas_redator):
    chamadas_redator["respostas"] = [{"assunto": "Quem é Zane"}]
    email = redator_email.escrever("envie este texto para bia@exemplo.com", ZANE_DISSE, "c1")
    assert email == {"assunto": "Quem é Zane", "corpo": "Eu sou Zane, seu assistente."}


@pytest.mark.parametrize("pedido", [
    'envie este texto para bia@exemplo.com: "Oi, Bia! [turma] às 10:30."', "envie o seguinte texto para bia@exemplo.com:\nOi, Bia! [turma] às 10:30.",
    "manda essa mensagem pra bia@exemplo.com\nOi, Bia! [turma] às 10:30."])
def test_texto_colado_vai_palavra_por_palavra(chamadas_redator, pedido):
    chamadas_redator["respostas"] = [{"assunto": "Aula"}]
    assert redator_email.escrever(pedido, ZANE_DISSE)["corpo"] == "Oi, Bia! [turma] às 10:30."


def test_este_texto_depois_de_um_rascunho_usa_a_versao_enviada(modelo, enviados):
    a = _propor(modelo)
    acoes.confirmar(a["id"], {**EMAIL, "corpo": "Versão editada"})
    modelo["resposta"] = _chamada("bia@exemplo.com")
    r = orchestrator.handle_command("envie este texto para bia@exemplo.com", "c1")
    assert r["acao_pendente"]["email"] == {"para": "bia@exemplo.com", "assunto": "Atraso", "corpo": "Versão editada"}
    assert "Versão editada" not in _banco_inteiro().split("acoes_pendentes")[0]


@pytest.mark.parametrize("historico", [[], [{"role": "zane", "content": "(agenda mostrada; o conteúdo fica fora do histórico)"}]])
def test_este_texto_sem_texto_pergunta(modelo, enviados, redator, historico):
    for m in historico:
        conversation.adicionar_mensagem("c1", m["role"], m["content"])
    modelo["resposta"] = _chamada()
    r = orchestrator.handle_command("envie este texto para ana@exemplo.com", "c1")
    assert r["response"] == i18n.t("email_qual_texto") and "acao_pendente" not in r and redator["pedidos"] == []


def test_pedido_sem_conteudo_pergunta(modelo, redator):
    modelo["resposta"] = _chamada()
    r = orchestrator.handle_command("manda um e-mail para ana@exemplo.com", "c1")
    assert r["response"] == i18n.t("email_sobre_o_que") and redator["pedidos"] == []


def test_dica_do_nome_so_enquanto_nao_configurado(modelo):
    modelo["resposta"] = _chamada()
    assert i18n.t("email_dica_nome") in orchestrator.handle_command(PEDIDO, "c1")["response"]
    orchestrator.handle_command("configure nome_usuario para Miguel", "c1")
    assert i18n.t("email_dica_nome") not in orchestrator.handle_command(PEDIDO, "c1")["response"]


@pytest.mark.parametrize("ruim", ["a" * 81, "Eu <x@y.com>"])
def test_nome_invalido(banco_temporario, ruim):
    with pytest.raises(ValueError):
        config.set_setting("nome_usuario", ruim)


def test_remetente_leva_o_nome(enviar_real, banco_temporario):
    config.set_setting("nome_usuario", "Caio\nPrado")
    s = _Servidor()
    enviar_real(s).enviar(EMAIL)
    assert s.msg["From"] == "Caio Prado <eu@gmail.com>"


# ---------- motor escolhido (camada de motor) ----------

def test_redator_com_claude_e_aceite_usa_claude(monkeypatch, redator):
    from app import motor_claude
    chamadas = []

    def perguntar_json(prompt, system, esquema, opcoes, historico=None):
        chamadas.append(prompt)
        return {"assunto": "Atraso", "corpo": "Vou atrasar."}

    monkeypatch.setattr(motor_claude, "perguntar_json", perguntar_json)
    config.set_setting("motor_ia", "claude")
    config.set_setting("privacidade_claude_aceita", "true")
    r = redator_email.escrever(PEDIDO, _falou("oi"))
    assert chamadas and redator["pedidos"] == [] and r["assunto"] == "Atraso"


def test_redator_com_claude_sem_aceite_usa_motor_local(monkeypatch, redator):
    from app import external_ai, motor_claude
    monkeypatch.setattr(external_ai, "get_client", lambda: pytest.fail("o Claude não pode ser chamado"))
    monkeypatch.setattr(motor_claude, "perguntar_json", lambda *a, **k: pytest.fail("o Claude não pode ser chamado"))
    config.set_setting("motor_ia", "claude")
    redator_email.escrever(PEDIDO, _falou("oi"))
    assert redator["pedidos"] == [PEDIDO]
