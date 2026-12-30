from pydantic import BaseModel, Field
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
    # Proposta esperando confirmação: {"id", "tipo", "descricao", "expira_em"} e,
    # quando tipo = "enviar_email", "email": {"para", "assunto", "corpo"}.
    acao_pendente: Optional[dict] = None
    # Wikipédia usada na resposta: {"titulo", "url", "tipo": "offline" | "online"}.
    fonte: Optional[dict] = None
    # Ações do PC: o movimento que o botão Desfazer desfaz, e a ação cuja instalação começou.
    desfazer: Optional[int] = None
    instalando: Optional[str] = None


class EmailEditado(BaseModel):
    """Texto que está no cartão do painel na hora do clique em Enviar."""
    para: str
    assunto: str
    corpo: str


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


class FatoNovo(BaseModel):
    texto: str = Field(min_length=1, max_length=1000)


class LembreteNovo(BaseModel):
    texto: str = Field(min_length=1, max_length=500)


class LembreteAdiar(BaseModel):
    minutos: int = Field(ge=1, le=60 * 24 * 30)


class CompromissoAvisado(BaseModel):
    id: str = Field(max_length=1100)
    inicio: str = Field(max_length=40)


class LembreteAvisado(BaseModel):
    quando: str = Field(max_length=40)  # o horário avisado: se a pessoa adiou nesse meio-tempo, não marca
