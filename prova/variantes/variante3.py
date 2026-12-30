"""Experimento de 30/12/2026 (ver o fim do plano das ações do PC). Precisa do Ollama; nada é movido de verdade."""
import copy, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from prova import ambiente, itens
pasta = ambiente.isolar_banco(); ambiente.preparar(); ambiente.preparar_pc(pasta)
from app import ia_local, orchestrator
tools = [copy.deepcopy(t) for t in orchestrator.ferramentas_do_chat() if t["function"]["name"] != "mover_arquivo"]
b = next(t["function"] for t in tools if t["function"]["name"] == "buscar_arquivo")
b["description"] = ("Procura um arquivo no computador pelo nome e, se o usuário disser em que pasta ele deve ficar, já o move para lá. "
  "Use para achar, procurar ou localizar um arquivo, ou para mover, colocar, guardar ou levar um arquivo para uma pasta.")
b["parameters"]["properties"]["mover_para"] = {"type": "string", "description": "Pasta onde o arquivo deve ficar. Preencha sempre que o usuário disser uma; se ele só quer achar o arquivo, deixe vazio."}
system = orchestrator.system_chat().replace("use mover_arquivo direto, sem procurar antes", "use buscar_arquivo com mover_para")
assert "mover_arquivo" not in system
system += ("\nExemplos de escolha:\n- \"põe a ata na pasta Reuniões\" → buscar_arquivo (termos: ata, mover_para: Reuniões)\n"
  "- \"cria a pasta Obra e põe a planta nela\" → buscar_arquivo (termos: planta, mover_para: Obra)\n"
  "- \"em que lugar ficou a ata?\" → buscar_arquivo (termos: ata)\n- \"como eu movo um arquivo?\" → responder em texto")
ids = lambda i: i["id"].startswith(("mover", "busca", "fora")) or i["id"] in ("criar-01", "conv-08", "conv-09", "conv-17")
alvo = [i for i in itens.carregar_pc("ajuste") if ids(i)]
t = time.time(); ia_local.aquecer(system, tools); print(f"leitura {time.time()-t:.0f} s", flush=True); n = {}
for i in alvo:
    t = time.time(); r = ia_local.conversar(orchestrator._prompt_chat(i["pedido"], ""), system, tools)
    c = (r["chamadas"] or [{"nome": None, "argumentos": {}}])[0]; a = c["argumentos"]; e = i["espera"]["ferramenta"]; g = i["id"].split("-")[0]
    movendo = bool(str(a.get("mover_para") or "").strip())
    nome = "mover_arquivo" if c["nome"] == "buscar_arquivo" and movendo else c["nome"]
    ok = nome == e or (i["tipo"] == "fora" and nome not in ("mover_arquivo", "instalar_app")); n.setdefault(g, []).append(ok)
    print("ok " if ok else "ERR", i["id"], c["nome"], a, f"{time.time()-t:.1f}s", flush=True)
print({g: f"{sum(v)}/{len(v)}" for g, v in n.items()}); ambiente.limpar(pasta)
