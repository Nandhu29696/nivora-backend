from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import AgentContext, AgentInfo
from app.agents.specialists import ALL_AGENTS
from app.agents.supervisor import Supervisor, SupervisorResponse
from app.api.deps import CurrentUser, get_current_user
from app.core.database import get_db

router = APIRouter(prefix="/agents", tags=["agents"])
_supervisor = Supervisor()


class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.get("", response_model=list[AgentInfo])
async def list_agents(_: CurrentUser = Depends(get_current_user)) -> list[AgentInfo]:
    return [cls.info() for cls in ALL_AGENTS]


@router.post("/ask", response_model=SupervisorResponse)
async def ask(
    body: AskRequest,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SupervisorResponse:
    return await _supervisor.run(AgentContext(db=db, user_id=current.user.id), body.text)
