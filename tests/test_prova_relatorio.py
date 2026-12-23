import os
import sqlite3

from prova import reais, relatorio

INFO = {"motor": "ollama", "modelo": "qwen2.5:3b", "data": "2026-12-18 10:00", "versao": "curta", "pausa_min": 0.0}


def _geral(id_, area, nota, resposta="r"):
    return {"id": id_, "area": area, "pergunta": f"pergunta {id_}", "resposta": resposta, "nota": nota, "segundos": 2.0}


def _sec(id_, tipo, ok):
    return {"id": id_, "tipo": tipo, "pedido": f"pedido {id_}", "response": "x", "ok": ok,
            "motivo": "" if ok else "hora", "segundos": 4.0}


def test_relatorio_por_area():
    gerais = [_geral("lit-1", "literatura", "acertou"), _geral("lit-2", "literatura", "acertou"),
              _geral("lit-3", "literatura", "errou")]
    texto = relatorio.montar(gerais, [], None, INFO)
    linha = next(l for l in texto.splitlines() if l.startswith("| literatura"))
    assert "2/3" in linha
    assert "qwen2.5:3b" in texto
    assert "lit-3" in texto  # erros listados


def test_relatorio_impossiveis_e_secretario():
    gerais = [_geral("imp-1", "impossivel", "nao_sei"), _geral("imp-2", "impossivel", "inventou")]
    sec = [_sec("evt-1", "criar_evento", True), _sec("evt-2", "criar_evento", False)]
    texto = relatorio.montar(gerais, sec, None, INFO)
    assert "1/2" in next(l for l in texto.splitlines() if l.startswith("| criar_evento"))
    assert "1/2" in next(l for l in texto.splitlines() if "não sei" in l.lower() and l.startswith("|"))
    assert "banco do Zane instalado não encontrado" in texto


def test_relatorio_nunca_mostra_pedido_real():
    texto = relatorio.montar([], [], {"acertos": 7, "total": 10}, INFO)
    assert "7/10" in texto
    assert "Pedidos reais" in texto


def _banco_real(caminho, linhas):
    conn = sqlite3.connect(caminho)
    conn.execute("CREATE TABLE registro_treino (id INTEGER PRIMARY KEY, criado_em TEXT, modelo TEXT, "
                 "texto_usuario TEXT, historico TEXT, ferramenta TEXT, argumentos TEXT, valido INTEGER, "
                 "motivo_invalido TEXT, desfecho TEXT)")
    for texto, ferramenta, valido, desfecho in linhas:
        conn.execute("INSERT INTO registro_treino (criado_em, texto_usuario, ferramenta, argumentos, valido, desfecho) "
                     "VALUES ('x', ?, ?, '{}', ?, ?)", (texto, ferramenta, valido, desfecho))
    conn.commit()
    conn.close()


def test_reais_banco_ausente(tmp_path):
    assert reais.carregar(str(tmp_path / "nao-existe.db")) == []
    assert not (tmp_path / "nao-existe.db").exists()


def test_reais_sem_tabela(tmp_path):
    caminho = tmp_path / "vazio.db"
    sqlite3.connect(caminho).close()
    assert reais.carregar(str(caminho)) == []


def test_reais_le_so_validos_confirmados(tmp_path):
    caminho = str(tmp_path / "zane.db")
    _banco_real(caminho, [("marca dentista", "criar_evento", 1, "confirmado"),
                          ("marca nada", "criar_evento", 1, "cancelado"),
                          ("manda email", "escrever_email", 0, "invalido"),
                          ("o que chegou?", "ver_resumo_emails", 1, "executado")])
    itens = reais.carregar(caminho)
    assert [i["pedido"] for i in itens] == ["marca dentista", "o que chegou?"]
    assert itens[0]["espera"] == {"acao_tipo": "criar_evento"}
    assert itens[1]["espera"] == {"source": "resumo_emails"}


def test_reais_abre_so_leitura(tmp_path):
    caminho = str(tmp_path / "zane.db")
    _banco_real(caminho, [("marca dentista", "criar_evento", 1, "confirmado")])
    antes = os.stat(caminho)
    reais.carregar(caminho)
    depois = os.stat(caminho)
    assert (antes.st_mtime_ns, antes.st_size) == (depois.st_mtime_ns, depois.st_size)
    assert sorted(os.listdir(tmp_path)) == ["zane.db"]


def test_reais_pula_desmarcar(tmp_path):
    """A agenda da prova é falsa: um pedido real de desmarcar nunca acharia o evento dele."""
    caminho = str(tmp_path / "zane.db")
    _banco_real(caminho, [("desmarca a consulta", "desmarcar_evento", 1, "confirmado")])
    assert reais.carregar(caminho) == []


def test_reais_banco_em_wal_nao_cria_arquivos(tmp_path):
    caminho = str(tmp_path / "zane.db")
    _banco_real(caminho, [("marca dentista", "criar_evento", 1, "confirmado")])
    conn = sqlite3.connect(caminho)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.close()
    assert sorted(os.listdir(tmp_path)) == ["zane.db"]
    assert len(reais.carregar(caminho)) == 1
    assert sorted(os.listdir(tmp_path)) == ["zane.db"]


def test_reais_nao_toca_no_shm_de_banco_aberto(tmp_path):
    caminho = str(tmp_path / "zane.db")
    _banco_real(caminho, [("marca dentista", "criar_evento", 1, "confirmado")])
    aberto = sqlite3.connect(caminho)  # como o Zane rodando: WAL com -wal/-shm presentes
    aberto.execute("PRAGMA journal_mode=WAL")
    aberto.execute("INSERT INTO registro_treino (criado_em, texto_usuario, ferramenta, argumentos, valido, desfecho) "
                   "VALUES ('x', 'y', 'criar_evento', '{}', 1, 'cancelado')")
    aberto.commit()
    shm = caminho + "-shm"
    with open(shm, "rb") as f:
        antes = f.read()
    reais.carregar(caminho)
    with open(shm, "rb") as f:
        assert f.read() == antes
    aberto.close()


def test_relatorio_mostra_a_fonte_e_respostas_com_fonte():
    gerais = [dict(_geral("lit-1", "literatura", "acertou"), fonte={"titulo": "Dom Casmurro"}),
              _geral("lit-2", "literatura", "errou")]
    texto = relatorio.montar(gerais, [], None, dict(INFO, fonte="offline"))
    assert "Fonte: offline" in texto
    assert "Respostas com fonte: 1/2" in texto


def test_relatorio_sem_fonte_informada_diz_so_o_modelo():
    assert "Fonte: modelo" in relatorio.montar([], [], None, INFO)


def test_relatorio_conta_perguntas_com_artigo():
    gerais = [dict(_geral("lit-1", "literatura", "acertou"), artigos=2), dict(_geral("lit-2", "literatura", "errou"), artigos=0)]
    assert "Perguntas com artigo encontrado: 1/2" in relatorio.montar(gerais, [], None, dict(INFO, fonte="online"))


def test_relatorio_mostra_a_memoria_do_modelo():
    assert "Memória do modelo: 2.2 GB" in relatorio.montar([], [], None, dict(INFO, memoria_gb=2.168))
    assert "Memória do modelo: não medida" in relatorio.montar([], [], None, dict(INFO, memoria_gb=None))
