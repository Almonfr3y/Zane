"""
Instalar aplicativos do repositório oficial (pacman) ou do Flathub. Nunca do AUR.

Procurar só consulta. Instalar roda depois da confirmação no cartão, um por vez. A
senha é pedida pela janela do sistema (pkexec): o Zane nunca a vê. A lista de
pacotes não é atualizada daqui, porque isso pode deixar um Arch pela metade.
"""
import logging
import re
import shutil
import subprocess
import tempfile
import threading

from app import i18n, pc_apps, pc_conferir

logger = logging.getLogger("zane.pc_instalar")

PRAZO_CONSULTA_S = 10
MAX_OPCOES = 5
_RE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9@._+-]*")

# Na ordem: a falta de internet também aparece como "failed retrieving file".
_FALHAS = (
    ("unable to lock database", "pc_pacman_ocupado"),
    ("could not resolve host", "pc_sem_internet"),
    ("no space left", "pc_disco_cheio"),
    ("not enough free disk space", "pc_disco_cheio"),
    ("failed retrieving file", "pc_sistema_desatualizado"),
    ("error 404", "pc_sistema_desatualizado"),
    ("not allowed for user", "pc_senha_cancelada"),
)


def disponivel() -> bool:
    """Há de onde instalar neste computador?"""
    return bool((shutil.which("pacman") and shutil.which("pkexec")) or shutil.which("flatpak"))


def _ambiente() -> dict[str, str]:
    return {**pc_apps.ambiente_limpo(), "LC_ALL": "C"}  # saída em inglês, para ler sem depender do idioma


def _consultar(*argv: str) -> str | None:
    """A saída do comando, ou None se ele falhar, faltar ou demorar demais."""
    try:
        r = subprocess.run(list(argv), capture_output=True, text=True, timeout=PRAZO_CONSULTA_S, env=_ambiente())
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def _instalado(pacote: dict) -> bool:
    if pacote["origem"] == "pacman":
        return _consultar("pacman", "-Q", pacote["id"]) is not None
    return _consultar("flatpak", "info", pacote["id"]) is not None


def _pacote(ident: str, nome: str, origem: str, versao: str = "", descricao: str = "", tamanho: str | None = None) -> dict:
    pacote = {"id": ident, "nome": nome, "origem": origem, "versao": versao, "tamanho": tamanho, "descricao": descricao}
    return {**pacote, "instalado": _instalado(pacote)}


def _pacman_exato(palavras: list[str]) -> dict | None:
    if not shutil.which("pacman"):
        return None
    for nome in dict.fromkeys(("-".join(palavras), "".join(palavras))):
        saida = _consultar("pacman", "-Si", nome)
        if saida:
            # Vários repositórios têm o mesmo pacote: vale o primeiro, que é o que o pacman instala.
            campos = dict(re.findall(r"^([^:\n]+?)\s*: (.*)$", saida.split("\n\n")[0], flags=re.M))
            if campos.get("Name") == nome:
                return _pacote(nome, nome, "pacman", campos.get("Version", ""), campos.get("Description", ""),
                               campos.get("Download Size"))
    return None


def _pacman_parecidos(palavras: list[str]) -> list[dict]:
    if not shutil.which("pacman"):
        return []
    saida = _consultar("pacman", "-Ss", f"^{'.?'.join(palavras)}") or ""
    achados = {}
    for nome, versao, descricao in re.findall(r"^[^\s/]+/(\S+) (\S+).*\n\s+(.*)$", saida, flags=re.M):
        if nome.replace("-", "").startswith("".join(palavras)):
            achados.setdefault(nome, (versao, descricao))
    return [_pacote(nome, nome, "pacman", *dados) for nome, dados in list(achados.items())[:3]]


def _opcao_do_flathub() -> str | None:
    """"--system" ou "--user", conforme onde o Flathub está configurado. None: não está."""
    if not shutil.which("flatpak"):
        return None
    onde = [linha.split("\t") for linha in (_consultar("flatpak", "remotes", "--columns=name,options") or "").splitlines()]
    opcoes = [o for nome, *resto in onde if nome == "flathub" for o in resto[:1]]
    if not opcoes:
        return None
    return "--user" if all("user" in o for o in opcoes) else "--system"


def _flathub(palavras: list[str]) -> tuple[list[dict], bool]:
    if not _opcao_do_flathub():
        return [], False
    saida = _consultar("flatpak", "search", "--columns=application,name,version,description,remotes",
                       " ".join(palavras)) or ""
    colado, exatos, parecidos = "".join(palavras), [], []
    for linha in saida.splitlines():
        ident, nome, versao, descricao, remotos = (linha.split("\t") + [""] * 5)[:5]
        if "flathub" not in remotos.split(",") or not _RE_ID.fullmatch(ident):
            continue
        do_nome = pc_conferir.palavras(nome)
        igual = colado in ("".join(do_nome), "".join(pc_conferir.palavras(ident.rsplit(".", 1)[-1])))
        if igual or set(palavras) <= set(do_nome):
            (exatos if igual else parecidos).append((ident, nome, versao, descricao))
    escolhidos = exatos[:1] or parecidos[:3]
    return [_pacote(i, n, "flathub", v, d) for i, n, v, d in escolhidos], len(exatos) == 1


def procurar(nome: str) -> tuple[list[dict], bool]:
    """(pacotes, exato). Exato: o primeiro é mesmo o que a pessoa pediu; senão, são opções."""
    if nome.strip().startswith("-"):
        return [], False
    palavras = [p for p in pc_conferir.palavras(nome) if p not in pc_conferir.LIGACAO]
    if not palavras:
        return [], False
    exato = _pacman_exato(palavras)
    if exato:
        return [exato], True
    do_pacman = _pacman_parecidos(palavras)
    do_flathub, igual = _flathub(palavras)
    if not do_pacman and igual:
        return do_flathub[:1], True
    return (do_flathub + do_pacman)[:MAX_OPCOES], False


def completar(pacote: dict) -> dict:
    """Acrescenta o tamanho do download, que no Flathub só vem pela internet."""
    if pacote.get("tamanho"):
        return pacote
    comando = ("pacman", "-Si") if pacote["origem"] == "pacman" else ("flatpak", "remote-info", "flathub")
    achado = re.search(r"^\s*Download(?: Size)?\s*: *(.+)$", _consultar(*comando, pacote["id"]) or "", flags=re.M)
    return {**pacote, "tamanho": " ".join(achado[1].split()) if achado else None}


def descrever(pacote: dict) -> str:
    partes = [f"{pacote['nome']} {pacote.get('versao') or ''}".strip(), i18n.t(f"pc_origem_{pacote['origem']}")]
    if pacote.get("tamanho"):
        partes.append(i18n.t("pc_download", tamanho=pacote["tamanho"]))
    texto = " — ".join(partes)
    return f"{texto}\n{pacote['descricao']}" if pacote.get("descricao") else texto


# ---------- Instalação em andamento (uma por vez) ----------

_trava = threading.Lock()
_atual = {"acao_id": None, "estado": "nenhuma", "response": ""}


def andamento() -> dict:
    """Vale enquanto o Zane está aberto. Se ele fechar no meio, o pacman termina sozinho."""
    with _trava:
        return dict(_atual)


def _guardar(**campos) -> None:
    with _trava:
        _atual.update(campos)


def _comando(pacote: dict) -> list[str]:
    if pacote["origem"] == "pacman":
        return ["pkexec", "pacman", "-S", "--noconfirm", "--needed", pacote["id"]]
    so_do_usuario = ["--user"] if _opcao_do_flathub() == "--user" else []
    return ["flatpak", "install", *so_do_usuario, "--noninteractive", "-y", "flathub", pacote["id"]]


def _instalar(pacote: dict) -> str | None:
    """Instala e confere. Devolve None se deu certo, ou a chave do motivo."""
    if not _RE_ID.fullmatch(pacote["id"]):
        return "pc_instalacao_falhou"
    # Arquivo, e não pipe: se o Zane fechar, o pacman continua escrevendo e termina.
    with tempfile.TemporaryFile() as saida:
        processo = subprocess.Popen(_comando(pacote), env=_ambiente(), start_new_session=True,
                                    stdin=subprocess.DEVNULL, stdout=saida, stderr=subprocess.STDOUT)
        codigo = processo.wait()  # sem limite: a pessoa pode demorar na senha, e o download também
        saida.seek(0)
        texto = saida.read().decode(errors="replace").lower()
    if codigo == 0 and _instalado(pacote):
        return None
    if pacote["origem"] == "pacman" and codigo in (126, 127):  # respostas do pkexec
        return "pc_senha_cancelada" if codigo == 126 else "pc_sem_janela_de_senha"
    logger.warning("Instalação de %s falhou (código %s): %s", pacote["id"], codigo, texto[-500:])
    return next((chave for trecho, chave in _FALHAS if trecho in texto), "pc_instalacao_falhou")


def iniciar(acao_id: str, pacote: dict, ao_terminar) -> bool:
    """Instala em segundo plano e chama `ao_terminar(deu_certo)`. False se já houver uma em andamento."""
    with _trava:
        if _atual["estado"] == "instalando":
            return False
        _atual.update(acao_id=acao_id, estado="instalando", response=i18n.t("pc_instalando", nome=pacote["nome"]))

    def trabalhar():
        try:
            motivo = _instalar(pacote)
        except Exception as e:
            logger.error("Falha inesperada ao instalar %s: %s", pacote["id"], e)
            motivo = "pc_instalacao_falhou"
        try:
            ao_terminar(motivo is None)
        except Exception as e:
            logger.error("Não foi possível registrar o fim da instalação: %s", e)
        _guardar(estado="falhou" if motivo else "pronto", response=i18n.t(motivo or "pc_instalado", nome=pacote["nome"]))

    threading.Thread(target=trabalhar, name="pc-instalar", daemon=True).start()
    return True
