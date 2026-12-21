import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import gfmodules.logging as gflog

from app.db.db import Database
from app.db.models.base import CommonColumns
from app.db.models.organization import OrganizationEntity
from app.db.repository.organization import OrganizationRepository
from app.db.repository.referral import ReferralRepository
from app.exceptions import RecordNotFoundError
from app.logging.audit import certificate_fields, client_fields, organization_fields, source_fields
from app.logging.events import Log
from app.models.certificates import Certificate
from app.models.client import Client
from app.models.organization import Organization, SoftDeleted
from app.models.source import Source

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
        try:
            with self.db.get_db_session(commit=True) as session:
                org = session.get_repository(OrganizationRepository).find_one(organization_id, include_deleted=True)
                if org is None:
                    raise RecordNotFoundError(organization_id)
                deleted = self._soft_delete_with_members(org, datetime.now(UTC))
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

        self._log_soft_deleted(deleted)
        gflog.emit(logger, Log.REFERRALS_DELETED, "Referrals deleted", fields={"referral_count": count})
        return count

    @classmethod
    def _soft_delete_with_members(cls, org: OrganizationEntity, at: datetime) -> SoftDeleted:
        clients = cls._mark_deleted(org.clients, at)
        for client in clients:
            client.scopes = []
        certificates = cls._mark_deleted(org.certificates, at)
        sources = cls._mark_deleted(org.sources, at)
        newly_deleted_organization = None
        if org.deleted_at is None:
            org.deleted_at = at
            newly_deleted_organization = Organization.from_entity(org)
        return SoftDeleted(
            newly_deleted_organization=newly_deleted_organization,
            clients=[Client.from_entity(c) for c in clients],
            certificates=[Certificate.from_entity(c) for c in certificates],
            sources=[Source.from_entity(s) for s in sources],
        )

    @staticmethod
    def _mark_deleted[E: CommonColumns](entities: Sequence[E], at: datetime) -> list[E]:
        active = [entity for entity in entities if entity.deleted_at is None]
        for entity in active:
            entity.deleted_at = at
        return active

    @staticmethod
    def _log_soft_deleted(deleted: SoftDeleted) -> None:
        if (organization := deleted.newly_deleted_organization) is not None:
            fields = organization_fields(organization.external_id, organization.scopes)
            gflog.emit(logger, Log.ORGANIZATION_DELETED, "Organization deleted", fields=fields)
        for certificate in deleted.certificates:
            gflog.emit(logger, Log.CERTIFICATE_DELETED, "Certificate deleted", fields=certificate_fields(certificate))
        for source in deleted.sources:
            gflog.emit(logger, Log.SOURCE_DELETED, "Source deleted", fields=source_fields(source))
        for client in deleted.clients:
            gflog.emit(logger, Log.CLIENT_DELETED, "Client deleted", fields=client_fields(client))
