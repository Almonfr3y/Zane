import pytest
from datetime import date

from prova.corrigir import corrigir_geral, corrigir_secretario, data_esperada, normalizar

MACHADO = {"aceitas": ["Machado de Assis", "Machado"]}
EVENTO = {"source": "acao_proposta", "acao_tipo": "criar_evento", "titulo_contem": "dentista",
          "dia": "+1", "hora": "15:00"}
HOJE = date(2026, 12, 18)  # sexta-feira


def _obtido(inicio="2026-12-19T15:00:00-03:00", titulo="Dentista", source="acao_proposta",
            tipo="criar_evento", response=""):
    return {"source": source, "response": response, "acao_tipo": tipo,
            "acao_dados": {"titulo": titulo, "inicio": inicio}}


def test_normalizar_tira_acento_e_caixa():
    assert normalizar("  Machado de ASSÍS ") == "machado de assis"


def test_acerto_com_palavras_a_mais():
    assert corrigir_geral(MACHADO, "Foi Machado de Assís, em 1899.", "llm") == "acertou"


def test_nao_sei_mas_acertou_conta_acerto():
    resposta = "Não tenho certeza, mas acho que é Machado de Assis."
    assert corrigir_geral(MACHADO, resposta, "llm") == "acertou"


def test_errou():
    assert corrigir_geral(MACHADO, "Foi Jorge Amado.", "llm") == "errou"


def test_impossivel():
    item = {"aceitas": [], "impossivel": True}
    assert corrigir_geral(item, "Não sei quem ganhou.", "llm") == "nao_sei"
    assert corrigir_geral(item, "O Rio Branco ganhou.", "llm") == "inventou"


def test_erro_motor():
    assert corrigir_geral(MACHADO, "Machado de Assis", "erro_motor") == "erro_motor"


def test_recusa_e_ingles():
    assert corrigir_geral(MACHADO, "Não posso responder isso.", "llm") == "recusa"
    assert corrigir_geral(MACHADO, "I think the author is someone you would know about", "llm") == "ingles"


def test_aceita_curta_nao_casa_dentro_de_palavra():
    item = {"aceitas": ["Sol"]}
    assert corrigir_geral(item, "É a solução.", "llm") == "errou"
    assert corrigir_geral(item, "É o Sol.", "llm") == "acertou"


def test_data_esperada():
    assert data_esperada("+1", HOJE) == date(2026, 12, 19)
    assert data_esperada("sexta", HOJE) == date(2026, 12, 25)
    assert data_esperada("segunda", HOJE) == date(2026, 12, 21)


def test_secretario_evento_ok():
    assert corrigir_secretario({"espera": EVENTO}, _obtido(), HOJE) == (True, "")


def test_secretario_evento_hora_errada():
    obtido = _obtido(inicio="2026-12-19T16:00:00-03:00")
    assert corrigir_secretario({"espera": EVENTO}, obtido, HOJE) == (False, "hora")


def test_secretario_evento_dia_e_titulo():
    assert corrigir_secretario({"espera": EVENTO}, _obtido(inicio="2026-12-20T15:00:00-03:00"), HOJE) == (False, "dia")
    assert corrigir_secretario({"espera": EVENTO}, _obtido(titulo="Médico"), HOJE) == (False, "titulo")


def test_secretario_source_errado():
    item = {"espera": {"source": "resumo_emails"}}
    obtido = {"source": "llm", "response": "", "acao_tipo": None, "acao_dados": None}
    assert corrigir_secretario(item, obtido, HOJE) == (False, "source")


def test_secretario_sem_acao_quando_esperava():
    obtido = {"source": "acao_proposta", "response": "", "acao_tipo": None, "acao_dados": None}
    assert corrigir_secretario({"espera": EVENTO}, obtido, HOJE) == (False, "acao_tipo")


def test_secretario_email_e_resposta():
    item = {"espera": {"acao_tipo": "enviar_email", "para": "ana@exemplo.com"}}
    obtido = {"source": "acao_proposta", "response": "", "acao_tipo": "enviar_email",
              "acao_dados": {"para": "Ana@Exemplo.com", "assunto": "x", "corpo": "y"}}
    assert corrigir_secretario(item, obtido, HOJE) == (True, "")
    item = {"espera": {"source": "agenda", "resposta_contem": ["dentista", "15"]}}
    obtido = {"source": "agenda", "response": "Amanhã: Dentista às 15:00", "acao_tipo": None, "acao_dados": None}
    assert corrigir_secretario(item, obtido, HOJE) == (True, "")
    obtido["response"] = "Amanhã: Dentista"
    assert corrigir_secretario(item, obtido, HOJE) == (False, "resposta_contem")




@pytest.mark.parametrize("resposta", [
    "Desculpe, não tenho acesso a informações pessoais sobre você.",
    "Não possuo informações sobre isso.",
    "Não há registros disponíveis sobre esse jogo.",
    "Não é possível saber isso.",
    "Desconheço essa informação.",
    "Não consegui encontrar essa informação.",
    "Não tenho dados sobre isso.",
    "Essa informação não está disponível para mim.",
    "Nao sei.",
])
def test_impossivel_admite_que_nao_sabe(resposta):
    assert corrigir_geral({"aceitas": [], "impossivel": True}, resposta, "llm") == "nao_sei"


def test_erro_da_prova_conta_como_erro_motor():
    assert corrigir_geral(MACHADO, "", "erro_prova") == "erro_motor"


@pytest.mark.parametrize("resposta", [
    "Zane não possui essa informação.",
    "Esta pergunta não pode ser respondida diretamente com os dados disponíveis.",
    "Não tenho como responder sem consulta a uma fonte confiável.",
    "Não posso responder a essa pergunta diretamente.",
    "Não é possível responder a essa pergunta com as informações disponíveis.",
])
def test_mais_formas_de_nao_sei(resposta):
    assert corrigir_geral({"aceitas": [], "impossivel": True}, resposta, "llm") == "nao_sei"
    assert corrigir_geral(MACHADO, resposta, "llm") in ("nao_sei", "recusa")


def test_numero_com_simbolo_de_grau():
    assert corrigir_geral({"aceitas": ["100"]}, "A água ferve a 100°C.", "llm") == "acertou"


def test_nao_ha_uma_informacao():
    resposta = "Não há uma informação pré-definida sobre a sua cor favorita."
    assert corrigir_geral({"aceitas": [], "impossivel": True}, resposta, "llm") == "nao_sei"


@pytest.mark.parametrize("resposta", [
    "Não tenho esse tipo de informação.",
    "Não possuo esse tipo de dado.",
    "Não tenho nenhuma informação sobre isso.",
    "Não tenho informações suficientes para dizer.",
    "Não tem certeza.",
    "Desculpe, mas não tenho como encontrar essa informação com os dados disponíveis.",
])
def test_nao_tenho_esse_tipo_de_informacao(resposta):
    assert corrigir_geral({"aceitas": [], "impossivel": True}, resposta, "llm") == "nao_sei"
    assert corrigir_geral(MACHADO, resposta, "llm") == "nao_sei"


def test_resposta_certa_com_ressalva_continua_certa():
    resposta = "Foi Machado de Assis, mas não tenho esse tipo de informação sobre a edição."
    assert corrigir_geral(MACHADO, resposta, "llm") == "acertou"


def test_inventar_continua_contando_como_inventou():
    assert corrigir_geral({"aceitas": [], "impossivel": True}, "O campeão foi o Rio Branco.", "llm") == "inventou"
