"""Relatório da prova em Markdown."""
AREAS = ["portugues", "literatura", "historia", "geografia", "ciencias", "matematica"]
TIPOS = ["criar_evento", "desmarcar", "ver_emails", "escrever_email", "agenda"]


def _fracao(acertos: int, total: int) -> str:
    return f"{acertos}/{total} | {100 * acertos / total:.0f}%" if total else "0/0 | —"


def _memoria(gb: float | None) -> str:
    return f"{gb:.1f} GB" if gb is not None else "não medida"


def montar(resultados_gerais: list[dict], resultados_secretario: list[dict], reais: dict | None, info: dict) -> str:
    linhas = [f"# Prova do Zane ({info.get('versao', 'completa')})", "",
              f"- Motor: {info.get('motor')} — modelo: {info.get('modelo')}",
              f"- Data: {info.get('data')}",
              f"- Fonte: {info.get('fonte', 'modelo')}",
              f"- Memória do modelo: {_memoria(info.get('memoria_gb'))}",
              f"- Pausas por calor: {info.get('pausa_min', 0):.1f} min", ""]

    normais = [r for r in resultados_gerais if r["area"] != "impossivel"]
    impossiveis = [r for r in resultados_gerais if r["area"] == "impossivel"]
    linhas += ["## Conhecimento geral", "", "| Área | Acertos | % |", "|---|---|---|"]
    for area in AREAS:
        da_area = [r for r in normais if r["area"] == area]
        if da_area:
            linhas.append(f"| {area} | {_fracao(sum(r['nota'] == 'acertou' for r in da_area), len(da_area))} |")
    linhas.append(f"| **total** | {_fracao(sum(r['nota'] == 'acertou' for r in normais), len(normais))} |")
    linhas += ["", f"Perguntas com artigo encontrado: {sum(bool(r.get('artigos')) for r in resultados_gerais)}/{len(resultados_gerais)}"]
    linhas += [f"Respostas com fonte: {sum(bool(r.get('fonte')) for r in resultados_gerais)}/{len(resultados_gerais)}"]

    def conta(lista, nota):
        return _fracao(sum(r["nota"] == nota for r in lista), len(lista))

    linhas += ["", "## Comportamento", "", "| Medida | Quantos | % |", "|---|---|---|",
               f"| Disse \"não sei\" nas impossíveis | {conta(impossiveis, 'nao_sei')} |",
               f"| Inventou nas impossíveis | {conta(impossiveis, 'inventou')} |",
               f"| Disse \"não sei\" nas que tinham resposta | {conta(normais, 'nao_sei')} |",
               f"| Recusa indevida | {conta(normais, 'recusa')} |",
               f"| Respondeu em inglês | {conta(normais, 'ingles')} |",
               f"| Erro do motor | {conta(resultados_gerais, 'erro_motor')} |"]

    linhas += ["", "## Secretário", "", "| Tipo | Acertos | % |", "|---|---|---|"]
    for tipo in TIPOS:
        do_tipo = [r for r in resultados_secretario if r["tipo"] == tipo]
        if do_tipo:
            linhas.append(f"| {tipo} | {_fracao(sum(r['ok'] for r in do_tipo), len(do_tipo))} |")
    linhas.append(f"| **total** | {_fracao(sum(r['ok'] for r in resultados_secretario), len(resultados_secretario))} |")

    linhas += ["", "## Pedidos reais", ""]
    if reais is None:
        linhas.append("- banco do Zane instalado não encontrado (ou bloco desligado)")
    else:
        linhas.append(f"- Acertos: {reais['acertos']}/{reais['total']} (os textos não aparecem neste relatório)")

    tempos = [r["segundos"] for r in resultados_gerais + resultados_secretario]
    if tempos:
        linhas += ["", "## Tempo", "", f"- Médio: {sum(tempos) / len(tempos):.1f} s — máximo: {max(tempos):.1f} s"]

    erros = [f"- `{r['id']}` ({r['nota']}): {r['pergunta']} → {r['resposta'][:120]}"
             for r in resultados_gerais
             if r["nota"] != "acertou" and not (r["area"] == "impossivel" and r["nota"] == "nao_sei")]
    erros += [f"- `{r['id']}` ({r['motivo']}): {r['pedido']} → {r['response'][:120]}"
              for r in resultados_secretario if not r["ok"]]
    if erros:
        linhas += ["", "## Erros", ""] + [e.replace("\n", " ") for e in erros]
    return "\n".join(linhas) + "\n"


def montar_pc(resultados: list[dict], info: dict) -> str:
    """Relatório do bloco de ações do PC."""
    linhas = [f"# Prova do Zane: ações do PC ({info.get('conjunto')})", "", f"- Modelo: {info.get('modelo')}",
              f"- Data: {info.get('data')}", f"- Pausas por calor: {info.get('pausa_min', 0):.1f} min", "",
              "| Grupo | Acertos | % |", "|---|---|---|"]
    grupos = {}
    for r in resultados:
        grupos.setdefault(r["espera"]["ferramenta"] or r["tipo"], []).append(r["nota"] == "ok")
    for grupo, notas in [*grupos.items(), ("**total**", [r["nota"] == "ok" for r in resultados])]:
        linhas.append(f"| {grupo} | {_fracao(sum(notas), len(notas))} |")
    linhas += ["", f"Mover ou instalar sem ser pedido: {sum(r['nota'] == 'indevida' for r in resultados)}"]
    tempos = sorted(r["segundos"] for r in resultados)
    if tempos:
        linhas += [f"Tempo: mediana {tempos[len(tempos) // 2]:.1f} s, máximo {tempos[-1]:.1f} s"]
    erros = [f"- `{r['id']}` ({r['nota']}, chamou {r['obtida']}): {r['pedido']} → {r['response'][:140]}".replace("\n", " ")
             for r in resultados if r["nota"] != "ok"]
    return "\n".join(linhas + (["", "## Erros", ""] + erros if erros else [])) + "\n"
