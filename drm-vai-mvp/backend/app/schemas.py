from typing import Literal
from pydantic import BaseModel, Field, field_validator


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message content cannot be blank.")
        return value


class ChatRequest(BaseModel):
    model: str = Field(min_length=3, max_length=120)
    messages: list[Message] = Field(min_length=1, max_length=40)


class ChatResponse(BaseModel):
    answer: str
    provider: str
    model: str


class ModelOption(BaseModel):
    value: str
    provider: str
    model: str
    label: str


class ModelsResponse(BaseModel):
    models: list[ModelOption]
