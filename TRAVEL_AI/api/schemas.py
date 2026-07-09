"""api/schemas.py - FastAPI request schemas."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel


class MessageItem(BaseModel):
    role: str
    content: str


class TravelRequest(BaseModel):
    user_query: Optional[str] = None
    messages: Optional[List[MessageItem]] = None