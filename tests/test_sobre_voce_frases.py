"""Frases escritas ANTES do código de app/sobre_voce.py, para a medida ser isenta."""
import pytest

from app import sobre_voce

GUARDAR = {
    "guarda que eu sou alérgico a dipirona": "eu sou alérgico a dipirona",
    "Zane, guarda aí que meu irmão se chama Pedro": "meu irmão se chama Pedro",
    "lembra que eu não como carne": "eu não como carne",
    "lembre-se que eu moro em Vila Velha": "eu moro em Vila Velha",
    "lembre de que eu torço para o Vasco": "eu torço para o Vasco",
    "memoriza: minha placa é ABC1D23": "minha placa é ABC1D23",
    "anota aí que o aniversário da minha mãe é 12 de março": "o aniversário da minha mãe é 12 de março",
    "não esquece que eu sou canhoto": "eu sou canhoto",
    "não se esqueça de que minha filha tem 4 anos": "minha filha tem 4 anos",
    "quero que você saiba que eu estudo à noite": "eu estudo à noite",
    "fica sabendo que meu carro é um Gol 2015": "meu carro é um Gol 2015",
    "por favor, guarde na memória que uso sapato 41": "uso sapato 41",
    "grava isso: eu calço 38": "eu calço 38",
    "guarda pra mim que toda terça eu tenho aula de inglês": "toda terça eu tenho aula de inglês",
    "saiba que eu prefiro respostas curtas": "eu prefiro respostas curtas",
    "registra que eu trabalho na UVV.": "eu trabalho na UVV",
}
LISTAR = [
    "o que você sabe sobre mim?", "o que vc lembra de mim", "Zane, o que você guardou sobre mim?",
    "me mostra o que você sabe sobre mim", "o que você sabe a meu respeito?", "lista o que você tem guardado sobre mim",
    "quais coisas você sabe de mim?", "o que você já sabe sobre mim?",
]
ESQUECER = {
    "esquece que eu sou alérgico a dipirona": "eu sou alérgico a dipirona",
    "pode esquecer que eu não como carne": "eu não como carne",
    "esqueça o que eu falei sobre a dipirona": "a dipirona",
    "apaga da memória que meu irmão se chama Pedro": "meu irmão se chama Pedro",
    "esquece o que você sabe sobre o meu carro": "o meu carro",
    "tira da memória que eu calço 38": "eu calço 38",
}
NADA = [
    "lembra que amanhã tenho dentista", "guarda que hoje às 15h tem reunião", "lembra que dia é hoje?",
    "você lembra que eu te falei do João?", "esquece, deixa pra lá", "esquece", "guarda-chuva é junto ou separado?",
    "quem é a guarda que protege o rei?", "o que você sabe sobre buracos negros?", "o que você sabe sobre mim e a física?",
    "esquece o que eu disse", "me lembra de comprar pão", "anota que preciso comprar pão", "apaga o lembrete do pão",
    "cancela o dentista", "como guardar que senha usei?", "lembra que você é um assistente", "não esquece de mim",
    "lembra que a gente conversou ontem?", "escreve um e-mail dizendo: guarda que eu chego cedo",
    "o que é memória?", "registra um evento na sexta", "saiba mais sobre vacinas", "traduz: lembra que eu te amo",
]


@pytest.mark.parametrize("frase,fato", GUARDAR.items())
def test_guardar(frase, fato):
    assert sobre_voce.ler(frase) == ("guardar", fato)


@pytest.mark.parametrize("frase", LISTAR)
def test_listar(frase):
    assert sobre_voce.ler(frase) == ("listar", "")


@pytest.mark.parametrize("frase,alvo", ESQUECER.items())
def test_esquecer(frase, alvo):
    assert sobre_voce.ler(frase) == ("esquecer", alvo)


@pytest.mark.parametrize("frase", NADA)
def test_nao_e_sobre_a_pessoa(frase):
    assert sobre_voce.ler(frase) is None
