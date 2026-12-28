"""Filtro da fonte de consulta: o que pode ir à Wikipédia e com quais palavras."""
import json
import os

import pytest

from app import config, orchestrator
from app.fonte_filtro import pergunta_consultavel, termos_de_busca

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_nenhum_pedido_de_secretario_da_prova_e_consultavel():
    with open(os.path.join(RAIZ, "prova", "itens", "secretario.json"), encoding="utf-8") as f:
        itens = json.load(f)
    for item in itens:
        assert not pergunta_consultavel(item["pedido"]), (item["id"], item["pedido"])


@pytest.mark.parametrize("pergunta", [
    "Quem escreveu Dom Casmurro?",
    "Qual é a capital da Austrália?",
    "Em que ano foi a Proclamação da República?",
    "O que é fotossíntese?",
    "Em que cidade aconteceu a Semana de Arte Moderna?",
    "Em que ano terminou a Segunda Guerra Mundial?",
    'Quem escreveu a "Canção do Exílio", que começa com "Minha terra tem palmeiras"?',
    "Quem foi o vereador mais votado de Ibitirama em 1972?",
])
def test_perguntas_de_conhecimento_sao_consultaveis(pergunta):
    assert pergunta_consultavel(pergunta)


@pytest.mark.parametrize("pergunta", [
    "Qual é o meu nome?",
    "Lembra o que eu te disse ontem?",
    "Quanto é 15 vezes 4?",
    "Qual a média de 10, 20 e 60?",
    "Qual o plural de cidadão?",
    "Como se escreve excessão?",
    "Quem é você?",
])
def test_pessoal_conta_e_lingua_nao_sao_consultaveis(pergunta):
    assert not pergunta_consultavel(pergunta)


def test_termos_tiram_palavras_vazias_e_mantem_nomes():
    assert termos_de_busca("Quem escreveu Dom Casmurro?") == "escreveu Dom Casmurro"
    assert termos_de_busca("Qual é a capital da Austrália?") == "capital Austrália"


def test_so_palavras_vazias_nao_busca():
    assert termos_de_busca("o que é isso?") == ""


def test_configuracoes_validadas(banco_temporario):
    assert config.DEFAULT_SETTINGS["fonte_consulta"] == "modelo"
    assert config.get_setting("fonte_consulta") == "modelo"
    config.set_setting("fonte_consulta", "wikipedia_offline")
    assert config.get_setting("fonte_consulta") == "wikipedia_offline"
    with pytest.raises(ValueError):
        config.set_setting("fonte_consulta", "google")
    with pytest.raises(ValueError):
        config.set_setting("fonte_online_aceita", "talvez")
    assert "fonte_online_aceita" in orchestrator.CHAVES_SO_PELA_TELA
    assert "fonte_zim_arquivo" in orchestrator.CHAVES_SO_PELA_TELA


# Revisão final: recados, textos pessoais, conversa curta e mensagens longas não vão à fonte.
@pytest.mark.parametrize("texto", [
    "avisa a Ana que o Pedro vai atrasar",
    "diz pro João que o contrato foi aprovado",
    "encaminha pro Carlos o último",
    "fui diagnosticado com diabetes, o que devo comer?",
    "Traduz para o inglês: estou muito doente e não consigo trabalhar",
    "Resume esse texto: O relatório interno da Acme mostrou prejuízo e vamos demitir o gerente Carlos Souza por fraude",
    "o que tenho dia 20 de março?",
    "oi", "obrigado", "ok", "sim", "bom dia", "tudo bem?", "valeu Zane", "não sei", "deixa mais formal",
    "responda-me: quem foi Tiradentes?",
])
def test_recados_pessoais_e_conversa_nao_sao_consultaveis(texto):
    assert not pergunta_consultavel(texto)


def test_mensagem_longa_nao_e_consultavel():
    assert not pergunta_consultavel("Quem foi " + " ".join(["palavra"] * 30) + "?")


def test_termos_no_maximo_seis():
    assert len(termos_de_busca("Qual a relação entre Revolução Francesa Iluminismo Napoleão Bonaparte Robespierre Danton Marat?").split()) <= 6


# Prova offline: perguntas de gramática recebiam artigo sem relação ("coletivo de lobos" → espécies de lobo).
@pytest.mark.parametrize("pergunta", [
    "Qual é o coletivo de lobos?", 'Qual é o antônimo de "generoso"?', 'Qual é o diminutivo de "pé"?',
    'Qual é o aumentativo de "casa"?', 'Qual é a classe gramatical da palavra "rapidamente"?',
    'Quantas sílabas tem a palavra "paralelepípedo"?', "Como se chama a palavra cuja sílaba tônica é a última?",
    'Em que tempo verbal está "eu cantarei"?', "Que sinal de pontuação se usa no fim de uma pergunta direta?",
    'Qual figura de linguagem aparece em "Ela é uma flor"?',
])
def test_perguntas_de_gramatica_nao_sao_consultaveis(pergunta):
    assert not pergunta_consultavel(pergunta)
