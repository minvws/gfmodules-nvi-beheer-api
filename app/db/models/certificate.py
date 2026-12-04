from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.db.models.base import CommonColumns
from app.db.models.client import ClientEntity
from app.db.models.client_certificate import clients_certificates_association
from app.db.types.external_id_type import ExternalIdType
from app.models.external_id import ExternalId

if TYPE_CHECKING:
    from app.db.models.organization import OrganizationEntity


class CertificateEntity(CommonColumns):
    __tablename__ = "certificates"
    __table_args__ = (
        Index(
            "uq_organization_id_organization_identifier_domain",
            "organization_id",
            "organization_identifier",
            "domain",
            unique=True,
            sqlite_where=text("deleted_at IS NULL"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        {"schema": "admin"},
    )

    organization_identifier: Mapped[ExternalId] = mapped_column(ExternalIdType)
    domain: Mapped[str] = mapped_column(String)
    organization_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("admin.organizations.id"))

    organization: Mapped["OrganizationEntity"] = relationship(back_populates="certificates", lazy="raise")
    clients: Mapped[list["ClientEntity"]] = relationship(
        back_populates="certificates", secondary=clients_certificates_association, lazy="raise"
    )

    @property
    def unique_key(self) -> str:
        return f"{self.organization_id}-{self.organization_identifier}-{self.domain}"
