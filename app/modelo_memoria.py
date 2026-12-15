"""
Modelo de embeddings da memória: download, carga e estado do preparo.

O modelo (~240 MB) é baixado uma única vez, em segundo plano, quando o Zane
abre. Enquanto ele não está pronto, `obter()` levanta MemoriaPreparando na
hora, em vez de segurar quem pediu: o Zane responde sem memória, e o que
deveria ser guardado fica pendente (ver self_improvement).

O download é próprio, e não o da biblioteca do modelo, por três motivos:
continua de onde parou, informa o progresso real e confere cada arquivo com
o SHA-256 anotado aqui (versão fixa do repositório).
"""
import hashlib
import logging
import os
import threading
import time

import requests

logger = logging.getLogger("zane.modelo_memoria")

MODELO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REPOSITORIO = "Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q"
REVISAO = "faf4aa4225822f3bc6376869cb1164e8e3feedd0"
URL_BASE = f"https://huggingface.co/{REPOSITORIO}/resolve/{REVISAO}"
PASTA = "minilm-multilingue"
# Onde a biblioteca guardava o modelo até a 1.2.0: quem já tem não baixa de novo.
PASTA_ANTIGA = "models--" + REPOSITORIO.replace("/", "--")

ARQUIVOS = {  # nome: (bytes, SHA-256)
    "config.json": (673, "c8ec081fdad2df991bf5abbf18418fec7a5cdaa421f60ffb060a30040b8c376f"),
    "special_tokens_map.json": (964, "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835"),
    "tokenizer_config.json": (1416, "0666eebf692422757e1dddf3c9fb1ded73ba3dc726c5828671fc89e45bf3609f"),
    "tokenizer.json": (17083009, "fa685fc160bbdbab64058d4fc91b60e62d207e8dc60b9af5c002c5ab946ded00"),
    "model_optimized.onnx": (235052644, "634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99"),
}

TIMEOUT = (10, 60)
BLOCO = 256 * 1024
ESPERA_ENTRE_TENTATIVAS_S = 120

_trava = threading.Lock()
_thread = None
_modelo = None
_estado = {"baixado": 0, "total": 0, "erro": None}


class MemoriaPreparando(RuntimeError):
    """O modelo da memória ainda não está pronto."""

    def __init__(self, mensagem: str = "A memória ainda está sendo preparada."):
        super().__init__(mensagem)


class DownloadInvalido(RuntimeError):
    """O arquivo baixado não é o esperado."""


def status() -> dict:
    with _trava:
        return {"pronta": _modelo is not None, **_estado}


def obter(pasta: str):
    """O modelo carregado, ou MemoriaPreparando (e o preparo começa, se ainda não começou)."""
    if _modelo is None:
        preparar_em_segundo_plano(pasta)
        raise MemoriaPreparando()
    return _modelo


def preparar_em_segundo_plano(pasta: str, ao_ficar_pronto=None) -> None:
    """Carrega o modelo, baixando antes se preciso (idempotente; desligado com ZANE_PREPARAR_MEMORIA=0)."""
    global _thread
    if os.environ.get("ZANE_PREPARAR_MEMORIA") == "0":
        return
    with _trava:
        if _modelo is not None or (_thread is not None and _thread.is_alive()):
            return
        _thread = threading.Thread(target=_preparar, args=(pasta, ao_ficar_pronto), name="modelo-memoria", daemon=True)
        _thread.start()


def _preparar(pasta: str, ao_ficar_pronto) -> None:
    global _modelo
    while True:
        try:
            modelo = _carregar_do_disco(pasta)
            if modelo is None:
                _baixar(pasta)
                modelo = _carregar_do_disco(pasta)
            if modelo is None:
                raise DownloadInvalido("O modelo baixado não pôde ser carregado.")
            with _trava:
                _modelo = modelo
                _estado["erro"] = None
            break
        except Exception as e:
            logger.warning(f"Memória ainda indisponível, nova tentativa em {ESPERA_ENTRE_TENTATIVAS_S} s: {e}")
            with _trava:
                _estado["erro"] = str(e) or type(e).__name__
        time.sleep(ESPERA_ENTRE_TENTATIVAS_S)
    if ao_ficar_pronto:
        try:
            ao_ficar_pronto()
        except Exception:
            logger.exception("Falha ao concluir o preparo da memória")


def _carregar_do_disco(pasta: str):
    """O modelo, se já está no disco; None se falta baixar. Não usa a internet."""
    destino = os.path.join(pasta, PASTA)
    completo = all(_tamanho(os.path.join(destino, nome)) == tamanho for nome, (tamanho, _) in ARQUIVOS.items())
    if not completo and not os.path.isdir(os.path.join(pasta, PASTA_ANTIGA)):
        return None
    from fastembed import TextEmbedding  # import tardio: só carrega a biblioteca quando usada

    if completo:
        try:
            return TextEmbedding(MODELO, specific_model_path=destino)
        except Exception:
            # Tamanho certo e conteúdo estragado: apaga, para a próxima tentativa baixar de novo.
            for nome in ARQUIVOS:
                os.remove(os.path.join(destino, nome))
            raise
    try:
        return TextEmbedding(MODELO, cache_dir=pasta, local_files_only=True)
    except Exception as e:
        logger.info(f"O modelo guardado pela versão anterior não serve, baixando de novo: {e}")
        return None


def _tamanho(caminho: str) -> int:
    try:
        return os.path.getsize(caminho)
    except OSError:
        return 0


def _baixar(pasta: str) -> None:
    destino = os.path.join(pasta, PASTA)
    os.makedirs(destino, exist_ok=True)
    with _trava:
        _estado.update(total=sum(tamanho for tamanho, _ in ARQUIVOS.values()))
    feito = 0
    for nome, (tamanho, sha256) in ARQUIVOS.items():
        final = os.path.join(destino, nome)
        if _tamanho(final) != tamanho:
            _baixar_arquivo(nome, final, tamanho, sha256, feito)
        feito += tamanho
        _progresso(feito)


def _progresso(baixado: int) -> None:
    with _trava:
        _estado.update(baixado=baixado)


def _baixar_arquivo(nome: str, final: str, tamanho: int, sha256: str, antes: int) -> None:
    parte = final + ".parte"
    if _tamanho(parte) > tamanho:
        os.remove(parte)
    ja_tem = _tamanho(parte)
    if ja_tem < tamanho:
        cabecalhos = {"Range": f"bytes={ja_tem}-"} if ja_tem else {}
        with requests.get(f"{URL_BASE}/{nome}", headers=cabecalhos, stream=True, timeout=TIMEOUT) as resposta:
            resposta.raise_for_status()
            if resposta.status_code != 206:  # o servidor mandou o arquivo inteiro
                ja_tem = 0
            with open(parte, "ab" if ja_tem else "wb") as arquivo:
                _progresso(antes + ja_tem)
                for bloco in resposta.iter_content(BLOCO):
                    arquivo.write(bloco)
                    ja_tem += len(bloco)
                    if ja_tem > tamanho:
                        break
                    with _trava:
                        _estado.update(baixado=antes + ja_tem, erro=None)
    if _tamanho(parte) < tamanho:
        raise ConnectionError(f"O download de {nome} foi interrompido.")
    resumo = hashlib.sha256()
    with open(parte, "rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(BLOCO), b""):
            resumo.update(bloco)
    if resumo.hexdigest() != sha256:
        os.remove(parte)
        raise DownloadInvalido(f"{nome} não é o arquivo esperado.")
    os.replace(parte, final)
