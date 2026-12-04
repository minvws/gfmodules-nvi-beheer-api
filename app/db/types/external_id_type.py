from sqlalchemy import Dialect, String, TypeDecorator

from app.models.external_id import ExternalId, UraExternalId


class ExternalIdType(TypeDecorator[ExternalId]):
    impl = String
    cache_ok = True

    def process_bind_param(self, value: ExternalId | None, dialect: Dialect) -> str | None:
        if value is not None:
            return ExternalId(value).value
        return None

    def process_result_value(self, value: str | None, dialect: Dialect) -> ExternalId | None:
        if value is not None:
            return ExternalId(value)
        return None


class UraExternalIdType(TypeDecorator[UraExternalId]):
    impl = String
    cache_ok = True

    def process_bind_param(self, value: UraExternalId | None, dialect: Dialect) -> str | None:
        if value is not None:
            return UraExternalId(value).value
        return None

    def process_result_value(self, value: str | None, dialect: Dialect) -> UraExternalId | None:
        if value is not None:
            return UraExternalId(value)
        return None
