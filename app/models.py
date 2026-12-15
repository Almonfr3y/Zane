from pydantic import BaseModel
from typing import Optional


class CommandRequest(BaseModel):
    text: str
    conversation_id: Optional[str] = None


class CommandResponse(BaseModel):
    route: str
    source: Optional[str] = None
    response: str
    memory_hit: Optional[bool] = False
    revisado_por_autocritica: Optional[bool] = False
    command_id: int
    conversation_id: Optional[str] = None
    # Proposta de evento esperando confirmação: {"id", "descricao", "expira_em"}.
    acao_pendente: Optional[dict] = None


class FeedbackRequest(BaseModel):
    command_id: int
    rating: int  # 1 = bom, -1 = ruim, 0 = neutro


class ProposeChangeRequest(BaseModel):
    file_path: str
    new_content: str
    description: Optional[str] = ""


class GenerateChangeRequest(BaseModel):
    file_path: str
    instruction: str


class ApproveChangeRequest(BaseModel):
    change_id: int
    approved_by: str


class RejectChangeRequest(BaseModel):
    change_id: int
    motivo: Optional[str] = ""


class RevertChangeRequest(BaseModel):
    change_id: Optional[int] = None
    file_path: Optional[str] = None
    revertido_por: str


class ResearchResponse(BaseModel):
    resposta: Optional[str]
    confianca: Optional[str]
    fontes_concordam: Optional[bool]
    observacao: Optional[str]
    fontes: list


class ConversationClearRequest(BaseModel):
    conversation_id: str


class SettingUpdate(BaseModel):
    key: str
    value: str
