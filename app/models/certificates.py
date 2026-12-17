from collections import Counter
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.db.models.certificate import CertificateEntity
from app.models.base import CommonModel, CommonQueryParams
from app.models.external_id import ExternalId, ExternalIdOrBareOin


class CertificateOptionalFields(BaseModel):
    organization_identifier: ExternalIdOrBareOin | None = Field(default=None)
    domain: str | None = Field(default=None)


class CertificateQueryParams(CommonQueryParams, CertificateOptionalFields):
    model_config = ConfigDict(extra="forbid")


class ClientCertificateQueryParams(CertificateOptionalFields):
    pass


class CertificateField(BaseModel):
    organization_identifier: ExternalIdOrBareOin
    domain: str

    @field_serializer("organization_identifier")
    def serialize_organization_identifier(self, organization_identifier: ExternalId) -> str:
        return organization_identifier.value

    def make_unique_key(self, organization_id: UUID) -> str:
        return f"{organization_id!s}-{self.organization_identifier!s}-{self.domain}"


class CertificateCreate(CertificateField):
    pass


def validate_unique_certificates(certificates: list[CertificateCreate] | None) -> list[CertificateCreate] | None:
    if certificates:
        certificate_counts = Counter(
            (certificate.organization_identifier.value, certificate.domain) for certificate in certificates
        )
        duplicate_certificates = [
            f"{identifier}/{domain}" for (identifier, domain), count in certificate_counts.items() if count > 1
        ]
        if duplicate_certificates:
            raise ValueError(f"Duplicate certificate values: {' '.join(duplicate_certificates)}")

    return certificates


class CertificateUpdateRequest(CertificateField):
    pass


class CertificateUpdate(CertificateUpdateRequest):
    id: UUID

    @classmethod
    def from_entity(cls, entity: CertificateEntity) -> Self:
        return cls(id=entity.id, organization_identifier=entity.organization_identifier, domain=entity.domain)


class Certificate(CommonModel, CertificateField):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    @classmethod
    def from_entity(cls, entity: CertificateEntity) -> Self:
        return cls(
            id=entity.id,
            organization_identifier=entity.organization_identifier,
            domain=entity.domain,
            created_at=entity.created_at,
            modified_at=entity.modified_at,
            deleted_at=entity.deleted_at,
        )
