from typing import Literal
from pydantic import BaseModel, Field


class Attachment(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    mime_type: str = Field(..., min_length=1, max_length=120)
    content_base64: str = Field(..., min_length=1)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field("", max_length=30000)


class ChatRequest(BaseModel):
    model: str = Field(..., min_length=1)
    messages: list[ChatMessage] = Field(..., min_length=1)
    attachments: list[Attachment] = Field(default_factory=list)
    mode: Literal["full", "quick", "notes_pdf", "paper", "youtube"] = "full"


class ChatResponse(BaseModel):
    answer: str
    provider: str
    model: str

class ModelOption(BaseModel):
    value: str
    provider: str
    model: str
    label: str


class ModelResponse(BaseModel):
    models: list[ModelOption]
