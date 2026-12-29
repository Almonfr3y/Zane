"""O dia e o nome do evento saem do que a pessoa escreveu, não do que o modelo entendeu."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import busca_evento, corrige_evento, orchestrator
from tests.test_orquestrador_ferramentas import ambiente, eventos_criados, modelo  # noqa: F401 (fixtures)

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 16, 14, 0, tzinfo=BR)  # quarta-feira


def _corrigir(texto, inicio="2026-12-17T10:00:00-03:00", titulo="Dentista", **extra):
    return corrige_evento.corrigir({"titulo": titulo, "inicio": inicio, **extra}, texto, AGORA)


@pytest.mark.parametrize("texto,dia", [
    ("agenda reunião com o João sexta às 10", "2026-12-18"),
    ("marca dentista amanhã às 10h", "2026-12-17"),
    ("marca dentista hoje às 18h", "2026-12-16"),
    ("marca dentista depois de amanhã às 10h", "2026-12-18"),
    ("marca dentista quarta às 10h", "2026-12-23"),  # hoje é quarta
    ("marca dentista sexta que vem às 10h", "2026-12-18"),
    ("marca dentista na sexta da semana que vem às 10h", "2026-12-25"),
    ("marca dentista terça da semana que vem às 10h", "2026-12-22"),
    ("marca dentista dia 20 às 10h", "2026-12-20"),
    ("marca dentista dia 5 às 10h", "2027-01-05"),
    ("marca dentista dia 20 de janeiro às 10h", "2027-01-20"),
    ("marca dentista 3 de março de 2027 às 10h", "2027-03-03"),
    ("marca dentista 22/12 às 10h", "2026-12-22"),
    ("marca dentista 05/02/27 às 10h", "2027-02-05"),
    ("marca dentista dia 5 do mês que vem às 10h", "2027-01-05"),
    ("marca dentista daqui a 3 dias às 10h", "2026-12-19"),
    ("marca dentista daqui a duas semanas às 10h", "2026-12-30"),
    ("marca dentista segunda-feira dia 21 às 10h", "2026-12-21"),
    ("book dentist next week on friday at 10", "2026-12-25"),
    ("schedule dentist January 20th at 10", "2027-01-20"),
])
def test_dia_do_pedido_vence_o_do_modelo(texto, dia):
    assert _corrigir(texto)["inicio"] == f"{dia}T10:00:00-03:00"


def test_sem_dia_no_pedido_fica_o_do_modelo():
    assert _corrigir("marca dentista às 10h")["inicio"] == "2026-12-17T10:00:00-03:00"


def test_dois_dias_no_pedido():
    texto = "marca na sexta a entrega do trabalho de segunda"
    assert _corrigir(texto, inicio="2026-12-18T10:00:00-03:00")["inicio"] == "2026-12-18T10:00:00-03:00"
    assert _corrigir(texto, inicio="2026-12-19T10:00:00-03:00")["inicio"] is None  # vira pergunta


@pytest.mark.parametrize("fim,esperado", [
    ("2026-12-17T11:30:00-03:00", "2026-12-18T11:30:00-03:00"),
    ("2026-12-19T11:30:00-03:00", "2026-12-18T11:30:00-03:00"),  # fim noutro dia, também inventado
    ("2026-12-18T01:00:00-03:00", "2026-12-19T01:00:00-03:00"),  # passa da meia-noite
    ("2026-12-17T10:00:00-03:00", None),
])
def test_fim_acompanha_o_dia(fim, esperado):
    assert _corrigir("marca reunião sexta das 10h às 11h30", fim=fim)["fim"] == esperado


def test_varios_dias_mantem_a_duracao():
    r = _corrigir("marca viagem sexta por 3 dias", titulo="Viagem", fim="2026-12-20T10:00:00-03:00")
    assert r["fim"] == "2026-12-21T10:00:00-03:00"


@pytest.mark.parametrize("texto,do_modelo,titulo", [
    ("marca médico amanhã às 9h", "Dentista", "Médico"),
    ("marca médico amanhã às 9h", "Consulta Médica", "Médico"),
    ("marque dentista para amanha as 15h", "marque dentista", "Dentista"),
    ("agenda reunião com o João sexta às 10", "Reunião com o João", "Reunião com o João"),
    ("agenda reuniao com joao sexta as 10", "Reunião com o João", "Reunião com o João"),
    ("agenda reunião com o João sexta às 10", "Reunião importante", "Reunião com o João"),
    ("Zane, por favor marca uma consulta com a Dra. Ana dia 20 às 14:30", "Dentista", "Consulta com a Dra Ana"),
    ("marca na minha agenda aula de inglês toda quinta às 19h", "Dentista", "Aula de inglês"),
    ("cria um evento de aniversário da Bia 22/12 às 20h", "Evento", "Aniversário da Bia"),
    ("marca academia das 7h às 8h amanhã", "Dentista", "Academia"),
    ("marca almoço com a mãe no domingo ao meio-dia", "Dentista", "Almoço com a mãe"),
    ("marca prova de cálculo 2 sexta às 8 da manhã", "Dentista", "Prova de cálculo 2"),
    ("book dentist tomorrow at 3pm", "Meeting", "Dentist"),
    ("marca academia amanhã às 7h", "academia", "Academia"),
    ("marca ele pra sexta", "Dentista", "Dentista"),  # o nome está na conversa, só o modelo sabe
    ("sexta às 10", "Dentista", "Dentista"),
    ("tenho que levar o carro na oficina amanhã às 9", "Oficina", "Oficina"),
])
def test_nome_do_pedido(texto, do_modelo, titulo):
    assert _corrigir(texto, titulo=do_modelo)["titulo"] == titulo


def test_observacao_e_local_inventados_saem():
    r = _corrigir("marca reunião sexta na sala 4 sobre o orçamento", titulo="Reunião", local="Sala 4",
                  descricao="Sobre o orçamento")
    assert r["local"] == "Sala 4" and r["descricao"] == "Sobre o orçamento"
    r = _corrigir("marca reunião sexta", titulo="Reunião", local="Escritório", descricao="Reunião sobre o projeto XYZ")
    assert "local" not in r and "descricao" not in r


@pytest.mark.parametrize("ruim", [None, 3, "", "amanhã"])
def test_argumentos_ruins_nao_quebram(ruim):
    assert corrige_evento.corrigir({"inicio": ruim, "titulo": ruim, "fim": ruim}, "marca médico sexta", AGORA)["titulo"] == "Médico"


def test_desmarcar_tambem_entende_mes_por_extenso():
    assert busca_evento.dias_no_texto("desmarca o dentista de 20 de janeiro", AGORA.date()) == {date(2027, 1, 20)}


def test_no_chat_a_proposta_ja_sai_certa(modelo, eventos_criados):
    amanha = datetime.now().astimezone().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
    errado = amanha + timedelta(days=3)
    modelo["resposta"] = {"conteudo": "", "chamadas": [{"nome": "criar_evento", "argumentos": {
        "titulo": "Dentista", "inicio": errado.isoformat(), "descricao": "Revisão preventiva"}}]}
    orchestrator.handle_command("marca médico amanhã às 9h", "c1")
    orchestrator.handle_command("sim", "c1")
    (evento,) = eventos_criados
    assert (evento["titulo"], evento["inicio"], evento["descricao"]) == ("Médico", amanha, None)
