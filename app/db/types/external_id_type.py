"""
Database types for the typed external ids (`ura:<URA>`, `oin:<OIN>`, `kvk:<KVK>`).

The admin schema is shared with the NVI and with older releases of this API, which only know bare identifiers
(`12345678` for an organization, `00000099000000001000` for a certificate). Until every component reads typed
values, a column can hold both forms. These types therefore:

- read a bare value as an identifier of the column's default type (ura for organizations, oin for certificates),
- match both forms when a column is compared with `==`, so a row is found however it was written,
- write the bare form or the typed form, as set with `configure_storage_format` (bare by default, so rows stay
  readable for components that do not know typed values yet).

Only an identifier of the column's default type has a bare form: a certificate identifier of another type (ura:,
kvk:) is always written typed.
"""

from enum import StrEnum
from typing import Any, ClassVar

from sqlalchemy import ColumnOperators, Dialect, String, TypeDecorator, type_coerce

from app.models.external_id import ExternalId, IdentifierType, UraExternalId, prefix_bare_identifier


class StorageFormat(StrEnum):
    BARE = "bare"
    TYPED = "typed"


_storage_format = StorageFormat.BARE


def configure_storage_format(storage_format: StorageFormat) -> None:
    global _storage_format
    _storage_format = StorageFormat(storage_format)


def get_storage_format() -> StorageFormat:
    return _storage_format


class _ExternalIdTypeBase(TypeDecorator[ExternalId]):
    impl = String
    cache_ok = True

    DEFAULT_TYPE: ClassVar[IdentifierType]
    VALUE_TYPE: ClassVar[type[ExternalId]]

    def parse(self, value: Any) -> ExternalId:
        return self.VALUE_TYPE(prefix_bare_identifier(value, self.DEFAULT_TYPE))

    def stored_forms(self, external_id: ExternalId) -> list[str]:
        """All forms in which the external id can be stored."""
        if external_id.type == self.DEFAULT_TYPE:
            return [external_id.value, external_id.identifier]
        return [external_id.value]

    def process_bind_param(self, value: Any, dialect: Dialect) -> str | None:
        if value is None:
            return None
        external_id = self.parse(value)
        if _storage_format == StorageFormat.BARE and external_id.type == self.DEFAULT_TYPE:
            return external_id.identifier
        return external_id.value

    def process_result_value(self, value: str | None, dialect: Dialect) -> ExternalId | None:
        if value is None:
            return None
        return self.parse(value)

    class Comparator(TypeDecorator.Comparator[ExternalId]):
        def __eq__(self, other: object) -> ColumnOperators:  # type: ignore[override]
            column_type = self.type
            if isinstance(other, ExternalId) and isinstance(column_type, _ExternalIdTypeBase):
                # Compare as plain strings: binding through this type would turn both forms into one
                forms = column_type.stored_forms(column_type.parse(other))
                return type_coerce(self.expr, String()).in_(forms)
            return super().__eq__(other)

    comparator_factory = Comparator


class ExternalIdType(_ExternalIdTypeBase):
    """Certificate organization identifier: a bare value is an OIN."""

    DEFAULT_TYPE = IdentifierType.OIN
    VALUE_TYPE = ExternalId
    cache_ok = True


class UraExternalIdType(_ExternalIdTypeBase):
    """Organization external id: always a URA, a bare value is a URA number."""

    DEFAULT_TYPE = IdentifierType.URA
    VALUE_TYPE = UraExternalId
    cache_ok = True
