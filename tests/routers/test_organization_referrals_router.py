from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from gfmodules.logging import bind_context
from gfmodules.logging.testing import assert_event_emitted, capture_records

from app.db.db import Database
from app.db.repository.referral import ReferralRepository
from app.logging.context import organization_in_context
from app.logging.events import Log
from app.models.organization import OrganizationCreate, OrganizationQueryParams
from app.services.organization import OrganizationService
from app.services.organization_referrals import OrganizationReferralService
from tests.conftest import (
    SECOND_EXTERNAL_ID,
    SECOND_ORG_NAME,
    SECOND_SOURCE_ID,
    TEST_EXTERNAL_ID,
    TEST_ORG_NAME,
    TEST_SOURCE_ID,
    count_referrals,
    insert_referrals,
)


def test_delete_referrals(
    api: TestClient,
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    database: Database,
) -> None:
    org = organization_service.create_one(org_create_dto_1)
    other = organization_service.create_one(OrganizationCreate(external_id=SECOND_EXTERNAL_ID, name=SECOND_ORG_NAME))
    insert_referrals(database, org.id, 2)
    insert_referrals(database, other.id, 1)

    soft_delete_events = (Log.ORGANIZATION_DELETED, Log.CLIENT_DELETED, Log.CERTIFICATE_DELETED, Log.SOURCE_DELETED)

    with capture_records("app") as records:
        response = api.delete(f"/organizations/{org.id}/referrals")
    assert response.status_code == 200
    assert response.json() == {"count": 2}
    assert_event_emitted(records, Log.REFERRALS_DELETED, organization_id=str(org.id), referral_count=2)
    for event in soft_delete_events:
        assert_event_emitted(records, event)
    assert_event_emitted(
        records, Log.CLIENT_DELETED, scopes=["nvi:create", "nvi:read"], source_ids=[TEST_SOURCE_ID, SECOND_SOURCE_ID]
    )
    assert count_referrals(database, org.id) == 0
    assert count_referrals(database, other.id) == 1
    assert api.get(f"/organizations/{org.id}").status_code == 404
    params = OrganizationQueryParams(external_id=org.external_id, include_deleted=True)
    deleted = organization_service.get_many(params)[0]
    members = [*(deleted.clients or []), *(deleted.certificates or []), *(deleted.sources or [])]
    assert members
    assert all(member.deleted_at for member in members)
    assert not any(client.scopes or client.certificates or client.sources for client in deleted.clients or [])

    insert_referrals(database, org.id, 1)
    with capture_records("app") as records:
        assert api.delete(f"/organizations/{org.id}/referrals").json() == {"count": 1}
    assert_event_emitted(records, Log.REFERRALS_DELETED, referral_count=1)
    assert not any(records.for_event(event) for event in soft_delete_events)

    with capture_records("app") as records:
        assert api.delete(f"/organizations/{uuid4()}/referrals").status_code == 404
    assert not records.for_event(Log.REFERRALS_DELETE_FAILED)


def test_delete_referrals_changes_nothing_when_it_fails(
    organization_referral_service: OrganizationReferralService,
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    database: Database,
) -> None:
    org = organization_service.create_one(org_create_dto_1)
    insert_referrals(database, org.id, 2)
    failing_delete = patch.object(ReferralRepository, "delete_all", side_effect=RuntimeError)
    with bind_context({}), capture_records("app") as records, failing_delete:
        organization_in_context(org.id)
        with pytest.raises(RuntimeError):
            organization_referral_service.delete_all(org.id)
    assert_event_emitted(records, Log.REFERRALS_DELETE_FAILED, organization_id=str(org.id), error_reason="RuntimeError")
    assert organization_service.get_one(org.id).deleted_at is None
    assert count_referrals(database, org.id) == 2


def test_referral_count(api: TestClient, organization_service: OrganizationService, database: Database) -> None:
    first = organization_service.create_one(OrganizationCreate(external_id=TEST_EXTERNAL_ID, name=TEST_ORG_NAME))
    second = organization_service.create_one(OrganizationCreate(external_id=SECOND_EXTERNAL_ID, name=SECOND_ORG_NAME))
    insert_referrals(database, first.id, 2)
    insert_referrals(database, second.id, 1)

    with capture_records("app") as records:
        response = api.get(f"/organizations/{first.id}/referrals-count")
    assert response.status_code == 200
    assert response.json() == {"count": 2}
    assert_event_emitted(records, Log.REFERRALS_COUNTED, organization_id=str(first.id), referral_count=2)

    organization_service.delete_one(first.id)
    assert api.get(f"/organizations/{first.id}/referrals-count").json() == {"count": 2}

    assert api.get(f"/organizations/{uuid4()}/referrals-count").status_code == 404
    assert api.get("/organizations/not-a-uuid/referrals-count").status_code == 422
