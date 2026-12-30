"""Abrir aplicativos e pastas: `.desktop` falsos e nenhum programa de verdade."""
import subprocess

import pytest

from app import pc_apps


class Processo:
    saida = None  # None: ainda rodando

    def __init__(self, argv, **k):
        Processo.chamadas.append((argv, k))

    def wait(self, timeout=None):
        if Processo.saida is None:
            raise subprocess.TimeoutExpired("x", timeout)
        return Processo.saida


@pytest.fixture
def popen(monkeypatch):
    Processo.chamadas, Processo.saida = [], 0
    monkeypatch.setattr(subprocess, "Popen", Processo)
    return Processo


@pytest.fixture
def pastas(tmp_path, monkeypatch):
    usuario, sistema = tmp_path / "usuario", tmp_path / "sistema"
    for p in (usuario, sistema):
        p.mkdir()
    monkeypatch.setattr(pc_apps, "_pastas", lambda: [usuario, sistema])
    return usuario, sistema


def desktop(pasta, ident, nome, **campos):
    p = pasta / f"{ident}.desktop"
    p.parent.mkdir(parents=True, exist_ok=True)
    linhas = "".join(f"{c.replace('__', '[') + (']' if '__' in c else '')}={v}\n" for c, v in campos.items())
    p.write_text(f"[Desktop Entry]\nType=Application\nName={nome}\nExec=x %U\n{linhas}")
    return p


def nomes(pedido):
    return [a.nome for a in pc_apps.achar_apps(pedido)]


def test_acha_por_nome_traduzido_e_palavra_chave(pastas):
    _, sistema = pastas
    desktop(sistema, "calc", "Calculator", Name__pt_BR="Calculadora")
    desktop(sistema, "firefox", "Firefox", GenericName__pt_BR="Navegador Web", Keywords="internet;web;")
    desktop(sistema, "code", "Visual Studio Code", Keywords="vscode;")
    assert nomes("calculadora") == ["Calculadora"] and nomes("calculator") == ["Calculadora"]
    assert nomes("navegador") == ["Firefox"] and nomes("internet") == ["Firefox"]
    assert nomes("vs code") == ["Visual Studio Code"] and nomes("visual studio") == ["Visual Studio Code"]
    assert nomes("steam") == [] and nomes("") == [] and nomes("o app") == []


def test_nome_exato_ganha(pastas):
    _, sistema = pastas
    desktop(sistema, "firefox", "Firefox")
    desktop(sistema, "dev", "Firefox Developer Edition", Keywords="firefox;")
    assert nomes("firefox") == ["Firefox"]
    assert nomes("firefox developer") == ["Firefox Developer Edition"]


def test_nome_ganha_de_palavra_chave(pastas):
    _, sistema = pastas
    desktop(sistema, "a", "Kate", Keywords="texto;")
    desktop(sistema, "b", "Editor de Texto")
    assert nomes("texto") == ["Editor de Texto"]


def test_ignora_nodisplay_e_hidden(pastas):
    _, sistema = pastas
    desktop(sistema, "a", "Teste", NoDisplay="true")
    desktop(sistema, "b", "Teste", Hidden="true")
    desktop(sistema, "c", "Teste", TryExec="/nao/existe/programa")
    (sistema / "quebrado.desktop").write_text("isto não é um desktop\n%%%")
    (sistema / "binario.desktop").write_bytes(b"\xff\xfe\x00")
    assert nomes("teste") == []


def test_versao_do_usuario_ganha_da_do_sistema(pastas):
    usuario, sistema = pastas
    desktop(sistema, "zane", "Zane")
    meu = desktop(usuario, "zane", "Zane")
    desktop(sistema, "velho", "Velho")
    desktop(usuario, "velho", "Velho", Hidden="true")  # a pessoa escondeu
    assert [a.arquivo for a in pc_apps.achar_apps("zane")] == [meu]
    assert nomes("velho") == []


def test_abre_separado_e_sem_shell(pastas, popen):
    arquivo = desktop(pastas[1], "firefox", "Firefox; rm -rf ~")
    assert pc_apps.abrir_app(pc_apps.achar_apps("firefox rm rf")[0]) is True
    argv, k = popen.chamadas[0]
    assert argv == ["gio", "launch", str(arquivo)]
    assert k["start_new_session"] is True and not k.get("shell")
    assert k["stdin"] == k["stdout"] == k["stderr"] == subprocess.DEVNULL and "API_KEY" not in k["env"]


def test_abre_pasta(tmp_path, popen):
    assert pc_apps.abrir_pasta(tmp_path) is True
    assert popen.chamadas[0][0] == ["xdg-open", str(tmp_path)]


@pytest.mark.parametrize("saida,esperado", [(0, True), (None, True), (2, False)])
def test_programa_que_falha_na_hora(tmp_path, popen, saida, esperado):
    popen.saida = saida
    assert pc_apps.abrir_pasta(tmp_path) is esperado


def test_programa_que_nao_existe(tmp_path, monkeypatch):
    def falta(*a, **k):
        raise FileNotFoundError("xdg-open")
    monkeypatch.setattr(subprocess, "Popen", falta)
    assert pc_apps.abrir_pasta(tmp_path) is False


def test_ambiente_sem_segredos(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("# nota\nMINHA_SENHA=abc\nexport OUTRA=1\nVAZIA=\n")
    monkeypatch.setattr(pc_apps, "ENV_PATH", str(tmp_path / ".env"))
    segredos = ["MINHA_SENHA", "OUTRA", "API_KEY", "GMAIL_SENHA_APP", "GOOGLE_CLIENT_SECRET", "ANTHROPIC_API_KEY",
                "LICENSE_KEY", "ZANE_DB_PATH"]
    for nome in segredos + ["WAYLAND_DISPLAY"]:
        monkeypatch.setenv(nome, "x")
    ambiente = pc_apps.ambiente_limpo()
    assert not set(segredos) & set(ambiente)
    assert ambiente["WAYLAND_DISPLAY"] == "x" and ambiente["HOME"]


def test_ambiente_sem_appimage(monkeypatch):
    for nome in ("APPIMAGE", "ARGV0", "LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH"):
        monkeypatch.setenv(nome, "/tmp/.mount_Zane/x")
    monkeypatch.setenv("APPDIR", "/tmp/.mount_Zane")
    monkeypatch.setenv("PATH", "/tmp/.mount_Zane:/tmp/.mount_Zane/usr/sbin:/usr/bin:/bin")
    monkeypatch.setenv("XDG_DATA_DIRS", "/tmp/.mount_Zane/usr/share:/usr/share")
    monkeypatch.setenv("GSETTINGS_SCHEMA_DIR", "/tmp/.mount_Zane/usr/share/glib-2.0/schemas")
    ambiente = pc_apps.ambiente_limpo()
    assert ambiente["PATH"] == "/usr/bin:/bin" and ambiente["XDG_DATA_DIRS"] == "/usr/share"
    assert not any(".mount_Zane" in v for v in ambiente.values()) and "APPDIR" not in ambiente


def test_ambiente_sem_appimage_mantem_o_resto(monkeypatch):
    monkeypatch.delenv("APPDIR", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")
    assert pc_apps.ambiente_limpo()["PATH"] == "/usr/bin"
