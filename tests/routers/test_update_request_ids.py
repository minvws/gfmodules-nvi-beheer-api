from dataclasses import dataclass
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gfmodules.logging.testing import capture_records
from pydantic import BaseModel, ValidationError

from app.logging.events import Log
from app.models.certificates import CertificateUpdate
from app.models.client import ClientUpdate
from app.models.organization import Organization, OrganizationCreate
from app.models.source import SourceUpdate
from app.services.organization import OrganizationService


@pytest.fixture
def organization(organization_service: OrganizationService, org_create_dto_1: OrganizationCreate) -> Organization:
    return organization_service.create_one(org_create_dto_1)


@dataclass
class UpdateCase:
    url: str
    other_url: str
    body: dict[str, str]


def update_case(api: TestClient, organization: Organization, resource: str) -> UpdateCase:
    base = f"/organizations/{organization.id}/{resource}"
    if resource == "certificate":
        assert organization.certificates is not None
        certificate, other_certificate = organization.certificates
        return UpdateCase(
            url=f"{base}/{certificate.id}",
            other_url=f"{base}/{other_certificate.id}",
            body={
                "organization_identifier": str(certificate.organization_identifier),
                "domain": "updated.example",
            },
        )
    if resource == "source":
        assert organization.sources is not None
        source, other_source = organization.sources
        return UpdateCase(
            url=f"{base}/{source.id}",
            other_url=f"{base}/{other_source.id}",
            body={"source_id": source.source_id, "name": "Updated source"},
        )
    assert resource == "clients"
    assert organization.clients is not None
    other_client = api.post(base, json={"name": "Other client"})
    assert other_client.status_code == 201
    return UpdateCase(
        url=f"{base}/{organization.clients[0].id}",
        other_url=f"{base}/{other_client.json()['id']}",
        body={"name": "Updated client"},
    )


@pytest.mark.parametrize("resource", ["certificate", "source", "clients"])
@pytest.mark.parametrize("body_id", [None, "matching", "different"])
def test_update_uses_url_id(api: TestClient, organization: Organization, resource: str, body_id: str | None) -> None:
    case = update_case(api, organization, resource)
    other_before = api.get(case.other_url).json()
    body = case.body.copy()
    if body_id is not None:
        body["id"] = (case.url if body_id == "matching" else case.other_url).rsplit("/", 1)[-1]

    response = api.put(case.url, json=body)

    assert response.status_code == 200
    assert response.json()["id"] == case.url.rsplit("/", 1)[-1]
    stored = api.get(case.url)
    assert stored.status_code == 200
    for field, value in case.body.items():
        assert response.json()[field] == value
        assert stored.json()[field] == value
    assert api.get(case.other_url).json() == other_before


@pytest.mark.parametrize("resource", ["certificate", "source"])
@pytest.mark.parametrize("body_id", [None, "matching", "different"])
def test_unchanged_update_does_not_log_a_change(
    api: TestClient, organization: Organization, resource: str, body_id: str | None
) -> None:
    case = update_case(api, organization, resource)
    before = api.get(case.url).json()
    body = {field: before[field] for field in case.body}
    if body_id is not None:
        body["id"] = (case.url if body_id == "matching" else case.other_url).rsplit("/", 1)[-1]

    with capture_records("app") as records:
        response = api.put(case.url, json=body)

    assert response.status_code == 200
    assert response.json() == before
    assert api.get(case.url).json() == before
    event = Log.CERTIFICATE_UPDATED if resource == "certificate" else Log.SOURCE_UPDATED
    assert records.for_event(event) == []


def nested_client_body(organization: Organization) -> dict[str, Any]:
    assert organization.certificates is not None
    assert organization.sources is not None
    certificate = organization.certificates[1]
    source = organization.sources[1]
    return {
        "name": "Updated client",
        "certificates": [
            {
                "id": str(certificate.id),
                "organization_identifier": str(certificate.organization_identifier),
                "domain": certificate.domain,
            }
        ],
        "sources": [{"id": str(source.id), "source_id": source.source_id, "name": source.name}],
    }


def test_client_update_keeps_nested_ids_without_requiring_its_own_id(
    api: TestClient, organization: Organization
) -> None:
    assert organization.clients is not None
    body = nested_client_body(organization)
    target = organization.clients[0]
    url = f"/organizations/{organization.id}/clients/{target.id}"

    response = api.put(url, json=body)

    assert response.status_code == 200
    assert response.json()["id"] == str(target.id)
    assert [certificate["id"] for certificate in response.json()["certificates"]] == [body["certificates"][0]["id"]]
    assert [source["id"] for source in response.json()["sources"]] == [body["sources"][0]["id"]]
    assert api.get(url).json() == response.json()


@pytest.mark.parametrize("resource", ["certificates", "sources"])
def test_client_update_requires_nested_ids(api: TestClient, organization: Organization, resource: str) -> None:
    assert organization.clients is not None
    target = organization.clients[0]
    body = nested_client_body(organization)
    body["id"] = str(target.id)
    del body[resource][0]["id"]

    response = api.put(f"/organizations/{organization.id}/clients/{target.id}", json=body)

    assert response.status_code == 422
    assert [(error["loc"], error["type"]) for error in response.json()["detail"]] == [
        (["body", resource, 0, "id"], "missing")
    ]


@pytest.mark.parametrize(
    "model, body",
    [
        (CertificateUpdate, {"organization_identifier": "oin:00000099000000001000", "domain": "example.com"}),
        (SourceUpdate, {"source_id": "source-001", "name": "Source"}),
        (ClientUpdate, {"name": "Client"}),
    ],
)
def test_full_update_models_still_require_ids(model: type[BaseModel], body: dict[str, str]) -> None:
    with pytest.raises(ValidationError) as exc:
        model.model_validate(body)

    assert [(error["loc"], error["type"]) for error in exc.value.errors()] == [(("id",), "missing")]


@pytest.mark.parametrize("resource", ["certificate", "source", "clients"])
def test_openapi_omits_duplicate_request_id_but_requires_nested_ids(api: TestClient, resource: str) -> None:
    schema = cast(FastAPI, api.app).openapi()
    operation = schema["paths"][f"/organizations/{{organization_id}}/{resource}/{{id}}"]["put"]
    reference = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    body_schema = schema["components"]["schemas"][reference.rsplit("/", 1)[-1]]

    assert "id" not in body_schema["properties"]
    assert "id" not in body_schema["required"]
    client_schema = schema["components"]["schemas"]["ClientUpdateRequest"]
    for nested in ("certificates", "sources"):
        nested_reference = client_schema["properties"][nested]["anyOf"][0]["items"]["$ref"]
        nested_schema = schema["components"]["schemas"][nested_reference.rsplit("/", 1)[-1]]
        assert "id" in nested_schema["required"]
