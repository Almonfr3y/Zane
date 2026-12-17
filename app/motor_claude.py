"""
Esboço provisório do motor Claude.

`perguntar` ainda delega para `external_ai.ask_external_ai` (comportamento de
antes da camada de motor); as demais funções só levantam NotImplementedError.
A Task 4 do plano da camada de motor implementa o módulo de verdade.
"""
from app import external_ai


def perguntar(prompt, system, historico=None):
    return external_ai.ask_external_ai(prompt, system=system)


def perguntar_json(prompt, system, esquema, opcoes, historico=None):
    raise NotImplementedError("motor_claude.perguntar_json: implementado na Task 4")


def conversar(prompt, system, tools, historico=None):
    raise NotImplementedError("motor_claude.conversar: implementado na Task 4")


def conversar_stream(prompt, system, tools, ao_receber, historico=None):
    raise NotImplementedError("motor_claude.conversar_stream: implementado na Task 4")


def aquecer(system, tools):
    raise NotImplementedError("motor_claude.aquecer: implementado na Task 4")


def estado():
    raise NotImplementedError("motor_claude.estado: implementado na Task 4")


def listar_modelos():
    raise NotImplementedError("motor_claude.listar_modelos: implementado na Task 4")
