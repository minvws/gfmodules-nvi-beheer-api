import logging
from datetime import UTC, datetime
from uuid import UUID

import gfmodules.logging as gflog

from app.db.db import Database
from app.db.models.organization import OrganizationEntity
from app.db.repository.organization import OrganizationRepository
from app.db.repository.referral import ReferralRepository
from app.exceptions import RecordNotFoundError
from app.logging.audit import certificate_fields, client_fields, organization_fields, source_fields
from app.logging.events import Log
from app.models.organization import Organization

logger = logging.getLogger(__name__)


class OrganizationReferralService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def count(self, organization_id: UUID) -> int:
        with self.db.get_db_session() as session:
            organizations = session.get_repository(OrganizationRepository)
            if not organizations.exists(organization_id, include_deleted=True):
                raise RecordNotFoundError(organization_id)
            count = session.get_repository(ReferralRepository).count(organization_id)

        gflog.emit(logger, Log.REFERRALS_COUNTED, "Referrals counted", fields={"referral_count": count})
        return count

    def delete_all(self, organization_id: UUID) -> int:
        deleted_at = datetime.now(UTC)
        try:
            with self.db.get_db_session(commit=True) as session:
                org = session.get_repository(OrganizationRepository).find_one(organization_id, include_deleted=True)
                if org is None:
                    raise RecordNotFoundError(organization_id)
                deleted = self._soft_delete_with_members(org, deleted_at)
                count = session.get_repository(ReferralRepository).delete_all(organization_id)
        except RecordNotFoundError:
            raise
        except Exception as e:
            gflog.emit(
                logger,
                Log.REFERRALS_DELETE_FAILED,
                "Deleting the referrals failed",
                fields={"error_reason": type(e).__name__},
            )
            raise

        self._log_soft_deleted(deleted, deleted_at)
        gflog.emit(logger, Log.REFERRALS_DELETED, "Referrals deleted", fields={"referral_count": count})
        return count

    @staticmethod
    def _soft_delete_with_members(org: OrganizationEntity, at: datetime) -> Organization:
        for entity in [org, *org.clients, *org.certificates, *org.sources]:
            if entity.deleted_at is None:
                entity.deleted_at = at
        deleted = Organization.from_entity(org)
        for client in org.clients:
            client.scopes = []
            client.certificates = []
            client.sources = []
        return deleted

    @staticmethod
    def _log_soft_deleted(org: Organization, at: datetime) -> None:
        if org.deleted_at == at:
            fields = organization_fields(org.external_id, org.scopes)
            gflog.emit(logger, Log.ORGANIZATION_DELETED, "Organization deleted", fields=fields)
        for certificate in org.certificates or []:
            if certificate.deleted_at == at:
                gflog.emit(
                    logger, Log.CERTIFICATE_DELETED, "Certificate deleted", fields=certificate_fields(certificate)
                )
        for source in org.sources or []:
            if source.deleted_at == at:
                gflog.emit(logger, Log.SOURCE_DELETED, "Source deleted", fields=source_fields(source))
        for client in org.clients or []:
            if client.deleted_at == at:
                gflog.emit(logger, Log.CLIENT_DELETED, "Client deleted", fields=client_fields(client))
