"""Request bodies for the HTTP layer. Responses are built in core/response.py."""

from pydantic import BaseModel, Field


class PresignRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str
    size_bytes: int = Field(ge=1)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
