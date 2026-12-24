from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.container import get_organization_referral_service
from app.logging.context import organization_in_context
from app.models.referral import ReferralCount
from app.services.organization_referrals import OrganizationReferralService

router = APIRouter(
    prefix="/organizations/{organization_id}",
    dependencies=[Depends(organization_in_context)],
    tags=["Organization Referrals"],
)


@router.get("/referrals-count", response_model=ReferralCount)
def count(
    organization_id: UUID,
    service: Annotated[OrganizationReferralService, Depends(get_organization_referral_service)],
) -> Any:
    return ReferralCount(count=service.count(organization_id))


@router.delete("/referrals", response_model=ReferralCount)
def delete_all(
    organization_id: UUID,
    service: Annotated[OrganizationReferralService, Depends(get_organization_referral_service)],
) -> Any:
    return ReferralCount(count=service.delete_all(organization_id))
