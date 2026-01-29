from pydantic import BaseModel
from typing import Optional, Dict, Any


class ChatRequest(BaseModel):
    message: str
    profile: Optional[Dict[str, Any]] = None
    conversation_id: Optional[str] = None


class ChatResponse(BaseModel):
    response: str
    conversation_id: Optional[str] = None


class ChatMessage(BaseModel):
    role: str
    content: str
    timestamp: Optional[str] = None

class ChatHistoryResponse(BaseModel):
    messages: list[ChatMessage]

class Thread(BaseModel):
    conversation_id: str
    user_id: str
    title: Optional[str] = None
    last_updated: Optional[str] = None

class ThreadListResponse(BaseModel):
    threads: list[Thread]
