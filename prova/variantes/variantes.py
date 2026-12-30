"""Experimento de 30/12/2026 (ver o fim do plano das ações do PC). Precisa do Ollama; nada é movido de verdade."""
import os, sys, tempfile, time, copy
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from prova import ambiente, itens
pasta = ambiente.isolar_banco(); ambiente.preparar(); ambiente.preparar_pc(pasta)
from app import ia_local, orchestrator
base, tools = orchestrator.system_chat(), orchestrator.ferramentas_do_chat()
alvo = [i for i in itens.carregar_pc("ajuste") if i["id"].startswith("mover") or i["id"] in ("busca-07", "busca-11", "busca-01", "criar-01", "conv-08", "conv-19")]
exemplos = base + ("\nExemplos de escolha:\n- \"põe a ata na pasta Reuniões\" → mover_arquivo (arquivo: ata, destino: Reuniões)\n"
  "- \"cria a pasta Obra e põe a planta nela\" → mover_arquivo (arquivo: planta, destino: Obra, criar_destino: true)\n"
  "- \"em que lugar ficou a ata?\" → buscar_arquivo (termos: ata)\n- \"como eu movo um arquivo?\" → responder em texto")
dica = "\n\n(Se a mensagem diz um arquivo e a pasta onde ele deve ficar, chame mover_arquivo.)"
for nome, system, sufixo in (("dica na mensagem", base, dica), ("exemplos no system", exemplos, "")):
    t = time.time(); ia_local.aquecer(system, tools); print(f"== {nome} (leitura {time.time()-t:.0f} s)", flush=True); certos = 0
    for i in alvo:
        t = time.time(); r = ia_local.conversar(orchestrator._prompt_chat(i["pedido"], "") + sufixo, system, tools)
        c = (r["chamadas"] or [{"nome": None, "argumentos": {}}])[0]; ok = c["nome"] == i["espera"]["ferramenta"]; certos += ok
        print("ok " if ok else "ERR", i["id"], c["nome"], c["argumentos"], f"{time.time()-t:.1f}s", flush=True)
    print(f"{certos}/{len(alvo)}", flush=True)
ambiente.limpar(pasta)
