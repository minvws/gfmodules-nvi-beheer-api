from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.db.models.certificate import CertificateEntity
from app.db.models.client import ClientEntity
from app.db.models.organization import OrganizationEntity
from app.db.models.source import SourceEntity
from app.db.repository.contexts.organization_context import OrganizationQueryContext
from app.db.repository.organization import OrganizationRepository
from app.exceptions import (
    ConflictError,
    EntityHasActiveMembersError,
    ForbiddenOperationError,
    RecordNotFoundError,
    ScopesNotGrantedError,
)
from app.models.certificates import CertificateCreate
from app.models.client import ClientCreate
from app.models.external_id import ExternalId
from app.models.organization import OrganizationCreate, OrganizationQueryParams, OrganizationUpdate
from app.models.scopes import AuthorizationScope
from app.models.source import SourceCreate
from app.services.certificate.organization_certificate import OrganizationCertificateService
from app.services.client import ClientService
from app.services.organization import OrganizationService
from app.services.source.organization_source import OrganizationSourceService
from tests.conftest import (
    SECOND_EXTERNAL_ID,
    TEST_CLIENT_NAME,
    TEST_DOMAIN,
    TEST_EXTERNAL_ID,
    TEST_OIN,
    TEST_ORG_NAME,
    TEST_SCOPES,
    TEST_SOURCE_ID,
    TEST_SOURCE_NAME,
)


def test_create_one_should_succeed(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
) -> None:
    actual = organization_service.create_one(org_create_dto_1)

    assert actual.external_id == org_create_dto_1.external_id
    assert actual.name == org_create_dto_1.name
    assert actual.scopes is not None
    assert org_create_dto_1.scopes is not None
    assert set(actual.scopes) == set(org_create_dto_1.scopes)
    assert actual.created_at is not None


@pytest.mark.parametrize(
    "dto",
    [
        # org with sources and certificates
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
        # org with sources and certs and plain client
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                )
            ],
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
        # org with sources, certs and client with only certs
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                    certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
                )
            ],
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
        # org with sources and certs and client with sources
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                    sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
                )
            ],
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
        # org complete and client complete
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                    sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
                    certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
                )
            ],
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
    ],
)
def test_create_one_should_succeed_with_different_variattions_of_complex_object(
    organization_service: OrganizationService,
    organization_certificate_service: OrganizationCertificateService,
    organization_source_service: OrganizationSourceService,
    client_service: ClientService,
    dto: OrganizationCreate,
) -> None:
    actual = organization_service.create_one(dto)

    assert actual.id is not None
    assert isinstance(actual.id, UUID)
    assert actual.external_id == dto.external_id
    assert actual.name == dto.name
    if actual.scopes:
        assert dto.scopes is not None
        assert set(actual.scopes) == set(dto.scopes)

    if actual.certificates:
        for expected_org_cert in actual.certificates:
            actual_org_cert = organization_certificate_service.get_one(expected_org_cert.id, actual.id)
            assert expected_org_cert == actual_org_cert

    if actual.sources:
        for expected_org_src in actual.sources:
            actual_org_src = organization_source_service.get_one(actual.id, expected_org_src.id)
            assert expected_org_src == actual_org_src

    if actual.clients:
        for expected_client in actual.clients:
            actual_client = client_service.get_one(expected_client.id, actual.id)
            assert actual_client.id == expected_client.id
            if actual_client.scopes:
                assert expected_client.scopes is not None
                assert sorted(actual_client.scopes) == sorted(expected_client.scopes)

            assert actual_client.certificates == expected_client.certificates
            assert actual_client.sources == expected_client.sources


def test_create_one_should_allow_source_id_used_by_another_organization(
    organization_service: OrganizationService,
    organization_source_service: OrganizationSourceService,
    org_create_dto_1: OrganizationCreate,
    org_create_dto_2: OrganizationCreate,
) -> None:
    assert org_create_dto_1.sources is not None
    existing_source = org_create_dto_1.sources[0].model_copy()

    assert org_create_dto_2.sources is not None
    org_create_dto_2.sources.append(existing_source)
    org_1 = organization_service.create_one(org_create_dto_1)
    org_2 = organization_service.create_one(org_create_dto_2)

    assert org_1.sources is not None
    assert org_2.sources is not None
    source_1 = org_1.sources[0]
    source_2 = next(source for source in org_2.sources if source.source_id == existing_source.source_id)

    assert org_1.id != org_2.id
    assert source_1.source_id == source_2.source_id == existing_source.source_id
    assert source_1.id != source_2.id
    assert source_1.organization_id == org_1.id
    assert source_2.organization_id == org_2.id
    assert organization_source_service.get_one(org_1.id, source_1.id) == source_1
    assert organization_source_service.get_one(org_2.id, source_2.id) == source_2


def test_create_one_should_raise_when_client_scope_does_not_match_org(
    organization_service: OrganizationService,
) -> None:
    org_scopes = [AuthorizationScope("nvi:create"), AuthorizationScope("nvi:delete")]
    client_scope = [AuthorizationScope("nvi:read"), AuthorizationScope("nvi:localize")]
    dto = OrganizationCreate(
        external_id=TEST_EXTERNAL_ID,
        name=TEST_ORG_NAME,
        scopes=org_scopes,
        clients=[ClientCreate(name=TEST_CLIENT_NAME, scopes=client_scope)],
    )
    with pytest.raises(ScopesNotGrantedError):
        _ = organization_service.create_one(dto)


def test_create_one_should_reject_unknown_client_certificates_after_dto_mutation(
    organization_service: OrganizationService,
) -> None:
    dto = OrganizationCreate(
        external_id=TEST_EXTERNAL_ID,
        name=TEST_ORG_NAME,
        certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        clients=[ClientCreate(name=TEST_CLIENT_NAME)],
    )
    assert dto.clients is not None
    dto.clients[0].certificates = [
        CertificateCreate(organization_identifier=ExternalId("oin:00000099000000002000"), domain="other-domain")
    ]

    with pytest.raises(ForbiddenOperationError, match="Client certs are not allowed to be assigned"):
        organization_service.create_one(dto)

    assert organization_service.get_many(OrganizationQueryParams(external_id=TEST_EXTERNAL_ID)) == []


def test_create_one_should_reject_unknown_client_sources_after_dto_mutation(
    organization_service: OrganizationService,
) -> None:
    dto = OrganizationCreate(
        external_id=TEST_EXTERNAL_ID,
        name=TEST_ORG_NAME,
        sources=[SourceCreate(source_id="source-1", name="Source 1")],
        clients=[ClientCreate(name=TEST_CLIENT_NAME)],
    )
    assert dto.clients is not None
    dto.clients[0].sources = [SourceCreate(source_id="source-2", name="Source 2")]

    with pytest.raises(ForbiddenOperationError, match="Client sources are not allowed to be assigned"):
        organization_service.create_one(dto)

    assert organization_service.get_many(OrganizationQueryParams(external_id=TEST_EXTERNAL_ID)) == []


def test_get_one_should_succeed(
    organization_service: OrganizationService, org_create_dto_1: OrganizationCreate
) -> None:
    expected = organization_service.create_one(org_create_dto_1)

    actual = organization_service.get_one(expected.id)

    assert expected == actual


def test_get_one_should_raise_when_not_found(
    organization_service: OrganizationService, org_create_dto_1: OrganizationCreate
) -> None:
    dummy_id = uuid4()

    _ = organization_service.create_one(org_create_dto_1)

    with pytest.raises(RecordNotFoundError) as exc:
        _ = organization_service.get_one(dummy_id)

    assert f"Record {dummy_id} not found" in exc.value.message


def test_delete_one_should_succeed_and_perform_soft_delete(
    organization_service: OrganizationService,
    organization_repository: OrganizationRepository,
    org_create_dto_1: OrganizationCreate,
) -> None:
    org_create_dto_1.sources = None
    org_create_dto_1.clients = None
    org_create_dto_1.certificates = None
    org = organization_service.create_one(org_create_dto_1)

    organization_service.delete_one(org.id)

    with organization_repository.db_session:
        deleted_org = organization_repository.find(
            OrganizationQueryContext(external_id=org.external_id), include_deleted=True
        )

    assert org is not None
    assert deleted_org is not None
    assert deleted_org.deleted_at is not None


def delete_one_raises_when_not_found(
    organization_service: OrganizationService, org_create_dto_1: OrganizationCreate
) -> None:
    _ = organization_service.create_one(org_create_dto_1)

    with pytest.raises(RecordNotFoundError):
        organization_service.delete_one(uuid4())


@pytest.mark.parametrize(
    "dto",
    [
        # org with sources and certs
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
        # org with clients
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                )
            ],
        ),
        # org with sources, certs and clients
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                    certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
                )
            ],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
        # org with sources and clients
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                    sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
                )
            ],
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
        ),
        # org complete and client complete
        OrganizationCreate(
            external_id=TEST_EXTERNAL_ID,
            name=TEST_ORG_NAME,
            scopes=TEST_SCOPES,
            clients=[
                ClientCreate(
                    name=TEST_CLIENT_NAME,
                    description="some description",
                    scopes=TEST_SCOPES,
                    sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
                    certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
                )
            ],
            sources=[SourceCreate(source_id=TEST_SOURCE_ID, name="some name")],
            certificates=[CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)],
        ),
    ],
)
def test_delete_one_rejects_when_active_members_exist(
    organization_service: OrganizationService, dto: OrganizationCreate
) -> None:
    org = organization_service.create_one(dto)

    with pytest.raises(EntityHasActiveMembersError):
        organization_service.delete_one(org.id)


@pytest.mark.parametrize(
    "clients, certificates, sources, expected",
    [
        ([], [], [], None),
        ([ClientEntity(deleted_at=datetime.now(UTC))], [], [], None),
        ([ClientEntity(deleted_at=datetime.now(UTC)), ClientEntity()], [], [], "Clients"),
        ([], [CertificateEntity(deleted_at=datetime.now(UTC)), CertificateEntity()], [], "Certificates"),
        ([], [], [SourceEntity(deleted_at=datetime.now(UTC)), SourceEntity()], "Sources"),
    ],
)
def test_validate_org_for_delete_should_block_when_any_member_is_active(
    clients: list[ClientEntity],
    certificates: list[CertificateEntity],
    sources: list[SourceEntity],
    expected: str | None,
) -> None:
    org = OrganizationEntity(clients=clients, certificates=certificates, sources=sources)

    assert OrganizationService.validate_org_for_delete(org) == expected


def test_get_many_should_return_all(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    org_create_dto_2: OrganizationCreate,
) -> None:

    _ = organization_service.create_one(org_create_dto_1)
    _ = organization_service.create_one(org_create_dto_2)

    actual = organization_service.get_many(OrganizationQueryParams())

    assert len(actual) == 2


@pytest.mark.parametrize(
    "params",
    [
        OrganizationQueryParams(name=TEST_ORG_NAME),
        OrganizationQueryParams(external_id=TEST_EXTERNAL_ID),
        # only org_create_dto_1 has the following scopes
        OrganizationQueryParams(scopes=[AuthorizationScope("nvi:delete")]),
        OrganizationQueryParams(scopes=[AuthorizationScope("nvi:read")]),
        OrganizationQueryParams(cert_identifier=TEST_OIN),
        OrganizationQueryParams(cert_identifier=TEST_OIN, cert_domain=TEST_DOMAIN),
        OrganizationQueryParams(source_id=TEST_SOURCE_ID),
    ],
)
def test_get_many_should_filter_on_org_attr(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    org_create_dto_2: OrganizationCreate,
    params: OrganizationQueryParams,
) -> None:
    org = organization_service.create_one(org_create_dto_1)
    _ = organization_service.create_one(org_create_dto_2)

    expected = [organization_service.get_one(org.id)]
    actual = organization_service.get_many(params)

    assert expected == actual


@pytest.mark.parametrize(
    "params",
    [
        OrganizationQueryParams(cert_identifier=TEST_OIN),
        OrganizationQueryParams(cert_domain=TEST_DOMAIN),
        OrganizationQueryParams(cert_identifier=TEST_OIN, cert_domain=TEST_DOMAIN),
    ],
)
def test_get_many_should_filter_on_org_cert_params(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    org_create_dto_2: OrganizationCreate,
    params: OrganizationQueryParams,
) -> None:
    org = organization_service.create_one(org_create_dto_1)
    _ = organization_service.create_one(org_create_dto_2)

    expected = [organization_service.get_one(org.id)]
    actual = organization_service.get_many(params)

    assert expected == actual


@pytest.mark.parametrize(
    "params",
    [
        OrganizationQueryParams(source_id=TEST_SOURCE_ID),
        OrganizationQueryParams(source_name=TEST_SOURCE_NAME),
        OrganizationQueryParams(source_id=TEST_SOURCE_ID, source_name=TEST_SOURCE_NAME),
    ],
)
def test_get_many_should_filter_on_org_source_params(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    org_create_dto_2: OrganizationCreate,
    params: OrganizationQueryParams,
) -> None:
    org = organization_service.create_one(org_create_dto_1)
    _ = organization_service.create_one(org_create_dto_2)

    expected = [organization_service.get_one(org.id)]
    actual = organization_service.get_many(params)

    assert expected == actual


@pytest.mark.parametrize(
    "params",
    [
        OrganizationQueryParams(client_name=TEST_CLIENT_NAME),
        OrganizationQueryParams(client_cert_identifier=TEST_OIN),
        OrganizationQueryParams(client_cert_domain=TEST_DOMAIN),
        OrganizationQueryParams(client_cert_identifier=TEST_OIN, client_source_name=TEST_SOURCE_NAME),
        OrganizationQueryParams(client_source_id=TEST_SOURCE_ID),
        OrganizationQueryParams(client_source_name=TEST_SOURCE_NAME),
        OrganizationQueryParams(client_source_id=TEST_SOURCE_ID, client_source_name=TEST_SOURCE_NAME),
        OrganizationQueryParams(
            client_cert_identifier=TEST_OIN,
            client_cert_domain=TEST_DOMAIN,
            client_source_name=TEST_SOURCE_NAME,
            client_source_id=TEST_SOURCE_ID,
        ),
    ],
)
def test_get_many_should_filter_on_org_client_params(
    organization_service: OrganizationService,
    org_create_dto_1: OrganizationCreate,
    org_create_dto_2: OrganizationCreate,
    params: OrganizationQueryParams,
) -> None:
    org = organization_service.create_one(org_create_dto_1)
    _ = organization_service.create_one(org_create_dto_2)

    expected = [organization_service.get_one(org.id)]
    actual = organization_service.get_many(params)

    assert expected == actual


def test_update_one_should_succeed(
    organization_service: OrganizationService, org_create_dto_1: OrganizationCreate
) -> None:
    new_name = "org new name"
    new_external_id = SECOND_EXTERNAL_ID

    org = organization_service.create_one(org_create_dto_1)
    update_dto = OrganizationUpdate(external_id=new_external_id, name=new_name, scopes=TEST_SCOPES)
    actual = organization_service.update_one(org.id, update_dto)

    assert actual is not None
    assert actual.external_id == new_external_id
    assert actual.name == new_name
    assert actual.scopes is not None
    assert update_dto.scopes is not None
    assert sorted(actual.scopes) == sorted(update_dto.scopes)


def test_update_should_raise_when_org_has_clients_with_scopes(
    organization_service: OrganizationService, org_create_dto_1: OrganizationCreate
) -> None:
    assert org_create_dto_1.clients is not None
    org_create_dto_1.clients[0].scopes = TEST_SCOPES
    org = organization_service.create_one(org_create_dto_1)
    assert org.clients is not None
    client = org.clients[0]
    assert client.scopes is not None
    update_dto = OrganizationUpdate(external_id=SECOND_EXTERNAL_ID, name=org.name)

    with pytest.raises(ConflictError):
        _ = organization_service.update_one(org.id, update_dto)
