from uuid import UUID

from sqlalchemy import delete, func, select

from app.db.models.referral import referrals
from app.db.repository.base import RepositoryBase


class ReferralRepository(RepositoryBase):
    def count(self, organization_id: UUID) -> int:
        stmt = select(func.count()).select_from(referrals).where(referrals.c.organization_id == organization_id)
        return int(self.db_session.execute(stmt).scalar_one())

    def delete_all(self, organization_id: UUID) -> int:
        result = self.db_session.delete_stmt(delete(referrals).where(referrals.c.organization_id == organization_id))
        return int(result.rowcount)  # type: ignore[attr-defined]
