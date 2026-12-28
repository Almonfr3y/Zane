"""
Download do arquivo ZIM da Wikipédia em português (Kiwix), pelo painel.

Só começa com o clique da pessoa. Baixa para <pasta do banco>/wikipedia/ em
um arquivo .part e continua de onde parou (cabeçalho Range) se o Zane
fechar ou a internet cair. Confere o espaço livre antes. Ao terminar, passa
a usar o arquivo e apaga os outros ZIM dessa pasta (a outra variante ou uma
versão antiga).

Docs: docs/superpowers/specs/2026-12-21-fonte-de-consulta-design.md
"""
import errno
import logging
import os
import re
import shutil
import threading

import requests

from app import config, database, fonte_zim, i18n

logger = logging.getLogger(__name__)

URL_KIWIX = "https://download.kiwix.org/zim/wikipedia/"
VARIANTES = {"resumida": "wikipedia_pt_all_mini", "completa": "wikipedia_pt_all_nopic"}
FOLGA_ESPACO = 1.10
PEDACO = 1024 * 1024

_lock = threading.Lock()
_estado = {"ativo": False, "baixado": 0, "total": 0, "erro": None, "arquivo": None}
_cancelar = threading.Event()


class _Cancelado(Exception):
    pass


class _JaCompleto(Exception):
    pass


def pasta() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(database.DB_PATH)), "wikipedia")


def descobrir_url(variante: str) -> str:
    """URL do arquivo mais novo da variante na lista do Kiwix."""
    prefixo = VARIANTES[variante]
    lista = requests.get(URL_KIWIX, timeout=20)
    lista.raise_for_status()
    nomes = set(re.findall(rf"{prefixo}_\d{{4}}-\d{{2}}\.zim(?![.\w])", lista.text))
    if not nomes:
        raise RuntimeError(f"Nenhum arquivo {prefixo} na lista do Kiwix.")
    return URL_KIWIX + max(nomes)  # a data no nome (AAAA-MM) ordena como texto


def status() -> dict:
    with _lock:
        return dict(_estado)


def iniciar(variante: str) -> dict:
    if variante not in VARIANTES:
        raise ValueError(f"Variante inválida: {variante!r}. Use {', '.join(VARIANTES)}.")
    with _lock:
        if _estado["ativo"]:
            return {"iniciado": False}
        _estado.update(ativo=True, baixado=0, total=0, erro=None, arquivo=None)
    _cancelar.clear()
    threading.Thread(target=_executar, args=(variante,), daemon=True).start()
    return {"iniciado": True}


def cancelar() -> None:
    """Para o download; o .part fica para continuar depois."""
    _cancelar.set()


def _gb(n: int) -> str:
    return f"{n / 1024 ** 3:.1f}".replace(".", ",")


def _executar(variante: str) -> None:
    with _lock:
        _estado.update(ativo=True, baixado=0, total=0, erro=None, arquivo=None)
    erro = None
    try:
        url = descobrir_url(variante)
        os.makedirs(pasta(), exist_ok=True)
        destino = os.path.join(pasta(), url.rsplit("/", 1)[1])
        parcial = destino + ".part"
        inicio = os.path.getsize(parcial) if os.path.exists(parcial) else 0
        cabecalho = {"Range": f"bytes={inicio}-"} if inicio else None
        resposta = requests.get(url, headers=cabecalho, stream=True, timeout=(10, 60))
        try:
            if resposta.status_code == 416 and inicio:
                # O .part já estava completo (o Zane fechou antes de renomear): só falta terminar.
                raise _JaCompleto()
            resposta.raise_for_status()
            if resposta.status_code != 206:
                inicio = 0  # o servidor ignorou o Range: recomeça do zero
            falta = int(resposta.headers.get("Content-Length") or 0)
            livre = shutil.disk_usage(pasta()).free
            if falta * FOLGA_ESPACO > livre:
                raise RuntimeError(i18n.t("fonte_erro_espaco", precisa=_gb(int(falta * FOLGA_ESPACO)), livre=_gb(livre)))
            with _lock:
                _estado.update(baixado=inicio, total=inicio + falta)
            with open(parcial, "ab" if inicio else "wb") as arquivo:
                for pedaco in resposta.iter_content(chunk_size=PEDACO):
                    if _cancelar.is_set():
                        raise _Cancelado()
                    arquivo.write(pedaco)
                    with _lock:
                        _estado["baixado"] += len(pedaco)
        except _JaCompleto:
            pass
        finally:
            resposta.close()
        os.replace(parcial, destino)
        if not fonte_zim.arquivo_valido(destino):
            raise RuntimeError(i18n.t("fonte_erro_arquivo"))
        _apagar_outros(destino)
        config.set_setting("fonte_zim_arquivo", destino)
        config.set_setting("fonte_consulta", "wikipedia_offline")
        with _lock:
            _estado["arquivo"] = destino
    except _Cancelado:
        logger.info("Download da Wikipédia cancelado; o arquivo parcial fica para continuar.")
    except requests.RequestException as e:
        logger.warning(f"Falha no download da Wikipédia: {e}")
        erro = i18n.t("fonte_erro_rede")
    except OSError as e:
        logger.warning(f"Falha ao gravar a Wikipédia: {e}")
        erro = i18n.t("fonte_erro_disco_cheio" if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", None)) else "fonte_erro_gravar")
    except Exception as e:
        logger.warning(f"Falha no download da Wikipédia: {e}")
        erro = str(e)
    finally:
        _cancelar.clear()
        with _lock:
            _estado.update(ativo=False, erro=erro)


def _apagar_outros(manter: str) -> None:
    for nome in os.listdir(pasta()):
        caminho = os.path.join(pasta(), nome)
        if caminho != manter and (nome.endswith(".zim") or nome.endswith(".zim.part")):
            fonte_zim.fechar(caminho)
            try:
                os.remove(caminho)
            except OSError as e:
                logger.warning(f"Não foi possível apagar {nome}: {e}")
