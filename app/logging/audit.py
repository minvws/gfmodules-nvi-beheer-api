from collections.abc import Iterable, Mapping
from typing import Any

from app.models.certificates import Certificate
from app.models.client import Client, ClientResolveRequest
from app.models.external_id import UraExternalId
from app.models.scopes import AuthorizationScope
from app.models.source import Source


def scope_names(scopes: Iterable[AuthorizationScope] | None) -> list[str]:
    return sorted(str(scope) for scope in scopes or [])


def with_changes(before: Mapping[str, Any], after: Mapping[str, Any], *names: str) -> dict[str, Any]:
    changes = dict(after)
    for name in names:
        old, new = set(before[name]), set(after[name])
        changes[f"{name}_added"] = sorted(new - old)
        changes[f"{name}_removed"] = sorted(old - new)
    return changes


def organization_fields(external_id: UraExternalId, scopes: list[AuthorizationScope] | None) -> dict[str, Any]:
    return {"organization_identifier": str(external_id), "scopes": scope_names(scopes)}


def client_fields(client: Client) -> dict[str, Any]:
    return {
        "client_id": str(client.id),
        "scopes": scope_names(client.scopes),
        "certificate_ids": [str(c.id) for c in client.certificates or []],
        "source_ids": [s.source_id for s in client.sources or []],
    }


def certificate_fields(certificate: Certificate) -> dict[str, Any]:
    return {
        "certificate_id": str(certificate.id),
        "certificate_organization_identifier": str(certificate.organization_identifier),
        "domain": certificate.domain,
    }


def source_fields(source: Source) -> dict[str, Any]:
    return {"source_id": source.source_id}


def resolve_request_fields(request: ClientResolveRequest) -> dict[str, Any]:
    return {
        "client_id": str(request.client_id),
        "represented_organization_identifier": str(request.organization_external_id),
        "certificate_organization_identifier": str(request.certificate_organization_identifier),
        "source_id": request.source_id,
    }
