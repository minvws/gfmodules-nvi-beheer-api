"""
Rows in the shared admin schema can hold an identifier bare (written by an older nvi-beheer-api, or by this one with
external_id_storage=bare) or typed (written with external_id_storage=typed, or prefixed by NVI migration 029).
Whatever form a row was written in, the API must read it, find it and keep it unique.

The `storage_format` fixture (see conftest) sets the form the API writes while the test runs; `written_as` sets
the form the row was written in before.
"""

from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.db import Database
from app.db.types.external_id_type import StorageFormat, configure_storage_format
from app.models.organization import Organization, OrganizationCreate
from app.services.organization import OrganizationService
from tests.conftest import SECOND_EXTERNAL_ID, TEST_DOMAIN, TEST_EXTERNAL_ID, TEST_OIN, TEST_ORG_NAME


@pytest.fixture(params=[StorageFormat.BARE, StorageFormat.TYPED], ids=["written-bare", "written-typed"])
def written_as(request: pytest.FixtureRequest) -> StorageFormat:
    return StorageFormat(request.param)


@pytest.fixture
def existing_org(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    storage_format: StorageFormat,
    written_as: StorageFormat,
) -> Generator[Organization, Any, None]:
    configure_storage_format(written_as)
    try:
        org = organization_service.create_one(org_create_dto_1)
    finally:
        configure_storage_format(storage_format)
    yield org


def _stored(database: Database, sql: str) -> list[str]:
    with database.get_db_session() as session:
        return [row[0] for row in session.session.execute(text(sql))]


def test_row_should_be_stored_in_the_form_it_was_written(
    database: Database, existing_org: Organization, written_as: StorageFormat
) -> None:
    bare = written_as == StorageFormat.BARE
    assert _stored(database, "SELECT external_id FROM admin.organizations") == [
        TEST_EXTERNAL_ID.identifier if bare else TEST_EXTERNAL_ID.value
    ]
    certificate_identifiers = _stored(database, "SELECT organization_identifier FROM admin.certificates")
    written_form, other_form = (TEST_OIN.identifier, TEST_OIN.value) if bare else (TEST_OIN.value, TEST_OIN.identifier)
    assert written_form in certificate_identifiers
    assert other_form not in certificate_identifiers


def test_existing_row_should_be_listed_typed(api: TestClient, existing_org: Organization) -> None:
    response = api.get("/organizations")

    assert response.status_code == 200
    assert [org["external_id"] for org in response.json()] == [TEST_EXTERNAL_ID.value]


@pytest.mark.parametrize("value", [TEST_EXTERNAL_ID.value, TEST_EXTERNAL_ID.identifier])
def test_existing_row_should_be_found_by_external_id(api: TestClient, existing_org: Organization, value: str) -> None:
    response = api.get("/organizations", params={"external_id": value})

    assert response.status_code == 200
    assert [org["id"] for org in response.json()] == [str(existing_org.id)]


@pytest.mark.parametrize("value", [TEST_OIN.value, TEST_OIN.identifier])
def test_existing_row_should_be_found_by_certificate_identifier(
    api: TestClient, existing_org: Organization, value: str
) -> None:
    response = api.get("/organizations", params={"cert_identifier": value})

    assert response.status_code == 200
    assert [org["id"] for org in response.json()] == [str(existing_org.id)]


@pytest.mark.parametrize("value", [TEST_EXTERNAL_ID.value, TEST_EXTERNAL_ID.identifier])
def test_existing_row_should_block_a_duplicate_organization(
    api: TestClient, existing_org: Organization, value: str
) -> None:
    response = api.post("/organizations", json={"external_id": value, "name": TEST_ORG_NAME})

    assert response.status_code == 409


@pytest.mark.parametrize(
    "organization_external_id, certificate_organization_identifier",
    [
        (TEST_EXTERNAL_ID.value, TEST_OIN.value),
        (TEST_EXTERNAL_ID.identifier, TEST_OIN.identifier),
    ],
    ids=["typed-request", "bare-request"],
)
def test_existing_row_should_resolve_a_client(
    api: TestClient,
    existing_org: Organization,
    organization_external_id: str,
    certificate_organization_identifier: str,
) -> None:
    assert existing_org.clients is not None

    response = api.post(
        "/clients/resolve",
        json={
            "client_id": str(existing_org.clients[0].id),
            "organization_external_id": organization_external_id,
            "certificate_organization_identifier": certificate_organization_identifier,
            "certificate_domains": [TEST_DOMAIN],
        },
    )

    assert response.status_code == 200


def test_existing_row_should_be_updated_in_the_current_storage_format(
    api: TestClient, database: Database, existing_org: Organization, storage_format: StorageFormat
) -> None:
    response = api.put(
        f"/organizations/{existing_org.id!s}",
        json={
            "name": "New Name",
            "external_id": SECOND_EXTERNAL_ID.identifier,
            "scopes": [str(scope) for scope in existing_org.scopes or []],
        },
    )

    assert response.status_code == 200
    assert response.json()["external_id"] == SECOND_EXTERNAL_ID.value
    expected = SECOND_EXTERNAL_ID.identifier if storage_format == StorageFormat.BARE else SECOND_EXTERNAL_ID.value
    assert _stored(database, "SELECT external_id FROM admin.organizations") == [expected]
