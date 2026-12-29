"""O painel segue o guia visual e funciona sem internet."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import main

PAGINA = Path(main.STATIC_DIR, "index.html").read_text(encoding="utf-8")


def test_cores_do_guia():
    for cor in ("#0B0A0D", "#16131B", "#2A1F42", "#8B5CF6", "#B52A6E", "#9E2261"):
        assert cor in PAGINA


def test_nenhuma_variavel_de_cor_sem_definicao():
    usadas, definidas = set(re.findall(r"var\((--[\w-]+)", PAGINA)), set(re.findall(r"(--[\w-]+)\s*:", PAGINA))
    assert usadas <= definidas


def test_letra_vem_do_proprio_zane():
    cliente = TestClient(main.app)
    fontes = re.findall(r'url\("(/static/fontes/[^"]+)"\)', PAGINA)
    assert len(fontes) == 2 and all(cliente.get(f).content[:4] == b"wOF2" for f in fontes)
    assert "fonts.googleapis" not in PAGINA and "fonts.gstatic" not in PAGINA


def test_todo_texto_da_pagina_existe_nos_dois_idiomas():
    chaves = set(re.findall(r'data-i18n(?:-html|-placeholder)?="(\w+)"', PAGINA))
    assert not [c for c in chaves if len(re.findall(rf"\b{c}: ", PAGINA)) < 2]
