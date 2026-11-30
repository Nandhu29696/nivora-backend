"""The contract every specialist agent implements (plan §3.3).

Agents never call each other. The supervisor routes work to them and passes results on.
Any action that changes something outside Personal AI Agent is returned as a ProposedAction and goes
through the approval engine; agents never execute L2/L3 actions themselves.
"""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class AgentContext:
    """What an agent may touch for one run: the database, always scoped to this user."""

    db: AsyncSession
    user_id: uuid.UUID


class AutonomyLevel(StrEnum):
    L0_READ = "L0"
    L1_DRAFT = "L1"
    L2_ACT = "L2"
    L3_COMMIT = "L3"


class AgentRequest(BaseModel):
    user_id: uuid.UUID
    intent: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ProposedAction(BaseModel):
    action_type: str
    level: AutonomyLevel
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentResult(BaseModel):
    agent: str
    status: Literal["ok", "not_implemented", "error"]
    summary: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)


class AgentInfo(BaseModel):
    name: str
    title: str
    description: str
    phase: int
    capabilities: list[str]
    required_permissions: list[str]
    max_autonomy: AutonomyLevel


class BaseAgent(ABC):
    name: ClassVar[str]
    title: ClassVar[str]
    description: ClassVar[str]
    phase: ClassVar[int]
    capabilities: ClassVar[list[str]]
    required_permissions: ClassVar[list[str]] = []
    max_autonomy: ClassVar[AutonomyLevel] = AutonomyLevel.L1_DRAFT

    @abstractmethod
    async def execute(self, request: AgentRequest, ctx: AgentContext) -> AgentResult: ...

    async def health_check(self) -> bool:
        return True

    @classmethod
    def info(cls) -> AgentInfo:
        return AgentInfo(
            name=cls.name,
            title=cls.title,
            description=cls.description,
            phase=cls.phase,
            capabilities=cls.capabilities,
            required_permissions=cls.required_permissions,
            max_autonomy=cls.max_autonomy,
        )

    def not_implemented(self) -> AgentResult:
        return AgentResult(
            agent=self.name,
            status="not_implemented",
            summary=f"{self.title} is planned for phase {self.phase}.",
        )
