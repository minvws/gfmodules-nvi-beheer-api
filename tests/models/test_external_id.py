from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from sqlalchemy.dialects import postgresql

from app.db.types.external_id_type import ExternalIdType, UraExternalIdType
from app.models.external_id import (
    ExternalId,
    ExternalIdOrBareOin,
    IdentifierType,
    UraExternalId,
    UraExternalIdOrBareUra,
    prefix_bare_identifier,
)
from app.models.oin import Oin
from app.models.ura import UraNumber


@pytest.mark.parametrize(
    "value, identifier_type, identifier",
    [
        ("oin:00000099000000001000", IdentifierType.OIN, "00000099000000001000"),
        ("ura:12345678", IdentifierType.URA, "12345678"),
        ("kvk:12345678", IdentifierType.KVK, "12345678"),
    ],
)
def test_external_id_should_parse_each_type(value: str, identifier_type: IdentifierType, identifier: str) -> None:
    external_id = ExternalId(value)

    assert external_id.type == identifier_type
    assert external_id.identifier == identifier
    assert external_id.value == value
    assert str(external_id) == value


def test_external_id_should_zero_pad_ura() -> None:
    assert ExternalId("ura:123").value == "ura:00000123"


@pytest.mark.parametrize(
    "value, message",
    [
        ("12345678", "Expected <type>:<identifier>"),
        ("", "Expected <type>:<identifier>"),
        ("abc:12345678", "Unknown external id type 'abc'"),
        ("URA:12345678", "Unknown external id type 'URA'"),
        ("ura:", "URA number must be 8 digits or less"),
        ("ura:123456789", "URA number must be 8 digits or less"),
        ("ura:1234abcd", "URA number must be 8 digits or less"),
        ("oin:12345678", "Invalid OIN"),
        ("kvk:1234567", "Invalid KVK number"),
        ("kvk:123456789", "Invalid KVK number"),
        ("kvk:1234567a", "Invalid KVK number"),
    ],
)
def test_external_id_should_reject_invalid_values(value: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ExternalId(value)


@pytest.mark.parametrize("value", [12345678, None, UraNumber("12345678"), Oin("00000099000000001000")])
def test_external_id_should_reject_non_strings(value: Any) -> None:
    with pytest.raises(TypeError):
        ExternalId(value)


@pytest.mark.parametrize("value", ["oin:00000099000000001000", "kvk:12345678"])
def test_ura_external_id_should_reject_other_types(value: str) -> None:
    with pytest.raises(ValueError, match="is not allowed here. Expected one of: ura"):
        UraExternalId(value)


def test_ura_external_id_should_expose_ura_number() -> None:
    assert UraExternalId("ura:12345678").ura_number == UraNumber("12345678")


def test_external_ids_should_compare_on_value() -> None:
    assert ExternalId("ura:12345678") == UraExternalId("ura:12345678")
    assert ExternalId("ura:12345678") != ExternalId("kvk:12345678")
    assert ExternalId("ura:12345678") != "ura:12345678"
    assert {ExternalId("ura:12345678"): 1}[UraExternalId("ura:12345678")] == 1


def test_external_id_should_accept_an_external_id() -> None:
    assert UraExternalId(ExternalId("ura:12345678")) == UraExternalId("ura:12345678")
    with pytest.raises(ValueError):
        UraExternalId(ExternalId("kvk:12345678"))


@pytest.mark.parametrize(
    "value, default_type, expected",
    [
        ("00000099000000001000", IdentifierType.OIN, "oin:00000099000000001000"),
        ("12345678", IdentifierType.URA, "ura:12345678"),
        (123, IdentifierType.URA, "ura:00000123"),
        ("kvk:12345678", IdentifierType.OIN, "kvk:12345678"),
        ("ura:12345678", IdentifierType.OIN, "ura:12345678"),
    ],
)
def test_with_default_type_should_only_prefix_bare_values(
    value: Any, default_type: IdentifierType, expected: str
) -> None:
    assert ExternalId.with_default_type(value, default_type).value == expected


def test_with_default_type_should_still_validate() -> None:
    with pytest.raises(ValueError, match="Invalid OIN"):
        ExternalId.with_default_type("12345678", IdentifierType.OIN)
    with pytest.raises(ValueError, match="is not allowed here"):
        UraExternalId.with_default_type("oin:00000099000000001000", IdentifierType.URA)


class _Model(BaseModel):
    external_id: ExternalId
    ura_external_id: UraExternalId


def test_pydantic_should_validate_and_serialize_as_string() -> None:
    model = _Model.model_validate({"external_id": "kvk:12345678", "ura_external_id": "ura:12345678"})

    assert model.external_id == ExternalId("kvk:12345678")
    assert model.model_dump(mode="json") == {"external_id": "kvk:12345678", "ura_external_id": "ura:12345678"}


@pytest.mark.parametrize(
    "data",
    [
        {"external_id": "12345678", "ura_external_id": "ura:12345678"},
        {"external_id": "kvk:12345678", "ura_external_id": "12345678"},
        {"external_id": "kvk:12345678", "ura_external_id": "kvk:12345678"},
    ],
)
def test_pydantic_should_reject_invalid_values(data: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        _Model.model_validate(data)


def test_json_schema_should_describe_the_prefix() -> None:
    schema = _Model.model_json_schema()["properties"]

    assert schema["external_id"]["pattern"] == r"^(oin|ura|kvk):.+$"
    assert schema["ura_external_id"]["pattern"] == r"^ura:\d{1,8}$"


def test_column_types_should_round_trip() -> None:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]

    assert ExternalIdType().process_bind_param(ExternalId("kvk:12345678"), dialect) == "kvk:12345678"
    assert ExternalIdType().process_result_value("oin:00000099000000001000", dialect) == ExternalId(
        "oin:00000099000000001000"
    )
    assert UraExternalIdType().process_bind_param(UraExternalId("ura:12345678"), dialect) == "ura:12345678"
    assert UraExternalIdType().process_result_value("ura:12345678", dialect) == UraExternalId("ura:12345678")
    assert ExternalIdType().process_bind_param(None, dialect) is None
    assert UraExternalIdType().process_result_value(None, dialect) is None


def test_column_types_should_reject_unprefixed_database_values() -> None:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]

    with pytest.raises(ValueError):
        UraExternalIdType().process_result_value("12345678", dialect)
    with pytest.raises(ValueError):
        ExternalIdType().process_result_value("00000099000000001000", dialect)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("12345678", "ura:12345678"),
        (123, "ura:123"),
        ("ura:12345678", "ura:12345678"),
        ("oin:00000099000000001000", "oin:00000099000000001000"),
        ("", ""),
        (True, True),
        (None, None),
        (["12345678"], ["12345678"]),
    ],
)
def test_prefix_bare_identifier_should_only_prefix_bare_strings_and_ints(value: Any, expected: Any) -> None:
    assert prefix_bare_identifier(value, IdentifierType.URA) == expected


class _BareTolerant(BaseModel):
    ura: UraExternalIdOrBareUra | None = None
    identifier: ExternalIdOrBareOin | None = None


@pytest.mark.parametrize(
    "data, expected_ura, expected_identifier",
    [
        ({"ura": "12345678", "identifier": "00000099000000001000"}, "ura:12345678", "oin:00000099000000001000"),
        ({"ura": "ura:123", "identifier": "kvk:12345678"}, "ura:00000123", "kvk:12345678"),
        ({"ura": 123}, "ura:00000123", None),
        ({}, None, None),
    ],
)
def test_bare_tolerant_types_should_read_bare_values_as_their_default_type(
    data: dict[str, Any], expected_ura: str | None, expected_identifier: str | None
) -> None:
    model = _BareTolerant.model_validate(data)
    assert (model.ura.value if model.ura else None) == expected_ura
    assert (model.identifier.value if model.identifier else None) == expected_identifier


@pytest.mark.parametrize(
    "data",
    [
        {"ura": "oin:00000099000000001000"},
        {"ura": "123456789"},
        {"ura": ""},
        {"ura": True},
        {"ura": ["12345678"]},
        {"identifier": "12345678"},
        {"identifier": "abc:1"},
        {"identifier": {}},
    ],
)
def test_bare_tolerant_types_should_still_reject_invalid_values(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _BareTolerant.model_validate(data)
