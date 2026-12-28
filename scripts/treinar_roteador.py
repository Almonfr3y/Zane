"""
Treina o roteador do Zane (Qwen3-0.6B + LoRA) neste computador, sem GPU.

Precisa do ambiente de treino, separado do Zane (torch, transformers, peft):
veja docs/treino.md. Os dados vêm de scripts/gerar_treino.py.

    python scripts/treinar_roteador.py --base modelos/Qwen3-0.6B --dados roteador.jsonl \\
        --saida modelos/roteador --minutos 30

Para quando acaba o tempo e grava o modelo já juntado (base + LoRA). Pausa
quando o processador passa de 80 °C por mais de 1 minuto, como a prova.
"""
import argparse
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import torch  # noqa: E402
from peft import LoraConfig, get_peft_model  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

from prova.temperatura import Monitor  # noqa: E402

IGNORAR = -100


def montar(tok, item: dict) -> tuple[list[int], list[int]]:
    """(tokens, alvos): só a resposta entra na conta do erro."""
    inicio = tok.apply_chat_template([{"role": "system", "content": item["system"]}, {"role": "user", "content": item["pedido"]}],
                                     tokenize=False, add_generation_prompt=True, enable_thinking=False)
    antes = tok(inicio, add_special_tokens=False)["input_ids"]
    depois = tok(item["resposta"] + "<|im_end|>", add_special_tokens=False)["input_ids"]
    return antes + depois, [IGNORAR] * len(antes) + depois


def lote(exemplos: list, vazio: int) -> dict:
    maior = max(len(x) for x, _ in exemplos)
    return {"input_ids": torch.tensor([x + [vazio] * (maior - len(x)) for x, _ in exemplos]),
            "attention_mask": torch.tensor([[1] * len(x) + [0] * (maior - len(x)) for x, _ in exemplos]),
            "labels": torch.tensor([y + [IGNORAR] * (maior - len(y)) for _, y in exemplos])}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", required=True)
    p.add_argument("--dados", required=True)
    p.add_argument("--saida", required=True)
    p.add_argument("--minutos", type=float, default=30)
    p.add_argument("--lote", type=int, default=8)
    p.add_argument("--taxa", type=float, default=3e-4)
    p.add_argument("--passos", type=int, default=0, help="para depois de N passos (teste rápido)")
    p.add_argument("--threads", type=int, default=6)
    args = p.parse_args()

    torch.manual_seed(7)
    torch.set_num_threads(args.threads)
    tok = AutoTokenizer.from_pretrained(args.base)
    modelo = AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.float32)
    modelo.config.use_cache = False
    modelo = get_peft_model(modelo, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.0, task_type="CAUSAL_LM",
                                               target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    with open(args.dados, encoding="utf-8") as f:
        dados = [montar(tok, json.loads(linha)) for linha in f]
    random.Random(7).shuffle(dados)
    print(f"{len(dados)} exemplos, até {max(len(x) for x, _ in dados)} tokens", flush=True)

    treinaveis = [q for q in modelo.parameters() if q.requires_grad]
    otimizador = torch.optim.AdamW(treinaveis, lr=args.taxa, weight_decay=0.01)
    limite_s, passo, pausa = args.minutos * 60, 0, 0.0
    monitor = Monitor()
    monitor.iniciar()
    comeco = time.monotonic()
    modelo.train()
    try:
        while True:
            feito = (time.monotonic() - comeco) / limite_s
            if feito >= 1 or (args.passos and passo >= args.passos):
                break
            pausa += monitor.esperar()
            # Aquecimento curto e queda em cosseno, medidos pelo tempo que falta.
            taxa = args.taxa * min(1, (passo + 1) / 10) * (0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * feito)))
            for grupo in otimizador.param_groups:
                grupo["lr"] = taxa
            inicio = passo * args.lote % len(dados)
            erro = modelo(**lote(dados[inicio:inicio + args.lote], tok.pad_token_id)).loss
            erro.backward()
            torch.nn.utils.clip_grad_norm_(treinaveis, 1.0)
            otimizador.step()
            otimizador.zero_grad(set_to_none=True)
            passo += 1
            if passo <= 3 or passo % 10 == 0:
                print(f"passo {passo}  erro {erro.item():.4f}  {(time.monotonic() - comeco) / 60:.1f} min  "
                      f"pausas {pausa / 60:.1f} min", flush=True)
    finally:
        monitor.parar()
    print(f"{passo} passos, {passo * args.lote} exemplos vistos", flush=True)
    junto = modelo.merge_and_unload()
    junto.config.use_cache = True
    junto.to(torch.bfloat16).save_pretrained(args.saida, safe_serialization=True)
    tok.save_pretrained(args.saida)
    print(f"Modelo gravado em {args.saida}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
