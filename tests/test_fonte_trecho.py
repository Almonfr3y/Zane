"""Da pergunta ao pedaço certo da Wikipédia: assuntos, escolha do artigo e resumo."""
import pytest

from app import fonte_consulta, fonte_trecho, fonte_zim


def _trecho(titulo, texto, ficha=(), do_assunto=True):
    return {"titulo": titulo, "texto": texto, "ficha": list(ficha), "do_assunto": do_assunto,
            "url": "/fonte/artigo/x", "tipo": "offline"}


def test_titulo_entre_aspas_vem_inteiro_e_no_sentido_da_pergunta():
    r = fonte_trecho.assuntos('Quem escreveu "O Quinze"?')
    assert r[0] == "O Quinze (livro)"
    assert "O Quinze" in r and "Quinze" not in r


def test_sentido_acompanha_o_verbo():
    assert "Guernica (quadro)" in fonte_trecho.assuntos('Quem pintou "Guernica"?')
    assert "O Guarani (ópera)" in fonte_trecho.assuntos('Quem compôs "O Guarani"?')


@pytest.mark.parametrize("pergunta, titulo", [
    ("Em que ano começou a Guerra do Paraguai?", "Guerra do Paraguai"),
    ("Em que ano caiu o Muro de Berlim?", "Muro de Berlim"),
    ("O que é um buraco negro?", "Buraco negro"),
])
def test_titulo_guarda_as_palavras_de_ligacao(pergunta, titulo):
    assert titulo in fonte_trecho.assuntos(pergunta)


def test_ficha_responde_antes_do_texto():
    canada = _trecho("Canadá", "Canadá é um país da América do Norte. Tem dez províncias.",
                     [("Capital", "Ottawa"), ("Moeda", "Dólar canadense")])
    assert fonte_trecho.resumir(canada, "Qual é a capital do Canadá?", 300).startswith("Capital: Ottawa")
    assert "Ottawa" not in fonte_trecho.resumir(canada, "O que é o Canadá?", 300)


def test_ficha_de_outro_assunto_nao_vale():
    outro = _trecho("Outro Livro", "Outro Livro é um romance publicado pela editora Dom Quixote.",
                    [("Autor(es)", "Pepetela")], do_assunto=False)
    certo = _trecho("Dom Quixote", "Dom Quixote é um romance de Miguel de Cervantes.",
                    [("Autor(es)", "Miguel de Cervantes")])
    pergunta = 'Quem escreveu "Dom Quixote"?'
    assert fonte_trecho.pontuar(certo, pergunta) > fonte_trecho.pontuar(outro, pergunta)
    assert "Autor(es)" not in fonte_trecho.resumir(outro, pergunta, 300)


def test_pergunta_de_ano_prefere_a_frase_com_data():
    muro = _trecho("Muro de Berlim", "O Muro de Berlim foi uma barreira na Alemanha. Era feito de concreto. "
                   "O muro caiu em novembro de 1989.")
    assert "1989" in fonte_trecho.resumir(muro, "Em que ano caiu o Muro de Berlim?", 90)


def test_resumo_respeita_o_limite():
    longo = _trecho("Assunto", "Assunto " + "muito longo " * 80 + ". " + "Outra frase do assunto " * 40 + ".",
                    [("Capital", "x" * 150)])
    assert len(fonte_trecho.resumir(longo, "Qual é a capital do Assunto?", 300)) <= 301


def test_abreviacao_nao_corta_a_frase():
    assert fonte_trecho._frases("D. Pedro II governou. Depois veio a República.") == [
        "D. Pedro II governou.", "Depois veio a República."]


def test_ficha_lida_da_tabela_do_artigo():
    html = (b'<table class="infobox"><tr><th colspan="2">Canada</th></tr>'
            b'<tr><th>Capital</th><td><a>Ottawa</a><sup>[1]</sup></td></tr>'
            b'<tr><td>Moeda:</td><td>Dolar<table><tr><td>a</td><td>b</td></tr></table></td></tr></table>'
            b'<table><tr><td>Fora</td><td>da ficha</td></tr></table>')
    assert fonte_zim._ficha(html) == [("Capital", "Ottawa"), ("Moeda", "Dolar")]


def test_pronuncia_sai_do_texto():
    assert fonte_zim._limpar("Londres (em inglês: London, AFI: [ˈlʌndən]) é a capital (desde 1066).[1]") == \
        "Londres é a capital (desde 1066)."


def test_titulo_citado_e_sempre_relevante():
    poema = _trecho("Vou-me embora pra Pasárgada", "É um poema de Manuel Bandeira.")
    pergunta = 'Quem é o autor do poema "Vou-me Embora pra Pasárgada"?'
    assert fonte_consulta._relevante(poema, pergunta, "autor poema Vou-me Embora Pasárgada")


# ---------- só entrega o trecho se ele responde ----------

def test_trecho_que_nao_responde_nao_vale():
    lei = _trecho("Lei Áurea", "A Lei Áurea extinguiu a escravidão no Brasil. O processo foi gradual.")
    assert not fonte_trecho.responde(lei, "Quem assinou a Lei Áurea?")
    assert fonte_trecho.responde(lei, "O que foi a Lei Áurea?")


def test_capital_de_estado_vai_para_o_estado():
    r = fonte_trecho.assuntos("Qual é a capital do Espírito Santo?")
    assert r.index("Espírito Santo (estado)") < r.index("Espírito Santo")
    religiao = _trecho("Espírito Santo", "No cristianismo, o Espírito Santo é a terceira pessoa da Trindade.")
    assert not fonte_trecho.responde(religiao, "Qual é a capital do Espírito Santo?")


@pytest.mark.parametrize("frase, vale", [("O Saara é o maior deserto do mundo.", True),
                                         ("O deserto da Patagônia é o sétimo maior deserto do mundo.", False)])
def test_superlativo_exige_a_frase_exata(frase, vale):
    assert fonte_trecho.responde(_trecho("Deserto", frase, do_assunto=False), "Qual é o maior deserto do mundo?") is vale


def test_quantos_exige_um_numero():
    pergunta = "Quantos planetas tem o Sistema Solar?"
    assert not fonte_trecho.responde(_trecho("Sistema Solar", "O Sistema Solar tem planetas e luas."), pergunta)
    assert fonte_trecho.responde(_trecho("Sistema Solar", "O Sistema Solar tem oito planetas."), pergunta)


def test_ano_do_fato_nao_e_o_do_nascimento():
    colombo = _trecho("Cristóvão Colombo", "Colombo foi um navegador que chegou à América em 1492.",
                      [("Nascimento", "1451"), ("Morte", "1506")])
    assert "1451" not in fonte_trecho.resumir(colombo, "Em que ano Cristóvão Colombo chegou à América?", 300)
    assert "1451" in fonte_trecho.resumir(colombo, "Em que ano nasceu Cristóvão Colombo?", 300)
