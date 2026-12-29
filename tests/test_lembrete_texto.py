"""O que lembrar e quando, sem modelo. Quarta-feira, 16/12/2026, 14h."""
from datetime import datetime, time, timedelta, timezone

import pytest

from app import lembrete_texto as lt

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 16, 14, 0, tzinfo=BR)


def ler(texto, agora=AGORA, **kw):
    resto, achados = lt.separar(lt.limpar(texto))
    return resto, lt.quando(achados, agora, **kw)


@pytest.mark.parametrize("texto, resto, esperado", [
    ("pagar a conta de luz sexta às 10h", "pagar a conta de luz", "18/12 10:00"),
    ("pagar a conta de luz na sexta-feira às 10h30", "pagar a conta de luz", "18/12 10:30"),
    ("ligar para a Ana amanhã às 15:45", "ligar para a Ana", "17/12 15:45"),
    ("ligar para a Ana às 15h de amanhã", "ligar para a Ana", "17/12 15:00"),
    ("ligar para o João às 18h", "ligar para o João", "16/12 18:00"),
    ("tomar remédio às 8h", "tomar remédio", "17/12 08:00"),
    ("tomar remédio às 8", "tomar remédio", "16/12 20:00"),
    ("tomar remédio às 8 da manhã", "tomar remédio", "17/12 08:00"),
    ("tomar remédio às 8 e meia da noite", "tomar remédio", "16/12 20:30"),
    ("tomar remédio hoje à noite", "tomar remédio", "16/12 20:00"),
    ("buscar o carro amanhã de manhã", "buscar o carro", "17/12 09:00"),
    ("buscar o carro amanhã às 3h", "buscar o carro", "17/12 15:00"),
    ("buscar o carro amanhã às 03:00", "buscar o carro", "17/12 03:00"),
    ("almoçar com o Pedro sábado ao meio-dia", "almoçar com o Pedro", "19/12 12:00"),
    ("tirar o bolo do forno daqui a 20 minutos", "tirar o bolo do forno", "16/12 14:20"),
    ("tirar o bolo em meia hora", "tirar o bolo", "16/12 14:30"),
    ("sair daqui a uma hora e meia", "sair", "16/12 15:30"),
    ("daqui a 2 horas ligar para a mãe", "ligar para a mãe", "16/12 16:00"),
    ("renovar a CNH dia 20 de janeiro", "renovar a CNH", "20/01 09:00"),
    ("renovar a CNH no dia 5", "renovar a CNH", "05/01 09:00"),
    ("renovar a CNH 22/12 às 14h", "renovar a CNH", "22/12 14:00"),
    ("renovar a CNH daqui a 3 dias", "renovar a CNH", "19/12 09:00"),
    ("entregar o relatório até sexta", "entregar o relatório", "18/12 09:00"),
    ("arrumar o quarto no fim de semana", "arrumar o quarto", "19/12 09:00"),
    ("pagar amanhã a conta da luz", "pagar a conta da luz", "17/12 09:00"),
    ("ligar às 15h para o João", "ligar para o João", "16/12 15:00"),
    ("pagar a conta do dia 5 amanhã às 10h", "pagar a conta do dia 5", "17/12 10:00"),
    # O dia faz parte do nome, mas também diz quando.
    ("reunião de sexta às 10h", "reunião de sexta", "18/12 10:00"),
    # Nada que diga quando: o texto fica inteiro.
    ("pagar a conta do dia 5", "pagar a conta do dia 5", None),
    ("comprar as 2 passagens", "comprar as 2 passagens", None),
    ("comprar 3 pães", "comprar 3 pães", None),
    ("comprar o jornal de hoje", "comprar o jornal de hoje", None),
    ("comprar pão", "comprar pão", None),
    ("ler o capítulo 12", "ler o capítulo 12", None),
    ("pay the rent tomorrow at 3pm", "pay the rent", "17/12 15:00"),
])
def test_texto_e_quando(texto, resto, esperado):
    r, q = ler(texto)
    assert r == resto and q.erro is None
    assert (q.momento.strftime("%d/%m %H:%M") if q.momento else None) == esperado


@pytest.mark.parametrize("texto, resto, repete, primeiro", [
    ("tomar remédio todo dia às 8h", "tomar remédio", "dia", "17/12 08:00"),
    ("tomar remédio todos os dias às 22h", "tomar remédio", "dia", "16/12 22:00"),
    ("toda segunda às 7h levar o lixo", "levar o lixo", "semana:0", "21/12 07:00"),
    ("treinar toda segunda, quarta e sexta às 18h", "treinar", "semana:0,2,4", "16/12 18:00"),
    ("treinar todas as terças-feiras", "treinar", "semana:1", "22/12 09:00"),
    ("bater ponto de segunda a sexta às 8h", "bater ponto", "uteis", "17/12 08:00"),
    ("bater ponto todo dia útil às 13h", "bater ponto", "uteis", "17/12 13:00"),
    ("pagar o aluguel todo dia 5", "pagar o aluguel", "mes:5", "05/01 09:00"),
    ("pagar o aluguel todo dia 5 às 10h", "pagar o aluguel", "mes:5", "05/01 10:00"),
    ("beber água todo dia 8h", "beber água", "dia", "17/12 08:00"),
])
def test_repeticao(texto, resto, repete, primeiro):
    r, q = ler(texto)
    assert (r, q.repete, q.momento.strftime("%d/%m %H:%M")) == (resto, repete, primeiro)


@pytest.mark.parametrize("texto, erro", [
    ("pagar a conta hoje às 9h", "lembrete_ja_passou"),
    ("pagar a conta 31/02", "lembrete_data_invalida"),
    ("pagar a conta às 27h", "lembrete_hora_invalida"),
])
def test_erros(texto, erro):
    assert ler(texto)[1].erro == erro


def test_hoje_depois_das_nove_fica_sem_aviso():
    q = ler("pagar a conta hoje")[1]
    assert q.momento.date() == AGORA.date() and not q.avisar and not q.tem_hora


def test_mes_curto_usa_o_ultimo_dia():
    fim_de_janeiro = datetime(2027, 1, 31, 10, 0, tzinfo=BR)
    assert lt.proxima("mes:31", time(9), fim_de_janeiro).strftime("%d/%m") == "28/02"


def test_dia_util_pula_o_fim_de_semana():
    sexta = datetime(2026, 12, 18, 10, 0, tzinfo=BR)
    assert lt.proxima("uteis", time(9), sexta).strftime("%d/%m") == "21/12"
