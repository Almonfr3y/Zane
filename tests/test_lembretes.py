"""Lembretes e tarefas: banco, chat, API e avisos. Nenhum teste chama o modelo."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import google_agenda, lembretes, main, orchestrator
from tests.test_orquestrador_ferramentas import ambiente, modelo  # noqa: F401 (fixtures)

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 16, 14, 0, tzinfo=BR)  # quarta-feira


def diz(texto, agora=AGORA):
    r = lembretes.responder(texto, agora)
    return r and r["response"]


def textos(agora=AGORA):
    return [l["texto"] for l in lembretes.abertos(agora)]


@pytest.mark.parametrize("pedido, texto, trecho", [
    ("me lembra de pagar a conta de luz sexta às 10h", "pagar a conta de luz", "sexta, 18/12 às 10:00"),
    ("Zane, me lembre amanhã às 9h de ligar para a Ana", "ligar para a Ana", "amanhã às 09:00"),
    ("pode me lembrar de comprar pão hoje às 18h?", "comprar pão", "hoje às 18:00"),
    ("lembra-me do dentista amanhã às 15h", "dentista", "amanhã às 15:00"),
    ("me lembra que eu tenho que buscar o Léo às 17h", "buscar o Léo", "hoje às 17:00"),
    ("não me deixa esquecer de tomar remédio às 22h", "tomar remédio", "hoje às 22:00"),
    ("me avisa daqui a 20 minutos para tirar o bolo", "tirar o bolo", "hoje às 14:20"),
    ("cria um lembrete para pagar o aluguel dia 5", "pagar o aluguel", "05/01"),
    ("cria uma tarefa para revisar o TCC", "revisar o TCC", "Sem data de aviso"),
    ("nova tarefa: matemática cap. 3", "matemática cap. 3", "Sem data de aviso"),
    ("adiciona comprar ração na minha lista de tarefas", "comprar ração", "Sem data de aviso"),
    ("me lembra de comprar pão", "comprar pão", "Sem data de aviso"),
    ("me lembra de tomar vitamina todo dia às 8h", "tomar vitamina", "amanhã às 08:00 (todo dia)"),
    ("me lembra de estudar das 14h às 16h amanhã", "estudar", "amanhã às 14:00"),
    ("me lembra da prova de quinta", "prova de quinta", "amanhã"),
    ("coloca um lembrete pras 21h: tirar o lixo", "tirar o lixo", "hoje às 21:00"),
    ("anota aí: comprar café", "comprar café", "Sem data de aviso"),
    ("anota que preciso devolver o livro na quinta", "devolver o livro", "amanhã"),
    ("me lembre de levar o guarda-chuva amanhã cedo", "levar o guarda-chuva", "amanhã às 08:00"),
    ("me lembra que dia 12 é aniversário da minha mãe", "aniversário da minha mãe", "12/01"),
    ("adiciona na lista de tarefas arrumar o armário", "arrumar o armário", "Sem data de aviso"),
    ("cria um lembrete pra eu tomar o antibiótico às 19h", "tomar o antibiótico", "hoje às 19:00"),
    ("remind me to call mom tomorrow at 3pm", "call mom", "amanhã às 15:00"),
])
def test_criar_pelo_chat(banco_temporario, pedido, texto, trecho):
    assert trecho in diz(pedido)
    assert textos() == [texto]


@pytest.mark.parametrize("texto", [
    "me lembra o que é fotossíntese", "me lembra quem foi Machado de Assis?", "me lembra de como se faz bolo",
    "me lembra qual é a capital da Austrália", "me lembra do que conversamos ontem", "me lembra da nossa conversa",
    "me avisa quando chegar e-mail da Ana", "me avisa se chover amanhã", "você lembra de mim?",
    "cria uma tarefa de matemática para o 5º ano", "o que é uma tarefa?", "como organizar minhas tarefas?",
    "marca dentista sexta às 15h", "o que tenho amanhã?", "cancela o dentista", "mude idioma para inglês",
    "terminei o livro ontem", "adia a reunião para sexta", "qual a origem da palavra lembrete?", "bom dia",
    "faz uma lista de compras", "adiciona leite na lista de compras",
])
def test_o_que_nao_e_lembrete_segue_o_fluxo(banco_temporario, texto):
    assert diz(texto) is None and textos() == []


@pytest.mark.parametrize("texto, trecho", [
    ("me lembra amanhã às 10h", "Lembrar de quê?"),
    ("me lembra de pagar a luz hoje às 9h", "já passou"),
    ("me lembra de pagar a luz 31/02", "essa data"),
    ("me lembra de trocar o filtro a cada 3 meses", "não sei repetir"),
    ("me lembra de tomar água toda segunda de 2 em 2 horas", "não sei repetir"),
    ("me lembra de tomar água a cada 2 minutos", "menor intervalo"),
])
def test_pedido_incompleto_nao_guarda_nada(banco_temporario, texto, trecho):
    assert trecho in diz(texto) and textos() == []


def test_lista_separa_os_grupos(banco_temporario):
    ontem = AGORA - timedelta(days=1)
    diz("me lembra de pagar a água às 18h", ontem)
    diz("me lembra de comprar pão às 19h")
    diz("me lembra de ligar para a Ana sexta às 10h")
    diz("tarefa: estudar")
    r = diz("quais são minhas tarefas?")
    assert [r.index(x) for x in ("Atrasados", "água", "Hoje", "pão", "Próximos", "Ana", "Sem data", "estudar")] == sorted(
        r.index(x) for x in ("Atrasados", "água", "Hoje", "pão", "Próximos", "Ana", "Sem data", "estudar"))
    hoje = diz("o que falta fazer hoje?")
    assert "pão" in hoje and "água" in hoje and "Ana" not in hoje and "estudar" not in hoje
    assert "Nenhuma tarefa" in diz("tarefas de amanhã")


@pytest.mark.parametrize("pedido", ["mostra meus lembretes", "tarefas", "o que falta fazer?", "tenho alguma coisa pendente?", "tenho alguma pendência?",
                                    "what are my tasks?"])
def test_pede_a_lista(banco_temporario, pedido):
    diz("tarefa: estudar")
    assert "estudar" in diz(pedido)


@pytest.mark.parametrize("pedido", ["marca pagar a luz como feito", "risca a tarefa da luz", "já fiz a tarefa da luz",
                                    "conclui o lembrete da luz", "terminei de pagar a luz", "já paguei a luz"])
def test_concluir(banco_temporario, pedido):
    diz("me lembra de pagar a luz sexta às 10h")
    diz("tarefa: estudar")
    assert diz(pedido) == "Feito: pagar a luz."
    assert textos() == ["estudar"]


def test_apagar_e_adiar(banco_temporario):
    diz("me lembra de pagar a luz amanhã às 10h")
    assert "sexta, 18/12 às 10:00" in diz("adia o lembrete da luz para sexta")
    assert "hoje às 20:00" in diz("adia pagar a luz para hoje às 20h")
    assert "Para quando?" in diz("adia o lembrete da luz")
    assert diz("cancela o lembrete da luz") == "Apaguei da sua lista: pagar a luz."
    assert textos() == []


def test_com_dois_parecidos_pergunta_e_nao_mexe(banco_temporario):
    diz("tarefa: pagar a luz")
    diz("tarefa: pagar a água")
    assert "Qual deles?" in diz("apaga a tarefa pagar")
    assert "Não encontrei" in diz("apaga o lembrete do dentista")
    assert "Qual deles?" in diz("apaga todos os lembretes")
    assert len(textos()) == 2


def test_aviso_sai_uma_vez_e_sobrevive_ao_pc_desligado(banco_temporario):
    diz("me lembra de pagar a luz às 18h")
    assert lembretes.para_avisar(AGORA) == []
    depois = AGORA + timedelta(days=2)
    (aviso,) = lembretes.para_avisar(depois)
    assert aviso["atrasado"]
    assert lembretes.marcar_avisado(aviso["id"], aviso["quando"])
    assert not lembretes.marcar_avisado(aviso["id"], aviso["quando"])
    assert lembretes.para_avisar(depois) == [] and textos(depois) == ["pagar a luz"]


def test_adiar_volta_a_avisar_e_o_aviso_antigo_nao_vale(banco_temporario):
    diz("me lembra de pagar a luz às 18h")
    depois = AGORA + timedelta(hours=5)
    (aviso,) = lembretes.para_avisar(depois)
    lembretes.adiar(aviso["id"], depois + timedelta(minutes=10), True, depois)
    assert not lembretes.marcar_avisado(aviso["id"], aviso["quando"])
    assert lembretes.para_avisar(depois) == []
    assert len(lembretes.para_avisar(depois + timedelta(minutes=10))) == 1


def test_rotina_volta_na_proxima_vez(banco_temporario):
    diz("me lembra de tomar remédio todo dia às 8h")
    # Quatro dias desligado: um aviso só, o de hoje.
    depois = AGORA + timedelta(days=4)
    (aviso,) = lembretes.para_avisar(depois)
    assert aviso["quando"].startswith("2026-12-20T08:00")
    assert "amanhã às 08:00" in diz("já fiz a tarefa do remédio", depois)
    # Adiar um dia não muda o horário da rotina.
    seguinte = datetime(2026, 12, 21, 8, 0, tzinfo=BR)
    lembretes.adiar(aviso["id"], seguinte + timedelta(minutes=30), True, seguinte)
    assert lembretes.concluir(aviso["id"], seguinte + timedelta(hours=1))["quando"].startswith("2026-12-22T08:00")


def test_chat_nao_passa_pelo_modelo_e_a_lista_fica_fora_do_historico(ambiente, monkeypatch):  # noqa: F811
    r = orchestrator.handle_command("me lembra de pagar a luz amanhã às 10h", "c1")
    assert r["source"] == "lembrete" and "10:00" in r["response"]
    r = orchestrator.handle_command("meus lembretes", "c1")
    assert r["source"] == "lembretes" and "pagar a luz" in r["response"]
    from app import conversation
    assert "pagar a luz" not in conversation.obter_historico_recente("c1")[-1]["content"]


def test_agenda_traz_as_tarefas_do_dia(ambiente, monkeypatch):  # noqa: F811
    monkeypatch.setattr(google_agenda, "conectado", lambda: True)
    monkeypatch.setattr(google_agenda, "listar_eventos", lambda *a, **k: [])
    orchestrator.handle_command("me lembra de pagar a luz amanhã às 10h", "c1")
    assert "pagar a luz" in orchestrator.handle_command("o que tenho amanhã?", "c1")["response"]
    assert "pagar a luz" not in orchestrator.handle_command("o que tenho depois de amanhã?", "c1")["response"]


def test_api(banco_temporario):
    c = TestClient(main.app, headers={"X-API-Key": "test-api-key"})
    assert TestClient(main.app).get("/lembretes").status_code in (401, 403)
    assert c.post("/lembretes", json={"texto": "pagar a conta 31/02"}).status_code == 400
    novo = c.post("/lembretes", json={"texto": "pagar a luz daqui a 10 minutos"})
    assert novo.status_code == 201 and novo.json()["texto"] == "pagar a luz"
    i = novo.json()["id"]
    assert c.get("/lembretes/avisos").json() == []
    assert c.post(f"/lembretes/{i}/adiar", json={"minutos": 0}).status_code == 422
    assert c.post(f"/lembretes/{i}/adiar", json={"minutos": 60}).status_code == 200
    assert c.post(f"/lembretes/{i}/feito").json()["situacao"] == "feito"
    assert c.post(f"/lembretes/{i}/feito").status_code == 404
    assert c.delete(f"/lembretes/{i}").status_code == 404
    assert c.get("/lembretes").json() == []


def test_mudar_so_o_horario_mantem_o_dia(banco_temporario):
    diz("me lembra de pagar a luz sexta às 10h")
    assert "sexta, 18/12 às 11:00" in diz("muda o lembrete da luz para as 11h")
    diz("me lembra do futebol toda quinta às 18:30")
    r = diz("muda o lembrete do futebol para as 19h")
    assert "amanhã às 19:00 (toda quinta)" in r
    (l,) = [l for l in lembretes.abertos(AGORA) if l["texto"] == "futebol"]
    assert lembretes.concluir(l["id"], AGORA)["quando"].startswith("2026-12-24T19:00")


@pytest.mark.parametrize("resposta, falsa", [
    ("Claro! Vou te lembrar amanhã.", True), ("Pode deixar, te avisarei às 10h.", True),
    ("Para se lembrar da fórmula, pense num triângulo.", False)])
def test_promessa_do_modelo_e_barrada(resposta, falsa):
    assert orchestrator._alega_acao_que_nao_fez(resposta) is falsa
