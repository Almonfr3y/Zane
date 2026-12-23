"""
Lê o anexo .ics de um convite formal (Google Agenda, Outlook, Teams).

Puro: sem rede e sem modelo. Na dúvida sobre o horário (fuso que não dá para
entender, arquivo quebrado) devolve None: quem chama não tem validação da
pessoa, então é melhor não adicionar do que adicionar na hora errada.
"""
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

MAX_TEXTO = 2000
_METODOS = ("REQUEST", "CANCEL")

# O Outlook e o Teams usam os nomes de fuso do Windows.
_WINDOWS = {
    "e. south america standard time": "America/Sao_Paulo", "sa eastern standard time": "America/Cayenne",
    "bahia standard time": "America/Bahia", "central brazilian standard time": "America/Cuiaba",
    "sa western standard time": "America/La_Paz", "sa pacific standard time": "America/Bogota",
    "tocantins standard time": "America/Araguaina", "argentina standard time": "America/Argentina/Buenos_Aires",
    "montevideo standard time": "America/Montevideo", "pacific sa standard time": "America/Santiago",
    "utc-02": "Etc/GMT+2", "eastern standard time": "America/New_York", "central standard time": "America/Chicago",
    "mountain standard time": "America/Denver", "us mountain standard time": "America/Phoenix",
    "pacific standard time": "America/Los_Angeles", "atlantic standard time": "America/Halifax",
    "central standard time (mexico)": "America/Mexico_City", "utc": "UTC", "greenwich standard time": "Atlantic/Reykjavik",
    "gmt standard time": "Europe/London", "w. europe standard time": "Europe/Berlin",
    "romance standard time": "Europe/Paris", "central europe standard time": "Europe/Budapest",
    "central european standard time": "Europe/Warsaw", "e. europe standard time": "Europe/Chisinau",
    "fle standard time": "Europe/Kiev", "gtb standard time": "Europe/Bucharest", "russian standard time": "Europe/Moscow",
    "israel standard time": "Asia/Jerusalem", "south africa standard time": "Africa/Johannesburg",
    "arabian standard time": "Asia/Dubai", "india standard time": "Asia/Calcutta", "china standard time": "Asia/Shanghai",
    "singapore standard time": "Asia/Singapore", "tokyo standard time": "Asia/Tokyo", "korea standard time": "Asia/Seoul",
    "aus eastern standard time": "Australia/Sydney", "new zealand standard time": "Pacific/Auckland",
}


def _linhas(ics: str) -> list[tuple[str, dict, str]]:
    """(nome, parâmetros, valor) de cada linha, com as linhas dobradas emendadas."""
    texto = re.sub(r"\r?\n[ \t]", "", ics.replace("\ufeff", ""))
    achadas = []
    for linha in texto.splitlines():
        m = re.match(r'([A-Za-z0-9-]+)((?:;[A-Za-z0-9-]+=(?:"[^"]*"|[^;:"]*)(?:,(?:"[^"]*"|[^;:",]*))*)*):(.*)$', linha)
        if m:
            parametros = dict(p.split("=", 1) for p in re.findall(r';([A-Za-z0-9-]+=(?:"[^"]*"|[^;"]*))', m.group(2)))
            achadas.append((m.group(1).upper(), {k.upper(): v.strip('"') for k, v in parametros.items()}, m.group(3)))
    return achadas


def _blocos(linhas: list, nome: str) -> list[list]:
    """O conteúdo de cada BEGIN:nome … END:nome, sem os blocos de dentro."""
    blocos, atual, fundo = [], None, 0
    for linha in linhas:
        if atual is None:
            if linha[0] == "BEGIN" and linha[2].strip().upper() == nome:
                atual, fundo = [], 0
        elif linha[0] == "BEGIN":
            fundo += 1
            atual.append(linha)
        elif linha[0] == "END":
            if fundo == 0:
                blocos.append(atual)
                atual = None
            else:
                fundo -= 1
                atual.append(linha)
        else:
            atual.append(linha)
    return blocos


def _so_do_topo(bloco: list) -> list:
    """Tira os blocos de dentro (o VALARM também tem DESCRIPTION)."""
    fora, fundo = [], 0
    for linha in bloco:
        if linha[0] == "BEGIN":
            fundo += 1
        elif linha[0] == "END":
            fundo -= 1
        elif fundo == 0:
            fora.append(linha)
    return fora


def _texto(valor: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), valor).strip()


def _fuso(tzid: str, linhas: list) -> tuple[tzinfo, str | None]:
    """(fuso, nome IANA ou None). Levanta ValueError se não dá para saber."""
    nome = tzid.strip()
    for tentativa in (nome, _WINDOWS.get(nome.lower()), "/".join(nome.strip("/").split("/")[-2:])):
        try:
            if tentativa:
                return ZoneInfo(tentativa), tentativa
        except (KeyError, ValueError, OSError):
            pass
    for bloco in _blocos(linhas, "VTIMEZONE"):
        if any(n == "TZID" and v.strip() == nome for n, _, v in bloco):
            deslocamentos = {v.strip() for n, _, v in bloco if n == "TZOFFSETTO"}
            m = re.fullmatch(r"([+-])(\d{2})(\d{2})(?:\d{2})?", next(iter(deslocamentos), ""))
            if m and len(deslocamentos) == 1:  # com horário de verão, não dá para saber qual vale
                delta = timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))
                return timezone(-delta if m.group(1) == "-" else delta), None
    raise ValueError("fuso desconhecido")


def _momento(parametros: dict, valor: str, linhas: list, fuso_padrao: tzinfo) -> tuple[datetime, bool, str | None]:
    """(data e hora com fuso, é dia inteiro, nome IANA do fuso)."""
    valor = valor.strip()
    if parametros.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", valor):
        return datetime.strptime(valor, "%Y%m%d").replace(tzinfo=fuso_padrao), True, None
    if valor.endswith("Z"):
        return datetime.strptime(valor, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc), False, "UTC"
    fuso, nome = _fuso(parametros["TZID"], linhas) if parametros.get("TZID") else (fuso_padrao, None)
    return datetime.strptime(valor, "%Y%m%dT%H%M%S").replace(tzinfo=fuso), False, nome


def _duracao(valor: str) -> timedelta:
    m = re.fullmatch(r"\+?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", valor.strip())
    if not m:
        raise ValueError("duração inválida")
    s, d, h, mi, seg = (int(x or 0) for x in m.groups())
    return timedelta(weeks=s, days=d, hours=h, minutes=mi, seconds=seg)


def ler(ics: str, fuso_padrao: tzinfo) -> dict | None:
    """Os dados do convite, ou None se não é um convite ou se não dá para confiar no horário."""
    linhas = _linhas(ics or "")
    metodo = next((v.strip().upper() for n, _, v in linhas if n == "METHOD"), "")
    if metodo not in _METODOS:
        return None
    # Uma série pode vir com ocorrências alteradas (RECURRENCE-ID): vale a principal.
    eventos = [_so_do_topo(b) for b in _blocos(linhas, "VEVENT")]
    eventos = [e for e in eventos if not any(n == "RECURRENCE-ID" for n, _, _ in e)]
    if len(eventos) != 1:
        return None
    campos = {}
    for nome, parametros, valor in eventos[0]:
        campos.setdefault(nome, (parametros, valor))

    def valor_de(nome: str) -> str:
        return _texto(campos[nome][1])[:MAX_TEXTO] if nome in campos else ""

    try:
        inicio, dia_inteiro, fuso = _momento(*campos["DTSTART"], linhas, fuso_padrao)
        if "DTEND" in campos:
            fim = _momento(*campos["DTEND"], linhas, fuso_padrao)[0]
        elif "DURATION" in campos:
            fim = inicio + _duracao(campos["DURATION"][1])
        else:
            fim = inicio + (timedelta(days=1) if dia_inteiro else timedelta(hours=1))
        sequencia = int(valor_de("SEQUENCE") or 0)
    except (KeyError, ValueError, OverflowError):
        return None
    if not valor_de("UID") or fim <= inicio:
        return None
    if valor_de("STATUS").upper() == "CANCELLED":
        metodo = "CANCEL"
    repeticao = [n + "".join(f";{k}={v}" for k, v in p.items()) + ":" + v_.strip()
                 for n, p, v_ in eventos[0] if n in ("RRULE", "EXDATE", "RDATE")]
    return {"metodo": metodo, "uid": valor_de("UID"), "sequencia": sequencia, "titulo": valor_de("SUMMARY"),
            "inicio": inicio, "fim": fim, "dia_inteiro": dia_inteiro, "fuso": fuso,
            "local": valor_de("LOCATION") or None, "descricao": valor_de("DESCRIPTION") or None,
            "repeticao": repeticao}
