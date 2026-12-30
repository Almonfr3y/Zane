"""
Pastas e arquivos das ações do PC: achar, criar, mover e desfazer.

Só dentro da home, sem pastas ocultas nem de projeto (node_modules, .git, venv) e
sem seguir links. A busca percorre os nomes na hora, sem índice.
"""
import errno
import os
import shutil
import stat
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from app import pc_conferir
from app.database import get_connection
from app.relogio import agora_utc

IGNORADAS = {"node_modules", "venv", "__pycache__"}
PRAZO_S = 2.0
MAX_PASTAS = 5

_XDG = {"imagens": "PICTURES", "musicas": "MUSIC", "videos": "VIDEOS", "downloads": "DOWNLOAD",
        "documentos": "DOCUMENTS", "areadetrabalho": "DESKTOP"}


def casa() -> Path:
    """A única fonte da pasta pessoal: os testes trocam esta função."""
    return Path.home()


def _pasta_xdg(nome: str) -> Path | None:
    try:
        saida = subprocess.run(["xdg-user-dir", nome], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(saida) if saida else None


def mostrar(p: Path) -> str:
    """Caminho curto para a pessoa ler, a partir da home."""
    try:
        curto = str(Path(p).relative_to(casa()))
    except ValueError:
        return str(p)
    return "~" if curto == "." else curto


def _escondida(nome: str) -> bool:
    return nome.startswith(".") or nome in IGNORADAS


def dentro_da_casa(p: Path) -> bool:
    """O caminho real, já sem links, está na home e fora das pastas ignoradas?"""
    try:
        partes = Path(p).resolve().relative_to(casa().resolve()).parts
    except (ValueError, OSError):
        return False
    return not any(_escondida(parte) for parte in partes)


def _percorrer(prazo_s: float):
    """(itens, parcial): entradas visíveis da home, das pastas mais rasas para as mais fundas."""
    fim = time.monotonic() + prazo_s
    fila = deque([str(casa())])
    itens = []
    while fila:
        if time.monotonic() >= fim:
            return itens, True
        try:
            with os.scandir(fila.popleft()) as entradas:
                for e in entradas:
                    if _escondida(e.name) or e.is_symlink():
                        continue
                    itens.append(e)
                    if e.is_dir(follow_symlinks=False):
                        fila.append(e.path)
        except OSError:
            continue  # sem permissão, ou sumiu no meio
    return itens, False


def _palavras_do_nome(nome: str) -> list[str]:
    return [p for p in pc_conferir.palavras(nome) if p not in pc_conferir.LIGACAO]


def _bate(pedida: str, palavras: list[str]) -> bool:
    return any(p == pedida or (len(pedida) >= 3 and p.startswith(pedida)) for p in palavras)


def _data(entrada) -> float:
    try:
        return entrada.stat(follow_symlinks=False).st_mtime
    except OSError:
        return 0.0


def buscar(termos: str, limite: int = 5, prazo_s: float = PRAZO_S, todas: bool = False) -> tuple[list[Path], bool]:
    """(arquivos, parcial). Primeiro os que têm mais palavras no nome, depois os mais recentes.

    `todas`: só os que têm todas as palavras (para mover, parecido não basta).
    """
    pedidas = _palavras_do_nome(termos)
    if not pedidas:
        return [], False
    itens, parcial = _percorrer(prazo_s)
    achados = []
    for e in itens:
        if not e.is_file(follow_symlinks=False):
            continue
        raiz, tipo = os.path.splitext(e.name)
        no_nome = pc_conferir.palavras(raiz)
        pontos = sum(_bate(p, no_nome) for p in pedidas)
        if pontos:  # só o tipo ("pdf") não basta
            pontos += sum(tipo[1:].lower() == p and not _bate(p, no_nome) for p in pedidas)
            if pontos == len(pedidas) or not todas:
                achados.append((-pontos, -_data(e), e.path))
    return [Path(caminho) for *_, caminho in sorted(achados)[:limite]], parcial


def achar_pastas(nome: str) -> list[Path]:
    """Pastas com esse nome. Sem nome igual, as que têm todas as palavras."""
    palavras = _palavras_do_nome(nome)
    if palavras in (["pessoal"], ["home"]):
        return [casa()]
    if len(palavras) == 1 and palavras[0] in _XDG:
        pasta = _pasta_xdg(_XDG[palavras[0]])
        if pasta and pasta != casa() and pasta.is_dir():
            return [pasta]
    if "/" in nome:
        direta = casa() / nome.strip().removeprefix("~").strip("/")
        if direta.is_dir() and dentro_da_casa(direta):
            return [direta]
    if not palavras:
        return []
    pastas = [e for e in _percorrer(PRAZO_S)[0] if e.is_dir(follow_symlinks=False)]
    com_palavras = [(e, pc_conferir.palavras(e.name)) for e in pastas]
    iguais = [e.path for e, p in com_palavras if [x for x in p if x not in pc_conferir.LIGACAO] == palavras]
    parecidas = iguais or [e.path for e, p in com_palavras if all(_bate(x, p) for x in palavras)]
    return [Path(p) for p in parecidas[:MAX_PASTAS]]


def tem_o_nome(pasta: Path, nome: str) -> bool:
    """A pasta se chama mesmo assim, ou só parecido ("Casamento" para "Casa")?"""
    if "/" in nome:  # caminho: vale a última parte
        nome = nome.strip().strip("/").rpartition("/")[2]
    pedidas = _palavras_do_nome(nome)
    return pasta == casa() or [p for p in pc_conferir.palavras(pasta.name) if p not in pc_conferir.LIGACAO] == pedidas


# ---------- Mudanças que dá para desfazer ----------

def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS movimentos_arquivos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                tipo TEXT NOT NULL,             -- mover | criar_pasta
                origem TEXT,
                destino TEXT NOT NULL,          -- onde o arquivo ficou, ou a pasta criada
                pasta_criada TEXT,              -- pasta feita junto com o movimento
                tamanho INTEGER,
                mtime_ns INTEGER,
                criada_em TEXT NOT NULL,        -- UTC
                estado TEXT NOT NULL DEFAULT 'feito'    -- feito | desfeito
            )
        """)
        conn.commit()


def _registrar(conversation_id: str, tipo: str, destino: Path, **campos) -> int:
    init_table()
    dados = {"conversation_id": conversation_id, "tipo": tipo, "destino": str(destino),
             "criada_em": agora_utc().isoformat(), **campos}
    with get_connection() as conn:
        cur = conn.execute(f"INSERT INTO movimentos_arquivos ({', '.join(dados)}) "
                           f"VALUES ({', '.join('?' * len(dados))})", tuple(dados.values()))
        conn.commit()
        return cur.lastrowid


def _motivo(erro: OSError) -> str:
    return {errno.ENOSPC: "pc_disco_cheio", errno.EDQUOT: "pc_disco_cheio", errno.EACCES: "pc_sem_permissao",
            errno.EPERM: "pc_sem_permissao", errno.EROFS: "pc_sem_permissao",
            errno.ENOENT: "pc_pasta_nao_existe"}.get(erro.errno, "pc_falhou")


def nome_de_pasta_valido(nome: str) -> bool:
    return (bool(nome) and not nome.startswith(".") and "/" not in nome and nome.isprintable()
            and len(nome.encode()) <= 255)


def lugar_padrao() -> Path:
    """Onde fica uma pasta nova quando a pessoa não diz o lugar."""
    return _pasta_xdg("DOCUMENTS") or casa()


def criar_pasta(nome: str, onde: Path | None, conversation_id: str) -> tuple[dict | None, str | None]:
    """Cria uma pasta nova, em Documentos se `onde` for None."""
    nome = nome.strip()
    if not nome_de_pasta_valido(nome):
        return None, "pc_nome_de_pasta_invalido"
    onde = onde or lugar_padrao()
    pasta = onde / nome
    if not dentro_da_casa(onde) or not dentro_da_casa(pasta):
        return None, "pc_fora_da_casa"
    try:
        pasta.mkdir()
    except FileExistsError:
        return None, "pc_pasta_ja_existe"
    except OSError as e:
        return None, _motivo(e)
    return {"id": _registrar(conversation_id, "criar_pasta", pasta), "caminho": pasta}, None


# Sem link físico entre discos diferentes ou neste sistema de arquivos: aí é copiar e apagar.
_SEM_LINK = {errno.EXDEV, errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK}


def _marca(p: Path) -> tuple[int, int]:
    info = os.lstat(p)
    return info.st_size, info.st_mtime_ns


def _copiar(origem: Path, destino: Path) -> None:
    """Copia para um arquivo que ainda não existe. Se algo falhar, não sobra nada no destino."""
    antes = _marca(origem)
    with open(origem, "rb") as de, open(destino, "xb") as para:  # "x": nunca abre um arquivo que já existe
        try:
            shutil.copyfileobj(de, para, 1024 * 1024)
            para.flush()
            os.fsync(para.fileno())
            shutil.copystat(origem, destino)
            if os.fstat(para.fileno()).st_size != antes[0] or _marca(origem) != antes:
                raise OSError(errno.EIO, "o arquivo mudou durante a cópia")
        except BaseException:
            os.unlink(destino)
            raise


def _transferir(origem: Path, destino: Path) -> None:
    """Move sem nunca sobrescrever. os.rename não serve: substitui o destino em silêncio."""
    try:
        os.link(origem, destino, follow_symlinks=False)
    except FileExistsError:
        raise
    except OSError as e:
        if e.errno not in _SEM_LINK:
            raise
        _copiar(origem, destino)
    try:
        os.unlink(origem)
    except OSError:
        os.unlink(destino)
        raise


def _arquivo_comum(p: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(p).st_mode)
    except OSError:
        return False


def _apagar_se_vazia(pasta: Path) -> bool:
    try:
        os.rmdir(pasta)  # só apaga pasta vazia
        return True
    except OSError:
        return False


def mover(arquivo: Path, destino: Path, conversation_id: str,
          criar_destino: bool = False) -> tuple[dict | None, str | None]:
    """Move um arquivo para a pasta `destino`. `criar_destino`: cria a pasta se ela não existir."""
    arquivo, destino = Path(arquivo), Path(destino)
    if not dentro_da_casa(arquivo.parent) or not dentro_da_casa(destino):
        return None, "pc_fora_da_casa"
    if not _arquivo_comum(arquivo):
        return None, "pc_nao_e_arquivo"
    novo, criada = destino / arquivo.name, None
    try:
        if not destino.is_dir():
            if not criar_destino:
                return None, "pc_pasta_nao_existe"
            if not nome_de_pasta_valido(destino.name):
                return None, "pc_nome_de_pasta_invalido"
            destino.mkdir()
            criada = destino
        if destino.resolve() == arquivo.parent.resolve():
            return None, "pc_ja_esta_la"
        _transferir(arquivo, novo)
    except OSError as e:
        if criada:
            _apagar_se_vazia(criada)
        return None, "pc_destino_ocupado" if isinstance(e, FileExistsError) else _motivo(e)
    tamanho, mtime_ns = _marca(novo)
    movimento = _registrar(conversation_id, "mover", novo, origem=str(arquivo), tamanho=tamanho, mtime_ns=mtime_ns,
                           pasta_criada=str(criada) if criada else None)
    return {"id": movimento, "de": arquivo, "para": novo, "pasta_criada": criada}, None


def ultimo_movimento(conversation_id: str) -> int | None:
    """O que "desfaz" desfaz nesta conversa."""
    init_table()
    with get_connection() as conn:
        linha = conn.execute("SELECT id FROM movimentos_arquivos WHERE conversation_id = ? AND estado = 'feito' "
                             "ORDER BY id DESC LIMIT 1", (conversation_id,)).fetchone()
    return linha["id"] if linha else None


_desfazendo = threading.Lock()  # dois cliques não podem desfazer a mesma coisa


def desfazer(movimento_id: int) -> tuple[dict | None, str | None]:
    """Devolve ({"tipo", "de", "para"}, None) ou (None, motivo). Na dúvida, não mexe."""
    init_table()
    with _desfazendo:
        with get_connection() as conn:
            linha = conn.execute("SELECT * FROM movimentos_arquivos WHERE id = ?", (movimento_id,)).fetchone()
        if linha is None:
            return None, "pc_nada_para_desfazer"
        if linha["estado"] != "feito":
            return None, "pc_ja_desfeito"
        atual = Path(linha["destino"])
        if linha["tipo"] == "criar_pasta":
            if atual.is_dir() and not _apagar_se_vazia(atual):
                return None, "pc_pasta_com_coisas"
            volta = None
        else:
            volta = Path(linha["origem"])
            if not _arquivo_comum(atual) or _marca(atual) != (linha["tamanho"], linha["mtime_ns"]):
                return None, "pc_arquivo_mudou"
            try:
                _transferir(atual, volta)
            except FileExistsError:
                return None, "pc_origem_ocupada"
            except OSError as e:
                return None, _motivo(e)
            if linha["pasta_criada"]:
                _apagar_se_vazia(Path(linha["pasta_criada"]))
        with get_connection() as conn:
            conn.execute("UPDATE movimentos_arquivos SET estado = 'desfeito' WHERE id = ?", (movimento_id,))
            conn.commit()
        return {"tipo": linha["tipo"], "de": atual, "para": volta}, None
