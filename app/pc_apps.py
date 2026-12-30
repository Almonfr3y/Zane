"""
Abrir aplicativos (pelos arquivos `.desktop`) e pastas.

Os programas abrem separados do Zane, para continuarem se ele fechar, e sem herdar
as senhas do `.env` nem as variáveis do AppImage, que quebram outros programas.
"""
import configparser
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app import pc_conferir

ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
ESPERA_S = 0.5  # quem falha ao abrir costuma falhar logo

_PREFIXOS_PRIVADOS = ("ZANE_", "GMAIL_", "GOOGLE_", "ANTHROPIC_", "OPENAI_", "OLLAMA_")
_PRIVADAS = {"API_KEY", "LICENSE_KEY", "SEARCH_API_KEY"}
_DO_APPIMAGE = {"APPDIR", "APPIMAGE", "ARGV0", "OWD", "LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH",
                "CHROME_DESKTOP"}


@dataclass(frozen=True)
class App:
    nome: str
    arquivo: Path


def _nomes_no_env() -> set[str]:
    try:
        with open(ENV_PATH, encoding="utf-8") as f:
            linhas = [linha.strip().removeprefix("export ") for linha in f]
    except (OSError, UnicodeDecodeError):
        return set()
    return {linha.split("=", 1)[0].strip() for linha in linhas if "=" in linha and not linha.startswith("#")}


def ambiente_limpo() -> dict[str, str]:
    """O ambiente para outros programas: sem segredos do Zane e sem o que é só do AppImage."""
    fora = _PRIVADAS | _DO_APPIMAGE | _nomes_no_env()
    montagem = os.environ.get("APPDIR", "").rstrip("/")
    ambiente = {}
    for nome, valor in os.environ.items():
        if nome in fora or nome.startswith(_PREFIXOS_PRIVADOS):
            continue
        if montagem and montagem in valor:
            valor = ":".join(p for p in valor.split(":") if p != montagem and not p.startswith(montagem + "/"))
            if not valor:
                continue
        ambiente[nome] = valor
    return ambiente


def _pastas() -> list[Path]:
    """Onde ficam os `.desktop`, do que vale mais para o que vale menos."""
    dados = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    sistema = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    bases = [dados, *sistema, os.path.join(dados, "flatpak/exports/share"), "/var/lib/flatpak/exports/share"]
    return [Path(b) / "applications" for b in dict.fromkeys(bases) if b]


def _ler(arquivo: Path):
    leitor = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
    leitor.optionxform = str  # "Name[pt_BR]" diferencia maiúsculas
    try:
        leitor.read(arquivo, encoding="utf-8")
        return leitor["Desktop Entry"]
    except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
        return None


def _visivel(entrada) -> bool:
    if entrada.get("Type") != "Application" or not entrada.get("Name"):
        return False
    if "true" in (entrada.get("NoDisplay", "").lower(), entrada.get("Hidden", "").lower()):
        return False
    return not entrada.get("TryExec") or shutil.which(entrada["TryExec"]) is not None


def _instalados():
    """(arquivo, entrada) de cada aplicativo visível. O do usuário esconde o de mesmo nome no sistema."""
    vistos = set()
    for pasta in _pastas():
        for arquivo in sorted(pasta.rglob("*.desktop")):
            ident = str(arquivo.relative_to(pasta)).replace("/", "-")
            if ident in vistos:
                continue
            vistos.add(ident)
            entrada = _ler(arquivo)
            if entrada is not None and _visivel(entrada):
                yield arquivo, entrada


def _nivel(pedidas: list[str], entrada) -> int | None:
    """0: nome igual; 1: o nome tem todas as palavras; 2: bate com a descrição curta ou as palavras-chave."""
    def textos(*campos):
        return [entrada[c] for campo in campos for c in (campo, f"{campo}[pt_BR]", f"{campo}[pt]") if entrada.get(c)]
    colado = "".join(pedidas)
    nomes = [pc_conferir.palavras(n) for n in textos("Name")]
    if any("".join(n) == colado for n in nomes):
        return 0
    if any(set(pedidas) <= set(n) for n in nomes):
        return 1
    chaves = [pc_conferir.palavras(c) for lista in textos("Keywords") for c in lista.split(";")]
    genericos = [pc_conferir.palavras(g) for g in textos("GenericName")]
    if any("".join(c) == colado for c in chaves) or any(set(pedidas) <= set(g) for g in genericos):
        return 2
    return None


def achar_apps(nome: str) -> list[App]:
    """Os aplicativos instalados que melhor batem com o nome; mais de um quando empata."""
    pedidas = [p for p in pc_conferir.palavras(nome) if p not in pc_conferir.LIGACAO]
    if not pedidas:
        return []
    achados = []
    for arquivo, entrada in _instalados():
        nivel = _nivel(pedidas, entrada)
        if nivel is not None:
            titulo = entrada.get("Name[pt_BR]") or entrada.get("Name[pt]") or entrada["Name"]
            achados.append((nivel, App(titulo, arquivo)))
    melhor = min((n for n, _ in achados), default=None)
    return sorted((a for n, a in achados if n == melhor), key=lambda a: a.nome.lower())


def _abrir(argv: list[str]) -> bool:
    try:
        processo = subprocess.Popen(argv, env=ambiente_limpo(), start_new_session=True, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    try:
        return processo.wait(timeout=ESPERA_S) == 0
    except subprocess.TimeoutExpired:
        return True  # continua rodando: abriu


def abrir_app(app: App) -> bool:
    return _abrir(["gio", "launch", str(app.arquivo)])


def abrir_pasta(p: Path) -> bool:
    return _abrir(["xdg-open", str(p)])
