import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user
from app.core.database import get_db
from app.models import Approval
from app.schemas.phase1 import ApprovalEdit, ApprovalOut, ApproveRequest, DecisionOut
from app.services import approvals as svc

router = APIRouter(prefix="/approvals", tags=["approvals"])


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.ApprovalNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "Approval not found")
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get("", response_model=list[ApprovalOut])
async def list_approvals(
    state: Literal["proposed", "decided", "all"] = Query("proposed", alias="status"),
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ApprovalOut]:
    q = select(Approval).where(Approval.owner_user_id == current.user.id)
    if state == "proposed":
        q = q.where(Approval.status == "proposed")
    elif state == "decided":
        q = q.where(Approval.status != "proposed")
    rows = (await db.scalars(q.order_by(Approval.created_at.desc()).limit(100))).all()
    return [ApprovalOut.model_validate(a) for a in rows]


@router.post("/{approval_id}/approve", response_model=DecisionOut)
async def approve(
    approval_id: uuid.UUID,
    body: ApproveRequest,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        approval, execution = await svc.approve(db, current.user.id, approval_id,
                                                body.payload_hash)
    except (svc.ApprovalError, svc.ApprovalNotFound) as exc:
        raise _http(exc) from exc
    return DecisionOut(approval=ApprovalOut.model_validate(approval),
                       execution_status=execution.status, result=execution.result)


@router.post("/{approval_id}/reject", response_model=DecisionOut)
async def reject(
    approval_id: uuid.UUID,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        approval = await svc.reject(db, current.user.id, approval_id)
    except (svc.ApprovalError, svc.ApprovalNotFound) as exc:
        raise _http(exc) from exc
    return DecisionOut(approval=ApprovalOut.model_validate(approval))


@router.patch("/{approval_id}", response_model=ApprovalOut)
async def edit(
    approval_id: uuid.UUID,
    body: ApprovalEdit,
    current: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApprovalOut:
    try:
        approval = await svc.edit(db, current.user.id, approval_id, body.payload)
    except (svc.ApprovalError, svc.ApprovalNotFound) as exc:
        raise _http(exc) from exc
    return ApprovalOut.model_validate(approval)
