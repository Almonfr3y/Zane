"""Leitura do anexo .ics dos convites (app/convite_ics.py)."""
from datetime import datetime, timedelta, timezone

import pytest

from app import convite_ics

BR = timezone(timedelta(hours=-3))


def ics(*evento, metodo="REQUEST", antes=""):
    corpo = "\r\n".join(evento)
    return (f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nMETHOD:{metodo}\r\n{antes}BEGIN:VEVENT\r\nUID:abc@google.com\r\n"
            f"{corpo}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


def ler(*evento, **k):
    return convite_ics.ler(ics(*evento, **k), BR)


def test_convite_do_google_em_utc_com_linha_dobrada_e_escapes():
    c = ler("DTSTART:20261224T180000Z", "DTEND:20261224T190000Z", "SEQUENCE:2",
            "SUMMARY:Reunião com o Jo", " ão\\, projeto", "LOCATION:Sala 2",
            'ATTENDEE;CN="Silva; Ana: RH";PARTSTAT=NEEDS-ACTION:mailto:ana@exemplo.com',
            "DESCRIPTION:Pauta\\nMeet: https://meet.google.com/abc",
            "BEGIN:VALARM", "DESCRIPTION:lembrete", "TRIGGER:-PT10M", "END:VALARM")
    assert c["titulo"] == "Reunião com o João, projeto" and c["sequencia"] == 2 and c["metodo"] == "REQUEST"
    assert c["inicio"].astimezone(BR) == datetime(2026, 12, 24, 15, tzinfo=BR)
    assert c["fim"] - c["inicio"] == timedelta(hours=1) and c["fuso"] == "UTC" and c["uid"] == "abc@google.com"
    assert c["local"] == "Sala 2" and c["descricao"] == "Pauta\nMeet: https://meet.google.com/abc"


@pytest.mark.parametrize("tzid,iana", [
    ("E. South America Standard Time", "America/Sao_Paulo"), ("America/Sao_Paulo", "America/Sao_Paulo"),
    ('"E. South America Standard Time"', "America/Sao_Paulo"),
    ("/freeassociation.sourceforge.net/America/Sao_Paulo", "America/Sao_Paulo")])
def test_fuso_do_outlook_e_iana(tzid, iana):
    c = ler(f"DTSTART;TZID={tzid}:20261224T150000", f"DTEND;TZID={tzid}:20261224T153000", "SUMMARY:X")
    assert c["inicio"].astimezone(BR) == datetime(2026, 12, 24, 15, tzinfo=BR) and c["fuso"] == iana


def _vtimezone(*deslocamentos):
    partes = "".join(f"BEGIN:STANDARD\r\nTZOFFSETTO:{d}\r\nEND:STANDARD\r\n" for d in deslocamentos)
    return f"BEGIN:VTIMEZONE\r\nTZID:Personalizado\r\n{partes}END:VTIMEZONE\r\n"


def test_fuso_desconhecido_usa_o_vtimezone_ou_desiste():
    linhas = ("DTSTART;TZID=Personalizado:20261224T150000", "SUMMARY:X")
    assert ler(*linhas, antes=_vtimezone("-0300"))["inicio"] == datetime(2026, 12, 24, 15, tzinfo=BR)
    assert ler(*linhas, antes=_vtimezone("-0300", "-0200")) is None  # com horário de verão, seria chute
    assert ler(*linhas) is None


def test_dia_inteiro_duracao_e_sem_fim():
    c = ler("DTSTART;VALUE=DATE:20261224", "DTEND;VALUE=DATE:20261226", "SUMMARY:X")
    assert c["dia_inteiro"] and (c["fim"] - c["inicio"]).days == 2
    assert ler("DTSTART:20261224T180000Z", "DURATION:PT1H30M")["fim"].minute == 30
    c = ler("DTSTART:20261224T180000", "SUMMARY:X")
    assert c["inicio"] == datetime(2026, 12, 24, 18, tzinfo=BR) and c["fim"] - c["inicio"] == timedelta(hours=1)


def test_repeticao():
    c = ler("DTSTART;TZID=America/Sao_Paulo:20261224T150000", "RRULE:FREQ=WEEKLY;BYDAY=TH",
            "EXDATE;TZID=America/Sao_Paulo:20261231T150000")
    assert c["repeticao"] == ["RRULE:FREQ=WEEKLY;BYDAY=TH", "EXDATE;TZID=America/Sao_Paulo:20261231T150000"]


def test_cancelamento():
    assert ler("DTSTART:20261224T180000Z", metodo="CANCEL")["metodo"] == "CANCEL"
    assert ler("DTSTART:20261224T180000Z", "STATUS:CANCELLED")["metodo"] == "CANCEL"


@pytest.mark.parametrize("texto", [
    "", "isto não é um calendário", ics("DTSTART:20261224T180000Z", metodo="REPLY"),
    ics("DTSTART:20261224T180000Z", metodo="PUBLISH"), ics("SUMMARY:sem data"), ics("DTSTART:2026-12-24"),
    ics("DTSTART:20261224T180000Z", "DTEND:20261224T170000Z"),
    ics("DTSTART:20261224T180000Z", "RECURRENCE-ID:20261224T180000Z"),
    ics("DTSTART:20261224T180000Z")[:90]])
def test_o_que_nao_e_convite_claro_vira_none(texto):
    assert convite_ics.ler(texto, BR) is None
