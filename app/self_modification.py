"""
Auto-modificação de código (camada 5 - a mais sensível).

Diferente das camadas anteriores (memória, feedback, autocrítica,
estratégia), que só ajustam DADOS e CONFIGURAÇÕES, esta camada toca no
próprio código-fonte do Zane. Por isso ela segue um fluxo
estruturalmente diferente das outras: NUNCA aplica uma mudança sozinha.

Fluxo obrigatório, sem exceção:
  1. PROPOR  - o Zane (via IA externa) ou você mesmo sugere uma nova versão
              de um arquivo específico, com uma descrição do motivo.
  2. TESTAR  - a mudança é aplicada apenas numa CÓPIA isolada do projeto
              (sandbox), nunca no código que está rodando. Roda checagem
              de sintaxe de todo o pacote nessa cópia.
  3. APROVAR - mesmo se o teste passar, a mudança só chega ao código real
              depois de uma chamada explícita e humana a approve_change().
              Não existe nenhum caminho automático que pule essa etapa -
              nenhuma outra camada do Zane (feedback, estratégia, etc.)
              tem permissão para chamar approve_change().
  4. APLICAR - só então o arquivo real é sobrescrito, com backup automático
              do conteúdo anterior, pronto para reverter se precisar.

Isso é proposital: ajustar configurações e memórias é reversível e de
baixo risco; reescrever código é o tipo de mudança que pode quebrar o
sistema ou introduzir comportamento indesejado - exige um humano no
circuito antes de qualquer coisa entrar em produção.
"""
import os
import shutil
import subprocess
import sys
import difflib
from app.database import get_connection
from app.relogio import agora_utc


class RequerClaude(Exception):
    """Gerar código exige o Claude: um modelo local pequeno gera código ruim."""

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .../zane
BACKUP_DIR = os.path.join(PROJECT_ROOT, "data", "code_backups")
SANDBOX_DIR = os.path.join(PROJECT_ROOT, "data", "sandbox_test")

# Apenas arquivos dentro de app/ podem ser propostos para alteração.
# Evita que o Zane sequer proponha mudanças em configs sensíveis, infra, etc.
DIRETORIO_PERMITIDO = "app"


def init_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS code_changes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT NOT NULL,
                description TEXT,
                diff TEXT,
                new_content TEXT NOT NULL,
                status TEXT NOT NULL,   -- pending | tested_ok | tested_fail | applied | rejected | reverted
                test_output TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT,
                applied_at TEXT
            )
        """)
        conn.commit()

        # Migração leve: adiciona colunas novas se a tabela já existia sem
        # elas (ex: instâncias que já tinham o Zane instalado antes desta
        # versão). SQLite não tem "ADD COLUMN IF NOT EXISTS", então checamos
        # manualmente.
        colunas_existentes = {row["name"] for row in conn.execute("PRAGMA table_info(code_changes)").fetchall()}
        for coluna, definicao in [("backup_path", "TEXT"), ("reverted_at", "TEXT")]:
            if coluna not in colunas_existentes:
                conn.execute(f"ALTER TABLE code_changes ADD COLUMN {coluna} {definicao}")
        conn.commit()


def _diff(file_path: str, atual: str, proposto: str) -> str:
    return "\n".join(difflib.unified_diff(
        atual.splitlines(), proposto.splitlines(),
        fromfile=f"atual/{file_path}", tofile=f"proposto/{file_path}", lineterm=""
    ))


def _mudou_desde_a_proposta(change: dict, abs_path: str) -> bool:
    """A proposta guarda o arquivo inteiro. Se o original mudou depois dela
    (ex.: atualização do Zane), aplicá-la desfaria essas outras mudanças."""
    if not os.path.isfile(abs_path):
        return True
    with open(abs_path, "r", encoding="utf-8") as f:
        return _diff(change["file_path"], f.read(), change["new_content"]) != change["diff"]


def propose_change(file_path: str, new_content: str, description: str = "") -> dict:
    """
    Registra uma proposta de mudança e já testa em sandbox isolado.
    NUNCA toca no código real - apenas grava a proposta e o resultado do teste.
    """
    init_table()
    abs_path = _resolve_path(file_path)
    if not os.path.isfile(abs_path):
        return {"status": "erro", "motivo": f"arquivo não encontrado: {file_path}"}

    with open(abs_path, "r", encoding="utf-8") as f:
        old_content = f.read()

    diff = _diff(file_path, old_content, new_content)

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO code_changes (file_path, description, diff, new_content, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (file_path, description, diff, new_content, agora_utc().isoformat()),
        )
        change_id = cursor.lastrowid
        conn.commit()

    test_result = _test_in_sandbox(file_path, new_content)
    novo_status = "tested_ok" if test_result["sucesso"] else "tested_fail"

    with get_connection() as conn:
        conn.execute(
            "UPDATE code_changes SET status = ?, test_output = ? WHERE id = ?",
            (novo_status, test_result["saida"], change_id),
        )
        conn.commit()

    return {
        "change_id": change_id,
        "status": novo_status,
        "diff": diff,
        "test_output": test_result["saida"],
        "proximo_passo": (
            "Sintaxe válida em sandbox. Revise o diff e chame approve_change() "
            "para aplicar de fato - ou reject_change() para descartar."
            if test_result["sucesso"]
            else "Os testes em sandbox falharam. Corrija e proponha novamente; "
            "não é possível aprovar uma mudança com status 'tested_fail'."
        ),
    }


def generate_change_proposal(file_path: str, instruction: str) -> dict:
    """
    Pede para a IA externa redigir uma nova versão do arquivo, a partir de
    uma instrução em linguagem natural (ex: "deixe o limite máximo do
    limiar_memoria configurável via variável de ambiente"). A proposta
    gerada passa pelo MESMO pipeline de teste - o Zane não aplica isso
    direto, só porque "ele mesmo" sugeriu.
    """
    from app import motor_ia

    if motor_ia.motor_atual() != "claude":
        raise RequerClaude()

    abs_path = _resolve_path(file_path)
    with open(abs_path, "r", encoding="utf-8") as f:
        current_content = f.read()

    system = (
        "Você está ajudando a melhorar um arquivo Python de um projeto chamado Zane. "
        "Responda SOMENTE com o conteúdo completo e final do arquivo Python revisado - "
        "sem comentários sobre o processo, sem explicações, sem blocos de markdown (```)."
    )
    prompt = (
        f"Arquivo atual ({file_path}):\n\n{current_content}\n\n"
        f"Instrução de melhoria solicitada: {instruction}\n\n"
        "Gere o conteúdo COMPLETO do arquivo já com essa melhoria aplicada, "
        "mantendo o restante do arquivo intacto."
    )
    new_content = motor_ia.perguntar(prompt, system=system)
    return propose_change(file_path, new_content, description=f"Gerado por IA a partir da instrução: {instruction}")


def list_pending_changes() -> list[dict]:
    init_table()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, file_path, description, status, created_at FROM code_changes "
            "WHERE status IN ('pending', 'tested_ok', 'tested_fail') ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_change(change_id: int) -> dict | None:
    init_table()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM code_changes WHERE id = ?", (change_id,)).fetchone()
        return dict(row) if row else None


def approve_change(change_id: int, approved_by: str) -> dict:
    """
    Único caminho que leva uma mudança até o código real.
    Exige um identificador de quem aprovou - nunca é chamado automaticamente
    por nenhuma outra parte do Zane.
    """
    init_table()
    change = get_change(change_id)
    if not change:
        return {"status": "erro", "motivo": "mudança não encontrada"}

    if change["status"] != "tested_ok":
        return {
            "status": "erro",
            "motivo": f"mudança está em estado '{change['status']}'. Só é possível aprovar mudanças com status 'tested_ok'.",
        }

    if not approved_by or not approved_by.strip():
        return {"status": "erro", "motivo": "approved_by é obrigatório - identifique quem está aprovando."}

    abs_path = _resolve_path(change["file_path"])
    if _mudou_desde_a_proposta(change, abs_path):
        return {
            "status": "erro",
            "motivo": f"'{change['file_path']}' mudou depois desta proposta (ex.: o Zane foi atualizado). "
            "Aplicá-la desfaria essas mudanças: rejeite-a e proponha de novo.",
        }

    os.makedirs(BACKUP_DIR, exist_ok=True)
    timestamp = agora_utc().strftime("%Y%m%d%H%M%S")
    backup_path = os.path.join(BACKUP_DIR, f"{timestamp}_{change_id}_{os.path.basename(change['file_path'])}.bak")
    shutil.copy2(abs_path, backup_path)

    with open(abs_path, "w", encoding="utf-8") as f:
        f.write(change["new_content"])

    with get_connection() as conn:
        now = agora_utc().isoformat()
        conn.execute(
            "UPDATE code_changes SET status = 'applied', decided_at = ?, applied_at = ?, backup_path = ? WHERE id = ?",
            (now, now, backup_path, change_id),
        )
        conn.commit()

    return {
        "status": "applied",
        "change_id": change_id,
        "file_path": change["file_path"],
        "backup": backup_path,
        "aprovado_por": approved_by,
        "aviso": "Reinicie o servidor do Zane (uvicorn) para a mudança entrar em vigor.",
    }


def reject_change(change_id: int, motivo: str = "") -> dict:
    init_table()
    with get_connection() as conn:
        conn.execute(
            "UPDATE code_changes SET status = 'rejected', decided_at = ? WHERE id = ?",
            (agora_utc().isoformat(), change_id),
        )
        conn.commit()
    return {"status": "rejected", "change_id": change_id, "motivo": motivo}


def list_applied_changes(limit: int = 20) -> list[dict]:
    """Lista mudanças já aplicadas (e revertidas), para saber o que é revertível."""
    init_table()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, file_path, description, status, applied_at, reverted_at
            FROM code_changes WHERE status IN ('applied', 'reverted')
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_latest_applied_change(file_path: str = None) -> dict | None:
    init_table()
    with get_connection() as conn:
        if file_path:
            row = conn.execute(
                "SELECT * FROM code_changes WHERE status = 'applied' AND file_path = ? ORDER BY id DESC LIMIT 1",
                (file_path,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM code_changes WHERE status = 'applied' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None


def revert_change(change_id: int, revertido_por: str) -> dict:
    """
    Restaura o arquivo para o estado anterior a uma mudança aplicada,
    usando o backup salvo automaticamente no momento da aprovação - sem
    precisar localizar o arquivo manualmente em data/code_backups/.

    Só é permitido reverter a mudança mais RECENTE aplicada naquele
    arquivo - reverter uma mudança mais antiga poderia sobrescrever um
    estado mais novo e legítimo sem aviso. Exige identificar quem está
    revertendo, pelo mesmo motivo que approve_change exige approved_by.
    """
    init_table()
    if not revertido_por or not revertido_por.strip():
        return {"status": "erro", "motivo": "revertido_por é obrigatório - identifique quem está revertendo."}

    change = get_change(change_id)
    if not change:
        return {"status": "erro", "motivo": "mudança não encontrada"}

    if change["status"] != "applied":
        return {
            "status": "erro",
            "motivo": f"só é possível reverter mudanças com status 'applied' (esta está '{change['status']}').",
        }

    if not change.get("backup_path") or not os.path.isfile(change["backup_path"]):
        return {
            "status": "erro",
            "motivo": "o backup desta mudança não foi encontrado em disco - não é possível reverter automaticamente.",
        }

    mais_recente = get_latest_applied_change(change["file_path"])
    if mais_recente and mais_recente["id"] != change_id:
        return {
            "status": "erro",
            "motivo": (
                f"esta não é a mudança mais recente aplicada em '{change['file_path']}' "
                f"(a mais recente é a #{mais_recente['id']}). Reverta a #{mais_recente['id']} primeiro, "
                f"ou chame revert_last_change() para reverter sempre a mais recente automaticamente."
            ),
        }

    abs_path = _resolve_path(change["file_path"])

    # Backup de segurança do estado atual (possivelmente quebrado) antes de
    # sobrescrevê-lo - assim a própria reversão também pode ser desfeita.
    os.makedirs(BACKUP_DIR, exist_ok=True)
    timestamp = agora_utc().strftime("%Y%m%d%H%M%S")
    backup_pre_revert = os.path.join(
        BACKUP_DIR, f"{timestamp}_prerevert_{change_id}_{os.path.basename(change['file_path'])}.bak"
    )
    shutil.copy2(abs_path, backup_pre_revert)

    shutil.copy2(change["backup_path"], abs_path)

    with get_connection() as conn:
        conn.execute(
            "UPDATE code_changes SET status = 'reverted', reverted_at = ? WHERE id = ?",
            (agora_utc().isoformat(), change_id),
        )
        conn.commit()

    return {
        "status": "reverted",
        "change_id": change_id,
        "file_path": change["file_path"],
        "restaurado_de": change["backup_path"],
        "backup_do_estado_anterior_a_reversao": backup_pre_revert,
        "revertido_por": revertido_por,
        "aviso": "Reinicie o servidor do Zane (uvicorn) para a reversão entrar em vigor.",
    }


def revert_last_change(revertido_por: str, file_path: str = None) -> dict:
    """
    Atalho de um comando só: reverte a mudança mais recentemente aplicada
    (em todo o projeto, ou só num arquivo específico se file_path for dado).
    """
    ultimo = get_latest_applied_change(file_path)
    if not ultimo:
        motivo = "nenhuma mudança aplicada encontrada" + (f" em '{file_path}'" if file_path else "")
        return {"status": "erro", "motivo": motivo}
    return revert_change(ultimo["id"], revertido_por)


def _resolve_path(file_path: str) -> str:
    """Impede caminhos fora da pasta app/ do projeto (sem path traversal)."""
    normalizado = os.path.normpath(file_path)
    if normalizado.startswith("..") or os.path.isabs(normalizado):
        raise ValueError("Caminho inválido.")
    if not normalizado.startswith(DIRETORIO_PERMITIDO + os.sep) and normalizado != DIRETORIO_PERMITIDO:
        raise ValueError(f"Só é permitido propor mudanças dentro de '{DIRETORIO_PERMITIDO}/'.")

    abs_path = os.path.abspath(os.path.join(PROJECT_ROOT, normalizado))
    if not abs_path.startswith(PROJECT_ROOT):
        raise ValueError("Caminho fora do projeto não é permitido.")
    return abs_path


def _test_in_sandbox(file_path: str, new_content: str) -> dict:
    """Copia o projeto inteiro para uma pasta temporária e testa a mudança lá - nunca no código real."""
    if os.path.exists(SANDBOX_DIR):
        shutil.rmtree(SANDBOX_DIR)
    shutil.copytree(
        PROJECT_ROOT, SANDBOX_DIR,
        ignore=shutil.ignore_patterns("data", "backups", "app.novo", "__pycache__", "*.pyc", ".env", "venv"),
    )

    sandbox_file = os.path.join(SANDBOX_DIR, file_path)
    os.makedirs(os.path.dirname(sandbox_file), exist_ok=True)
    with open(sandbox_file, "w", encoding="utf-8") as f:
        f.write(new_content)

    arquivos_py = _listar_arquivos_py(SANDBOX_DIR)
    resultado = subprocess.run(
        [sys.executable, "-m", "py_compile"] + arquivos_py,
        capture_output=True, text=True,
    )

    shutil.rmtree(SANDBOX_DIR, ignore_errors=True)

    if resultado.returncode != 0:
        return {"sucesso": False, "saida": resultado.stderr}

    return {
        "sucesso": True,
        "saida": "Sintaxe válida em ambiente isolado. Isso NÃO substitui testes funcionais - "
        "revise o diff manualmente antes de aprovar.",
    }


def _listar_arquivos_py(base_dir: str) -> list[str]:
    arquivos = []
    for root, _, files in os.walk(base_dir):
        for f in files:
            if f.endswith(".py"):
                arquivos.append(os.path.join(root, f))
    return arquivos
