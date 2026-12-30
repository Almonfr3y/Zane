"""
Ações do PC pelo chat. O modelo escolheu a ferramenta; aqui o pedido é conferido
com a mensagem da pessoa (pc_conferir) e só então executado. Na dúvida, pergunta.

`source` da resposta: pc_feito, pc_lista (há algo numerado na tela), pc_nada_feito
ou acao_proposta (instalar, que espera a confirmação no cartão).
"""
import logging
import re
import sys
from pathlib import Path

from app import acoes, config, i18n, pc_apps, pc_arquivos, pc_conferir, pc_instalar, pc_listas, registro_treino
from app.database import log_command

logger = logging.getLogger("zane.pc_chat")

MAX_OPCOES = 5
_RE_DESFAZ = re.compile(r"(?:zane )?(?:pode )?(?:desfaz|desfaca|desfazer|undo)(?: (?:isso|isto|a ultima|it|that))?(?: por favor| please)?")
_RE_ASSUNTO_PC = re.compile(r"\b(?:instal\w*|baix\w+|abr(?:ir|o|e|a|indo)|mov(?:er|o|e)|pastas?|arquivos?|aplicativos?|programas?|"
                            r"download|open|move|folders?|files?|apps?)\b")
_RE_PASTA_ANTES = re.compile(r"^(?:(?:a|o|uma|the)\s+)?(?:pasta|folder)\s+(?=\S)", re.IGNORECASE)


def ativo() -> bool:
    return sys.platform == "linux" and config.get_setting("acoes_pc_ativas", "true") == "true"


def pula_cache_e_memoria(text: str) -> bool:
    """Pedido de ação: uma resposta antiga não pode aparecer no lugar dela."""
    return ativo() and pc_conferir.parece_pedido(text)


def aviso_para_o_modelo(text: str) -> str:
    """Pergunta sobre o PC: pede resposta em texto. Vai na mensagem; a lista de ferramentas não muda."""
    sobre_o_pc = pc_conferir.e_pergunta(text) and _RE_ASSUNTO_PC.search(pc_conferir.normalizar(text))
    return i18n.t("pc_aviso_pergunta") if sobre_o_pc and ativo() else ""


# ---------- Respostas ----------

def _responder(text: str, source: str, response: str, **extra) -> dict:
    # Fora do histórico: nomes de arquivos não vão ao motor, que pode ser o Claude.
    return {"route": "local", "source": source, "response": response,
            "command_id": log_command(text, "local", response, source=source),
            "_fora_do_historico": "historico_pc_omitido", **extra}


def _nada(text: str, chave: str, **kw) -> dict:
    return _responder(text, "pc_nada_feito", i18n.t(chave, **kw))


def _nao_dito(text: str, ferramenta: str) -> dict:
    return _nada(text, "pc_nome_nao_dito", exemplo=i18n.t(f"pc_ex_{ferramenta}"))


def _perguntar_qual(text: str, conversa: str, chave: str, acao: str, itens: list[str], rotulos: list[str],
                    extra: dict | None = None, **kw) -> dict:
    """Mostra opções numeradas e guarda o que falta fazer com a escolhida."""
    pc_listas.guardar(conversa, acao, itens, extra)
    return _responder(text, "pc_lista", i18n.t(chave, lista=_numerar(rotulos), **kw))


def _numerar(rotulos: list[str]) -> str:
    return "\n".join(f"{n}. {r}" for n, r in enumerate(rotulos, 1))


def _caminhos(pastas: list[Path]) -> dict:
    return {"itens": [str(p) for p in pastas], "rotulos": [pc_arquivos.mostrar(p) for p in pastas]}


def _veio(valor, text: str) -> bool:
    return pc_conferir.veio_da_pessoa(valor, text)


# ---------- Uma função por ferramenta ----------

def _abrir_este_app(text: str, app: pc_apps.App) -> dict:
    if not pc_apps.abrir_app(app):
        return _nada(text, "pc_nao_abriu", nome=app.nome)
    return _responder(text, "pc_feito", i18n.t("pc_abri_app", nome=app.nome))


def _abrir_app(argumentos: dict, text: str, conversa: str) -> dict:
    nome = argumentos.get("nome")
    if not _veio(nome, text):
        return _nao_dito(text, "abrir_app")
    apps = pc_apps.achar_apps(nome)[:MAX_OPCOES]
    if not apps:
        return _nada(text, "pc_app_nao_achado", nome=nome)
    if len(apps) == 1:
        return _abrir_este_app(text, apps[0])
    nomes = [a.nome for a in apps]
    return _perguntar_qual(text, conversa, "pc_qual_app", "abrir_app", [str(a.arquivo) for a in apps], nomes, {"nomes": nomes})


def _abrir_esta_pasta(text: str, pasta: Path) -> dict:
    curto = pc_arquivos.mostrar(pasta)
    if not pc_arquivos.dentro_da_casa(pasta):
        return _nada(text, "pc_fora_da_casa")
    if not pc_apps.abrir_pasta(pasta):
        return _nada(text, "pc_nao_abriu", nome=curto)
    return _responder(text, "pc_feito", i18n.t("pc_abri_pasta", pasta=curto))


def _abrir_pasta(argumentos: dict, text: str, conversa: str) -> dict:
    nome = argumentos.get("pasta")
    if not _veio(nome, text):
        return _nao_dito(text, "abrir_pasta")
    pastas = pc_arquivos.achar_pastas(nome)
    if not pastas:
        return _nada(text, "pc_pasta_nao_achada", nome=nome)
    if len(pastas) == 1:
        return _abrir_esta_pasta(text, pastas[0])
    return _perguntar_qual(text, conversa, "pc_qual_pasta", "abrir_pasta", **_caminhos(pastas))


def _buscar_arquivo(argumentos: dict, text: str, conversa: str) -> dict:
    termos = argumentos.get("termos")
    if not _veio(termos, text):
        return _nao_dito(text, "buscar_arquivo")
    achados, parcial = pc_arquivos.buscar(termos, limite=MAX_OPCOES)
    aviso = f"\n{i18n.t('pc_busca_parcial')}" if parcial else ""
    if not achados:
        return _responder(text, "pc_nada_feito", i18n.t("pc_arquivo_nao_achado", nome=termos) + aviso)
    pc_listas.guardar(conversa, None, [str(p) for p in achados])
    curtos = [pc_arquivos.mostrar(p) for p in achados]
    response = (i18n.t("pc_achei_um", item=curtos[0]) if len(curtos) == 1
                else i18n.t("pc_achei", total=len(curtos), lista=_numerar(curtos)))
    return _responder(text, "pc_lista", response + aviso)


def _criar_em(text: str, conversa: str, nome: str, onde: Path | None) -> dict:
    feito, motivo = pc_arquivos.criar_pasta(nome, onde, conversa)
    if motivo:
        return _nada(text, motivo)
    return _responder(text, "pc_feito", i18n.t("pc_criei_pasta", pasta=pc_arquivos.mostrar(feito["caminho"])),
                      desfazer=feito["id"])


def _criar_pasta(argumentos: dict, text: str, conversa: str) -> dict:
    nome, onde = argumentos.get("nome"), argumentos.get("onde")
    if not _veio(nome, text) or not pc_conferir.pediu_criar_pasta(text):
        return _nao_dito(text, "criar_pasta")
    nome = _RE_PASTA_ANTES.sub("", nome.strip())
    # Lugar que a pessoa não disse é ignorado: vai para Documentos, e a resposta mostra o caminho.
    if not _veio(onde, text) or pc_conferir.palavras(onde) == pc_conferir.palavras(nome):
        return _criar_em(text, conversa, nome, None)
    lugares = pc_arquivos.achar_pastas(onde)
    if not lugares:
        return _nada(text, "pc_pasta_nao_achada", nome=onde)
    if len(lugares) == 1:
        return _criar_em(text, conversa, nome, lugares[0])
    return _perguntar_qual(text, conversa, "pc_qual_pasta", "criar_pasta", **_caminhos(lugares), extra={"nome": nome})


def _numero_dito(valor, text: str) -> int | None:
    """O item "1" que o modelo mandou, se a pessoa disse mesmo esse número."""
    n = pc_conferir.numero(valor)
    ditos = {pc_conferir.numero(p) for p in pc_conferir.normalizar(text).split()}
    return n if n in ditos else None


def _mover_arquivo(argumentos: dict, text: str, conversa: str) -> dict:
    if pc_conferir.pede_outra_acao(text):
        return _nada(text, "pc_so_movo")
    arquivo, destino = argumentos.get("arquivo"), argumentos.get("destino")
    if not _veio(destino, text):
        return _nao_dito(text, "mover_arquivo")
    criar = pc_conferir.pediu_criar_pasta(text)  # quem decide é a mensagem, não o modelo
    n = _numero_dito(arquivo, text)
    if n is not None:
        lista = pc_listas.ultima(conversa)
        if not lista or lista["acao"] not in (None, "mover"):
            return _nada(text, "pc_sem_lista")
        if n > len(lista["itens"]):
            return _nada(text, "pc_numero_fora", total=len(lista["itens"]))
        return _mover_para(text, conversa, Path(lista["itens"][n - 1]), destino, criar)
    if pc_conferir.numero(arquivo) is not None or not _veio(arquivo, text):
        return _nao_dito(text, "mover_arquivo")

    achados, parcial = pc_arquivos.buscar(arquivo, limite=50, todas=True)
    if not achados:
        return _nada(text, "pc_arquivo_nao_achado", nome=arquivo)
    com_o_nome = [p for p in achados if p.suffix and pc_conferir.normalizar(p.name) == pc_conferir.normalizar(arquivo)]
    achados = (com_o_nome or achados)[:MAX_OPCOES]
    if len(achados) == 1 and not parcial:
        return _mover_para(text, conversa, achados[0], destino, criar)
    return _perguntar_qual(text, conversa, "pc_qual_arquivo", "mover", **_caminhos(achados),
                           extra={"destino": destino, "criar": criar}, destino=destino)


def _mover_para(text: str, conversa: str, arquivo: Path, destino: str, criar: bool) -> dict:
    pastas = pc_arquivos.achar_pastas(destino)
    parecidas = not any(pc_arquivos.tem_o_nome(p, destino) for p in pastas)
    if criar and parecidas:
        pastas = []  # pediu uma pasta nova: a de nome parecido não serve
    elif len(pastas) == 1 and parecidas:
        return _perguntar_qual(text, conversa, "pc_sera_esta_pasta", "mover_para", **_caminhos(pastas),
                               extra={"arquivo": str(arquivo)})
    if len(pastas) > 1:
        return _perguntar_qual(text, conversa, "pc_qual_destino", "mover_para", **_caminhos(pastas),
                               extra={"arquivo": str(arquivo)})
    if pastas:
        return _mover(text, conversa, arquivo, pastas[0], False)
    if not criar:
        return _nada(text, "pc_pasta_nao_existe")
    onde, _, nome = destino.strip().strip("/").rpartition("/")
    lugares = pc_arquivos.achar_pastas(onde) if onde else [pc_arquivos.lugar_padrao()]
    if len(lugares) != 1:
        return _nada(text, "pc_pasta_nao_achada", nome=onde)
    return _mover(text, conversa, arquivo, lugares[0] / _RE_PASTA_ANTES.sub("", nome.strip()), True)


def _mover(text: str, conversa: str, arquivo: Path, pasta: Path, criar: bool) -> dict:
    feito, motivo = pc_arquivos.mover(arquivo, pasta, conversa, criar_destino=criar)
    if motivo:
        return _nada(text, motivo)
    chave = "pc_movi_e_criei" if feito["pasta_criada"] else "pc_movi"
    return _responder(text, "pc_feito", i18n.t(chave, arquivo=arquivo.name, pasta=pc_arquivos.mostrar(pasta)),
                      desfazer=feito["id"])


def _propor_instalar(text: str, conversa: str, pacote: dict) -> dict:
    if pacote["instalado"]:
        return _nada(text, "pc_ja_instalado", nome=pacote["nome"])
    pacote = pc_instalar.completar(pacote)
    descricao = pc_instalar.descrever(pacote)
    acao = acoes.propor(conversa, pacote, descricao, None, tipo="instalar_app")
    return _responder(text, "acao_proposta", i18n.t("pc_instalar_confirmar", descricao=descricao), acao_pendente=acao)


def _instalar_app(argumentos: dict, text: str, conversa: str) -> dict:
    nome = argumentos.get("nome")
    if not _veio(nome, text):
        return _nao_dito(text, "instalar_app")
    pacotes, exato = pc_instalar.procurar(nome)
    if not pacotes:
        return _nada(text, "pc_pacote_nao_achado", nome=nome)
    if exato:
        return _propor_instalar(text, conversa, pacotes[0])
    rotulos = [f"{p['nome']} ({i18n.t('pc_origem_' + p['origem'])}): {p['descricao']}" for p in pacotes]
    return _perguntar_qual(text, conversa, "pc_qual_pacote", "instalar_app", [p["id"] for p in pacotes], rotulos,
                           {"pacotes": pacotes})


_FERRAMENTAS = {"abrir_app": _abrir_app, "abrir_pasta": _abrir_pasta, "buscar_arquivo": _buscar_arquivo,
                "criar_pasta": _criar_pasta, "mover_arquivo": _mover_arquivo, "instalar_app": _instalar_app}


def executar(nome: str, argumentos: dict, text: str, conversation_id: str) -> dict:
    """Executa (ou recusa) a ação que o modelo escolheu e devolve a resposta do orquestrador."""
    nome, argumentos = pc_conferir.resolver(nome, argumentos, text)
    if pc_conferir.e_pergunta(text):
        resposta = _nada(text, "pc_era_pergunta")
    else:
        resposta = _FERRAMENTAS[nome](argumentos if isinstance(argumentos, dict) else {}, text, conversation_id)
    try:  # só a escolha e o desfecho: a mensagem e os argumentos têm nomes de arquivos
        registro_treino.registrar("", "", nome, {}, resposta["source"] != "pc_nada_feito", None, resposta["source"])
    except Exception as e:
        logger.warning(f"Não foi possível gravar o registro de treino: {e}")
    return resposta


# ---------- "desfaz" e "o 2", sem passar pelo modelo ----------

def desfazer(movimento_id: int) -> tuple[bool, str]:
    feito, motivo = pc_arquivos.desfazer(movimento_id)
    if motivo:
        return False, i18n.t(motivo)
    if feito["tipo"] == "criar_pasta":
        return True, i18n.t("pc_desfeito_pasta", pasta=pc_arquivos.mostrar(feito["de"]))
    return True, i18n.t("pc_desfeito_mover", arquivo=feito["para"].name, pasta=pc_arquivos.mostrar(feito["para"].parent))


def _escolher(text: str, conversa: str, lista: dict, n: int) -> dict:
    acao, itens, extra = lista["acao"], lista["itens"], lista["extra"]
    if n > len(itens):
        return _nada(text, "pc_numero_fora", total=len(itens))
    pc_listas.esquecer(conversa)
    item = itens[n - 1]
    if acao == "abrir_app":
        return _abrir_este_app(text, pc_apps.App(extra["nomes"][n - 1], Path(item)))
    if acao == "abrir_pasta":
        return _abrir_esta_pasta(text, Path(item))
    if acao == "criar_pasta":
        return _criar_em(text, conversa, extra["nome"], Path(item))
    if acao == "mover":
        return _mover_para(text, conversa, Path(item), extra["destino"], extra["criar"])
    if acao == "mover_para":
        return _mover(text, conversa, Path(extra["arquivo"]), Path(item), False)
    return _propor_instalar(text, conversa, extra["pacotes"][n - 1])


def resposta_curta(text: str, conversation_id: str) -> dict | None:
    """"Desfaz", ou o número de uma lista que está esperando a escolha. None: segue o fluxo."""
    if not conversation_id or not ativo():
        return None
    if _RE_DESFAZ.fullmatch(pc_conferir.normalizar(text)):
        movimento = pc_arquivos.ultimo_movimento(conversation_id)
        if movimento is None:
            return None
        deu, response = desfazer(movimento)
        return _responder(text, "pc_feito" if deu else "pc_nada_feito", response)
    lista = pc_listas.ultima(conversation_id)
    if not lista or not lista["acao"]:
        return None
    n = pc_conferir.numero(text)
    if n is not None:
        return _escolher(text, conversation_id, lista, n)
    # Mudou de assunto: um número dito depois ("que horas?" "15") não é mais a escolha.
    if lista["acao"] == "mover":
        pc_listas.guardar(conversation_id, None, lista["itens"])  # "move o 1 para…" continua valendo
    else:
        pc_listas.esquecer(conversation_id)
    return None
