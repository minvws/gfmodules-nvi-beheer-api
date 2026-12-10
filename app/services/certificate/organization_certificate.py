import logging
from datetime import UTC, datetime
from uuid import UUID

import gfmodules.logging as gflog
from sqlalchemy.exc import IntegrityError

from app.db.db import Database
from app.db.models.certificate import CertificateEntity
from app.db.repository.certificate import CertificateRepository
from app.db.repository.contexts.certificate_context import (
    CertificateClientQueryContext,
    CertificateQueryContext,
)
from app.db.repository.contexts.organization_context import (
    OrganizationCertificateQueryContext,
    OrganizationQueryContext,
)
from app.db.repository.organization import OrganizationRepository
from app.exceptions import (
    ConflictError,
    EntityHasActiveMembersError,
    RecordNotFoundError,
)
from app.logging.audit import certificate_fields
from app.logging.events import Log
from app.models.certificates import (
    Certificate,
    CertificateCreate,
    CertificateField,
    CertificateQueryParams,
    CertificateUpdateRequest,
)

logger = logging.getLogger(__name__)


class OrganizationCertificateService:
    def __init__(self, database: Database) -> None:
        self.db = database

    def get_one(self, id: UUID, organization_id: UUID) -> Certificate:
        with self.db.get_db_session() as session:
            org_repo = session.get_repository(OrganizationRepository)
            if not org_repo.exists(organization_id):
                raise RecordNotFoundError(organization_id)

            cert_repo = session.get_repository(CertificateRepository)
            cert = cert_repo.find_one(id, organization_id)
            if cert is None:
                raise RecordNotFoundError(id)

            return Certificate.from_entity(cert)

    def get_many(self, organization_id: UUID, params: CertificateQueryParams) -> list[Certificate]:
        with self.db.get_db_session() as session:
            org_repo = session.get_repository(OrganizationRepository)
            if not org_repo.exists(organization_id):
                raise RecordNotFoundError(organization_id)

            ctx = CertificateQueryContext(
                organization_id=organization_id, **params.model_dump(exclude={"include_deleted"})
            )
            cert_repo = session.get_repository(CertificateRepository)
            certs = cert_repo.find_many(ctx, params.include_deleted)

            return [Certificate.from_entity(c) for c in certs]

    def create_one(self, organization_id: UUID, dto: CertificateCreate) -> Certificate:
        with self.db.get_db_session(commit=True) as session:
            org_repo = session.get_repository(OrganizationRepository)
            ctx = OrganizationQueryContext(
                id=organization_id, certificate_ctx=OrganizationCertificateQueryContext.default()
            )

            org = org_repo.find(ctx)
            if org is None:
                raise RecordNotFoundError(organization_id)

            cert_exists = (
                any(dto.make_unique_key(org.id) == c.unique_key for c in org.certificates)
                if org.certificates
                else False
            )
            if cert_exists:
                raise self._certificate_conflict(dto)
            new_cert = CertificateEntity(**dto.model_dump())
            if org.certificates:
                org.certificates.append(new_cert)
            else:
                org.certificates = [new_cert]

            session.flush()
            certificate = Certificate.from_entity(new_cert)

        gflog.emit(
            logger,
            Log.CERTIFICATE_CREATED,
            "Certificate created",
            fields=certificate_fields(certificate),
        )
        return certificate

    def update_one(self, id: UUID, organization_id: UUID, dto: CertificateUpdateRequest) -> Certificate:
        with self.db.get_db_session(commit=True) as session:
            ctx = OrganizationQueryContext(
                id=organization_id, certificate_ctx=OrganizationCertificateQueryContext(id=id)
            )
            repo = session.get_repository(OrganizationRepository)
            org = repo.find(ctx)

            if org is None:
                raise RecordNotFoundError(organization_id)

            if not org.certificates:
                raise RecordNotFoundError(id)

            target = org.certificates[0]

            if target is None:
                raise RecordNotFoundError(id)

            if target.organization_identifier == dto.organization_identifier and target.domain == dto.domain:
                return Certificate.from_entity(target)

            if dto.make_unique_key(org.id) != target.unique_key:
                cert_repo = session.get_repository(CertificateRepository)
                duplicate_ctx = CertificateQueryContext(
                    organization_id=org.id, organization_identifier=dto.organization_identifier, domain=dto.domain
                )
                if cert_repo.find_many(duplicate_ctx):
                    raise self._certificate_conflict(dto)

            if target.organization_identifier != dto.organization_identifier:
                target.organization_identifier = dto.organization_identifier

            if target.domain != dto.domain:
                target.domain = dto.domain

            try:
                session.flush()
            except IntegrityError:
                raise self._certificate_conflict(dto)
            updated = Certificate.from_entity(target)

        gflog.emit(
            logger,
            Log.CERTIFICATE_UPDATED,
            "Certificate updated",
            fields=certificate_fields(updated),
        )
        return updated

    def delete_one(self, organization_id: UUID, id: UUID) -> Certificate:
        with self.db.get_db_session(commit=True) as session:
            org_repo = session.get_repository(OrganizationRepository)
            if not org_repo.exists(organization_id):
                raise RecordNotFoundError(organization_id)

            ctx = CertificateQueryContext(
                id=id, organization_id=organization_id, client_ctx=CertificateClientQueryContext.default()
            )
            cert_repo = session.get_repository(CertificateRepository)
            target = cert_repo.find(ctx)
            if target is None:
                raise RecordNotFoundError(id)

            active_memebers = self.validated_for_delete(target)
            if active_memebers is not None:
                raise EntityHasActiveMembersError("Certificate", active_memebers, id)

            target.deleted_at = datetime.now(UTC)
            session.flush()
            deleted = Certificate.from_entity(target)

        gflog.emit(
            logger,
            Log.CERTIFICATE_DELETED,
            "Certificate deleted",
            fields=certificate_fields(deleted),
        )
        return deleted

    @staticmethod
    def _certificate_conflict(certificate: CertificateField) -> ConflictError:
        return ConflictError(
            f"Certificate with organization_identifier: {certificate.organization_identifier}, domain: {certificate.domain} already exists"
        )

    @staticmethod
    def validated_for_delete(cert: CertificateEntity) -> str | None:
        if any(c.deleted_at is None for c in cert.clients):
            return "Clients"

        return None
