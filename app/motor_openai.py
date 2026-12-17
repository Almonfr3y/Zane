"""
Esboço provisório do motor compatível com OpenAI (LM Studio, llama.cpp etc.).

Só existe para o `motor_ia` poder importá-lo. A Task 3 do plano da camada de
motor implementa as funções de verdade.
"""


def perguntar(prompt, system, historico=None):
    raise NotImplementedError("motor_openai.perguntar: implementado na Task 3")


def perguntar_json(prompt, system, esquema, opcoes, historico=None):
    raise NotImplementedError("motor_openai.perguntar_json: implementado na Task 3")


def conversar(prompt, system, tools, historico=None):
    raise NotImplementedError("motor_openai.conversar: implementado na Task 3")


def conversar_stream(prompt, system, tools, ao_receber, historico=None):
    raise NotImplementedError("motor_openai.conversar_stream: implementado na Task 3")


def aquecer(system, tools):
    raise NotImplementedError("motor_openai.aquecer: implementado na Task 3")


def estado():
    raise NotImplementedError("motor_openai.estado: implementado na Task 3")


def listar_modelos():
    raise NotImplementedError("motor_openai.listar_modelos: implementado na Task 3")
