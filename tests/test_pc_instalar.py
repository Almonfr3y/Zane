"""Instalar aplicativos: pacman, flatpak e pkexec são sempre falsos."""
import json
import subprocess
import threading
import time

import pytest

from app import acoes, i18n, pc_instalar

SI_GIMP = """Repository      : cachyos-extra-v3
Name            : gimp
Version         : 3.2.8-2.1
Description     : GNU Image Manipulation Program
Download Size   : 25.21 MiB
Installed Size  : 155.07 MiB

Repository      : extra
Name            : gimp
Version         : 3.2.8-2
Description     : GNU Image Manipulation Program
Download Size   : 23.82 MiB
"""
SS_SPOTIFY = """extra/spotify-launcher 0.6.7-3
    Client for spotify's apt repository in Rust for Arch Linux
extra-v3/spotify-launcher 0.6.7-3.1
    Client for spotify's apt repository in Rust for Arch Linux
extra/spotifyd 0.4.2-2 [installed]
    Lightweight spotify streaming daemon
extra/python-notspotify 1-1
    Outra coisa
"""
FLAT_SPOTIFY = "com.spotify.Client\tSpotify\t1.2.3\tOnline music streaming service\tflathub\n" \
               "io.github.hrkfdn.ncspot\tncspot\t1.0\tncurses Spotify client\tflathub\n"


class Sistema:
    """Responde aos comandos de consulta e guarda o que foi chamado."""

    def __init__(self):
        self.respostas, self.chamadas, self.instalados, self.remotos = {}, [], set(), "flathub\tsystem\n"

    def run(self, argv, **k):
        assert k.get("timeout") and not k.get("shell") and k["env"]["LC_ALL"] == "C" and "API_KEY" not in k["env"]
        self.chamadas.append(argv)
        if argv[:2] in (["pacman", "-Q"], ["flatpak", "info"]):
            return subprocess.CompletedProcess(argv, 0 if argv[-1] in self.instalados else 1, "", "")
        if argv[:2] == ["flatpak", "remotes"]:
            return subprocess.CompletedProcess(argv, 0, self.remotos, "")
        for chave, saida in self.respostas.items():
            if " ".join(argv).startswith(chave):
                return subprocess.CompletedProcess(argv, 0, saida, "")
        return subprocess.CompletedProcess(argv, 1, "", "error: not found")


@pytest.fixture
def sistema(monkeypatch):
    s = Sistema()
    monkeypatch.setattr(subprocess, "run", s.run)
    monkeypatch.setattr(pc_instalar.shutil, "which", lambda nome: f"/usr/bin/{nome}")
    monkeypatch.setattr(pc_instalar, "_atual", {"acao_id": None, "estado": "nenhuma", "response": ""})
    return s


@pytest.fixture
def instalador(sistema, monkeypatch):
    """Popen falso. `soltar` deixa a instalação terminar."""
    class Falso:
        chamadas, codigo, stderr, soltar, instala = [], 0, "", threading.Event(), True

        def __init__(self, argv, **k):
            assert not k.get("shell") and k["start_new_session"] is True and k["stdout"] != subprocess.PIPE
            Falso.chamadas.append(argv)
            self.saida, self.alvo = k["stdout"], argv[-1]

        def wait(self, timeout=None):
            assert Falso.soltar.wait(5)
            self.saida.write(Falso.stderr.encode())
            self.saida.flush()
            if Falso.instala and Falso.codigo == 0:
                sistema.instalados.add(self.alvo)
            return Falso.codigo
    monkeypatch.setattr(subprocess, "Popen", Falso)
    Falso.soltar.set()
    return Falso


GIMP = {"id": "gimp", "nome": "gimp", "origem": "pacman", "versao": "1", "tamanho": "25 MB", "descricao": "d", "instalado": False}
SPOTIFY = {**GIMP, "id": "com.spotify.Client", "nome": "Spotify", "origem": "flathub"}


def esperar():
    for _ in range(300):
        if pc_instalar.andamento()["estado"] != "instalando":
            return pc_instalar.andamento()
        time.sleep(0.01)
    raise AssertionError("não terminou")


def test_pacman_exato_ganha_do_flathub(sistema):
    sistema.respostas = {"pacman -Si": SI_GIMP, "flatpak search": "org.gimp.GIMP\tGIMP\t3\tx\tflathub\n"}
    pacotes, exato = pc_instalar.procurar("GIMP")
    assert exato and pacotes == [{"id": "gimp", "nome": "gimp", "origem": "pacman", "versao": "3.2.8-2.1",
                                  "tamanho": "25.21 MiB", "descricao": "GNU Image Manipulation Program", "instalado": False}]
    assert not any(c[:2] == ["flatpak", "search"] for c in sistema.chamadas)


def test_spotify_vira_opcoes(sistema):
    sistema.respostas = {"pacman -Ss": SS_SPOTIFY, "flatpak search": FLAT_SPOTIFY}
    sistema.instalados.add("spotifyd")
    pacotes, exato = pc_instalar.procurar("spotify")
    ids = [p["id"] for p in pacotes]
    assert not exato and ids.count("spotify-launcher") == 1 and "com.spotify.Client" in ids and len(ids) <= 5
    assert "python-notspotify" not in ids
    assert next(p for p in pacotes if p["id"] == "spotifyd")["instalado"] is True


def test_exato_so_no_flathub(sistema):
    sistema.respostas = {"flatpak search": FLAT_SPOTIFY, "flatpak remote-info": "  Download: 1,2 MB\n Version: 9\n"}
    pacotes, exato = pc_instalar.procurar("Spotify")
    assert exato and [p["id"] for p in pacotes] == ["com.spotify.Client"]
    assert pc_instalar.completar(pacotes[0])["tamanho"] == "1,2 MB"


def test_sem_flathub_nao_oferece(sistema):
    sistema.respostas, sistema.remotos = {"flatpak search": FLAT_SPOTIFY}, "fedora\tsystem\n"
    assert pc_instalar.procurar("spotify") == ([], False)


def test_flathub_ignora_outro_remoto(sistema):
    sistema.respostas = {"flatpak search": "com.x.X\tSpotify\t1\td\toutro\n"}
    assert pc_instalar.procurar("spotify") == ([], False)


@pytest.mark.parametrize("nome", ["", "  ", "--root=/", "o app"])
def test_nome_vazio_ou_opcao(sistema, nome):
    assert pc_instalar.procurar(nome)[0] == []
    assert not any("--root=/" in c for c in sistema.chamadas)


def test_disponivel(sistema, monkeypatch):
    assert pc_instalar.disponivel() is True
    monkeypatch.setattr(pc_instalar.shutil, "which", lambda nome: None)
    assert pc_instalar.disponivel() is False


def test_consulta_que_trava_nao_quebra(sistema, monkeypatch):
    def trava(argv, **k):
        raise subprocess.TimeoutExpired(argv, 10)
    monkeypatch.setattr(subprocess, "run", trava)
    assert pc_instalar.procurar("gimp") == ([], False)


@pytest.mark.parametrize("pacote,remotos,comando", [
    (GIMP, "", ["pkexec", "pacman", "-S", "--noconfirm", "--needed", "gimp"]),
    (SPOTIFY, "flathub\tsystem\n", ["flatpak", "install", "--noninteractive", "-y", "flathub", "com.spotify.Client"]),
    (SPOTIFY, "flathub\tuser\n", ["flatpak", "install", "--user", "--noninteractive", "-y", "flathub", "com.spotify.Client"])])
def test_comando(instalador, sistema, banco_temporario, pacote, remotos, comando):
    sistema.remotos = remotos
    fim = []
    assert pc_instalar.iniciar("a1", pacote, fim.append) is True
    assert esperar()["estado"] == "pronto" and fim == [True]
    assert instalador.chamadas == [comando]


@pytest.mark.parametrize("ident", ["--root=/", "gimp; rm", "../x", "", "a b"])
def test_id_invalido_nunca_executa(instalador, banco_temporario, ident):
    pc_instalar.iniciar("a1", {**GIMP, "id": ident}, lambda ok: None)
    assert esperar()["estado"] == "falhou" and instalador.chamadas == []


@pytest.mark.parametrize("codigo,stderr,chave", [
    (126, "", "pc_senha_cancelada"), (127, "", "pc_sem_janela_de_senha"),
    (1, "error: unable to lock database", "pc_pacman_ocupado"), (1, "error 404 failed retrieving file", "pc_sistema_desatualizado"),
    (1, "Could not resolve host: x\nfailed retrieving file", "pc_sem_internet"), (1, "No space left on device", "pc_disco_cheio"),
    (1, "outra", "pc_instalacao_falhou")])
def test_motivo_da_falha(instalador, banco_temporario, codigo, stderr, chave):
    instalador.codigo, instalador.stderr, fim = codigo, stderr, []
    pc_instalar.iniciar("a1", GIMP, fim.append)
    assert esperar() == {"acao_id": "a1", "estado": "falhou", "response": i18n.t(chave, nome="gimp")} and fim == [False]


def test_codigo_zero_sem_pacote_e_falha(instalador, banco_temporario):
    instalador.instala = False
    pc_instalar.iniciar("a1", GIMP, lambda ok: None)
    assert esperar()["estado"] == "falhou"


def test_uma_por_vez(instalador, banco_temporario):
    instalador.soltar.clear()
    assert pc_instalar.iniciar("a1", GIMP, lambda ok: None) is True
    assert pc_instalar.iniciar("a2", SPOTIFY, lambda ok: None) is False
    assert pc_instalar.andamento()["acao_id"] == "a1" and pc_instalar.andamento()["estado"] == "instalando"
    instalador.soltar.set()
    esperar()
    assert pc_instalar.iniciar("a2", SPOTIFY, lambda ok: None) is True
    esperar()


def test_sem_nada_em_andamento(sistema):
    assert pc_instalar.andamento()["estado"] == "nenhuma"


def test_descrever(banco_temporario):
    texto = pc_instalar.descrever(GIMP)
    assert all(p in texto for p in ("gimp", "25 MB", i18n.t("pc_origem_pacman")))
    assert "None" not in pc_instalar.descrever({**SPOTIFY, "tamanho": None, "descricao": "", "versao": ""})


# ---------- Confirmação pelo cartão ----------

def propor():
    return acoes.propor("c1", GIMP, "gimp", None, tipo="instalar_app")["id"]


def status_no_banco(acao_id):
    return acoes._ler(acao_id)["status"]


def test_confirmar_duas_vezes_instala_uma(instalador, banco_temporario):
    ident = propor()
    assert acoes.confirmar(ident)["status"] == "instalando"
    esperar()
    assert acoes.confirmar(ident)["status"] == "ja_resolvida"
    assert len(instalador.chamadas) == 1 and status_no_banco(ident) == "confirmada"


def test_falha_marca_a_acao(instalador, banco_temporario):
    instalador.codigo = 126
    ident = propor()
    acoes.confirmar(ident)
    esperar()
    assert status_no_banco(ident) == "falhou"


def test_outra_em_andamento_devolve_a_proposta(instalador, banco_temporario):
    instalador.soltar.clear()
    pc_instalar.iniciar("outra", SPOTIFY, lambda ok: None)
    ident = propor()
    r = acoes.confirmar(ident)
    assert r["status"] == "falhou" and r["pode_tentar"] and r["response"] == i18n.t("pc_instalacao_ocupada")
    assert status_no_banco(ident) == "pendente"
    instalador.soltar.set()
    esperar()


def test_cancelar(instalador, banco_temporario):
    ident = propor()
    assert acoes.cancelar(ident) == {"status": "cancelada", "response": i18n.t("instalar_cancelada")}
    assert instalador.chamadas == []


def test_rota_do_andamento(instalador, banco_temporario):
    from fastapi.testclient import TestClient
    from app import main
    cliente = TestClient(main.app)
    assert cliente.get("/pc/instalacao").status_code == 401
    r = cliente.get("/pc/instalacao", headers={"X-API-Key": "test-api-key"})
    assert r.status_code == 200 and r.json()["estado"] == "nenhuma"
    assert "/pc/instalacao" in main.ROTAS_LIVRES_DE_LIMITE
    json.dumps(r.json())
