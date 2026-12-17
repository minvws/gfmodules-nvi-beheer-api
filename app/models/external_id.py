import re
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Self

from pydantic import BeforeValidator, GetCoreSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import core_schema

from app.models.oin import Oin
from app.models.ura import UraNumber

_KVK_PATTERN = re.compile(r"^\d{8}$")


class IdentifierType(StrEnum):
    OIN = "oin"
    URA = "ura"
    KVK = "kvk"


def _normalize(identifier_type: IdentifierType, identifier: str) -> str:
    match identifier_type:
        case IdentifierType.OIN:
            return Oin(identifier).value
        case IdentifierType.URA:
            return UraNumber(identifier).value
        case IdentifierType.KVK:
            if not _KVK_PATTERN.match(identifier):
                raise ValueError(f"Invalid KVK number {identifier!r}. Expected 8 digits.")
            return identifier


class ExternalId:
    """
    Value object for an organization identifier that carries its type as a prefix: `<type>:<identifier>`,
    for example `oin:00000099000000001000`, `ura:12345678` or `kvk:12345678`.

    The identifier part is validated against the rules of its type. A URA shorter than 8 digits is left-padded
    with zeros, like UraNumber does.
    """

    ALLOWED_TYPES: ClassVar[tuple[IdentifierType, ...]] = tuple(IdentifierType)

    type: IdentifierType
    identifier: str

    def __init__(self, value: Any) -> None:
        if isinstance(value, ExternalId):
            value = value.value

        if not isinstance(value, str):
            raise TypeError(f"External id must be a string, got {type(value).__name__}")

        prefix, separator, identifier = value.partition(":")
        if not separator:
            raise ValueError(
                f"Invalid external id {value!r}. Expected <type>:<identifier>, for example {self._example()}"
            )

        try:
            identifier_type = IdentifierType(prefix)
        except ValueError:
            raise ValueError(f"Unknown external id type {prefix!r}. Expected one of: {self._allowed()}") from None

        if identifier_type not in self.ALLOWED_TYPES:
            raise ValueError(f"External id type {prefix!r} is not allowed here. Expected one of: {self._allowed()}")

        self.type = identifier_type
        self.identifier = _normalize(identifier_type, identifier)

    @classmethod
    def with_default_type(cls, value: Any, default_type: IdentifierType) -> Self:
        """
        Parses the value, treating a value without a type prefix as an identifier of the default type.
        """
        if isinstance(value, (str, int)) and ":" not in str(value):
            value = f"{default_type}:{value}"
        return cls(value)

    @property
    def value(self) -> str:
        return f"{self.type}:{self.identifier}"

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.value})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, ExternalId):
            return self.value == other.value
        return False

    def __hash__(self) -> int:
        return hash(self.value)

    @classmethod
    def _allowed(cls) -> str:
        return ", ".join(str(t) for t in cls.ALLOWED_TYPES)

    @classmethod
    def _example(cls) -> str:
        return "ura:12345678" if IdentifierType.URA in cls.ALLOWED_TYPES else "oin:00000099000000001000"

    @classmethod
    def __get_pydantic_core_schema__(cls, _source_type: Any, _handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(
            cls._pydantic_validate,
            serialization=core_schema.to_string_ser_schema(),
        )

    @classmethod
    def _pydantic_validate(cls, value: Any) -> Self:
        if isinstance(value, cls):
            return value
        try:
            return cls(value)
        except (ValueError, TypeError) as exc:
            raise ValueError(str(exc)) from exc

    @classmethod
    def __get_pydantic_json_schema__(cls, _schema: core_schema.CoreSchema, _handler: Any) -> JsonSchemaValue:
        return {
            "type": "string",
            "pattern": r"^(oin|ura|kvk):.+$",
            "examples": ["oin:00000099000000001000", "ura:12345678", "kvk:12345678"],
            "description": (
                "Organization identifier prefixed with its type: 'oin:' + 20-character OIN, "
                "'ura:' + 8-digit URA number or 'kvk:' + 8-digit KVK number."
            ),
        }


class UraExternalId(ExternalId):
    """
    External id that only accepts a URA number: `ura:<8-digit URA>`.
    """

    ALLOWED_TYPES = (IdentifierType.URA,)

    @property
    def ura_number(self) -> UraNumber:
        return UraNumber(self.identifier)

    @classmethod
    def __get_pydantic_json_schema__(cls, _schema: core_schema.CoreSchema, _handler: Any) -> JsonSchemaValue:
        return {
            "type": "string",
            "pattern": r"^ura:\d{1,8}$",
            "examples": ["ura:12345678"],
            "description": "URA number prefixed with 'ura:' (left-padded to 8 digits when shorter).",
        }


def prefix_bare_identifier(value: Any, default_type: IdentifierType) -> Any:
    """
    Prefixes a bare identifier (a string or int without a type) with the default type, so `12345678` becomes
    `ura:12345678`. Any other value is returned unchanged, for the external id type itself to accept or reject.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int) or (isinstance(value, str) and value and ":" not in value):
        return f"{default_type}:{value}"
    return value


# Request fields that also accept a bare identifier and read it as the default type. Bare values are accepted
# until all callers send external ids only; what is stored and returned is always the typed external id.
UraExternalIdOrBareUra = Annotated[
    UraExternalId, BeforeValidator(lambda value: prefix_bare_identifier(value, IdentifierType.URA))
]
ExternalIdOrBareOin = Annotated[
    ExternalId, BeforeValidator(lambda value: prefix_bare_identifier(value, IdentifierType.OIN))
]
