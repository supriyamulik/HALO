"""
HALO Case Copilot FastAPI Controller
====================================
Routes Case Workspace copilot chat requests through unified triage,
firm-scoped practice management, and honest RAG delegation.
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.auth.model import User
from app.auth.repository import get_session
from app.copilot.service import CaseCopilotService
from app.core.security import get_current_user

router = APIRouter(prefix="/copilot", tags=["copilot"])


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    matter_id: Optional[str] = None
    session_id: Optional[str] = None


class CopilotChatResponse(BaseModel):
    kind: str
    intent: Optional[str] = None
    answer: str
    badge: str
    confidence: Optional[str] = None
    is_authoritative: bool = False
    unverified_external: bool = False
    citations: List[str] = []
    saved_note: Optional[Dict[str, Any]] = None
    action_link: Optional[str] = None


@router.post("/chat", response_model=CopilotChatResponse)
def api_copilot_chat(
    req: CopilotChatRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Handles conversational greetings, practice tasks, and legal Q&A for Case Copilot."""
    return CaseCopilotService.process_message(
        session=session,
        current_user=current_user,
        message=req.message,
        matter_id=req.matter_id,
        session_id=req.session_id,
    )
