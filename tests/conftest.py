from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import gfmodules.logging as gflog
import pytest
from fastapi.testclient import TestClient
from gfmodules.logging import ConfigLogging
from gfmodules.logging.testing import reset_for_tests
from pydantic import SecretStr
from sqlalchemy import func, insert, select, text

from app.application import setup_fastapi
from app.config import ConfigDatabase
from app.container import (
    get_client_certificate_service,
    get_client_service,
    get_client_source_service,
    get_org_certificate_service,
    get_organization_referral_service,
    get_organization_service,
    get_organization_source_service,
)
from app.db.db import Database
from app.db.models.certificate import CertificateEntity
from app.db.models.client import ClientEntity
from app.db.models.organization import OrganizationEntity
from app.db.models.referral import referrals
from app.db.models.source import SourceEntity
from app.db.repository.certificate import CertificateRepository
from app.db.repository.client import ClientRepository
from app.db.repository.organization import OrganizationRepository
from app.db.repository.scope import ScopeRepository
from app.db.repository.source import SourceRepository
from app.db.types.external_id_type import StorageFormat, configure_storage_format
from app.logging.events import Log
from app.models.certificates import CertificateCreate
from app.models.client import ClientCreate
from app.models.external_id import ExternalId, UraExternalId
from app.models.organization import OrganizationCreate
from app.models.scopes import AuthorizationScope
from app.models.source import SourceCreate
from app.services.certificate.client_certificate import ClientCertificateService
from app.services.certificate.organization_certificate import OrganizationCertificateService
from app.services.client import ClientService
from app.services.organization import OrganizationService
from app.services.organization_referrals import OrganizationReferralService
from app.services.scopes.client_scopes import ClientScopesService
from app.services.scopes.org_scopes import OrganizationScopesService
from app.services.source.client_source import ClientSourceService
from app.services.source.organization_source import OrganizationSourceService

TEST_OIN = ExternalId("oin:00000099000000001000")
TEST_EXTERNAL_ID = UraExternalId("ura:12345678")
TEST_ORG_NAME = "Test Organization"
TEST_SCOPES = [
    AuthorizationScope("nvi:create"),
    AuthorizationScope("nvi:read"),
    AuthorizationScope("nvi:delete"),
    AuthorizationScope("nvi:localize"),
]
TEST_CLIENT_NAME = "Test Client"
TEST_SOURCE_ID = "source-001"
TEST_SOURCE_NAME = "test-source-1"
TEST_DOMAIN = "example.com"
VALID_OIN = TEST_OIN
FIXED_CREATED_AT = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)

SECOND_EXTERNAL_ID = UraExternalId("ura:87654321")
SECOND_ORG_NAME = "Second Test Organization"
SECOND_SCOPES = [AuthorizationScope("nvi:create"), AuthorizationScope("nvi:localize")]
SECOND_OIN = ExternalId("oin:00000099000000002000")
SECOND_DOMAIN = "Other-Domain"
SECOND_CLIENT_NAME = "Test Client 2"
SECOND_SOURCE_ID = "source-002"
SECOND_SOURCE_NAME = "test-source-2"


@pytest.fixture(autouse=True)
def logging_catalogue() -> Generator[None, Any, None]:
    gflog.configure(
        config=ConfigLogging(console_streams=["debug"], access_logs=True),
        loglevel="DEBUG",
        catalogue=Log,
        strict_fields=True,
    )
    try:
        yield
    finally:
        reset_for_tests()


@pytest.fixture(params=[StorageFormat.BARE, StorageFormat.TYPED], ids=["store-bare", "store-typed"])
def storage_format(request: pytest.FixtureRequest) -> Generator[StorageFormat, Any, None]:
    """Every test that uses the database runs with both ways of storing external ids."""
    configure_storage_format(request.param)
    try:
        yield request.param
    finally:
        configure_storage_format(StorageFormat.BARE)


@pytest.fixture
def database(storage_format: StorageFormat) -> Generator[Database, Any, None]:
    config_database = ConfigDatabase(dsn=SecretStr("sqlite:///:memory:"), retry_backoff=[])
    db = Database(config_database=config_database)
    db.generate_tables()
    referrals.create(db.engine)
    # setup system scopes
    stmt = text("INSERT INTO admin.scopes (name) VALUES ('CREATE'), ('DELETE'),('READ'),('LOCALIZE');")
    with db.get_db_session() as session:
        session.session.execute(stmt)
        session.commit()

    with db.get_db_session() as session:
        session.session.execute(text("PRAGMA foreign_keys=ON"))

    yield db
    db.engine.dispose()


@pytest.fixture
def scope_repository(database: Database) -> ScopeRepository:
    return ScopeRepository(db_session=database.get_db_session())


@pytest.fixture
def organization_repository(database: Database) -> OrganizationRepository:
    return OrganizationRepository(db_session=database.get_db_session())


@pytest.fixture
def client_repository(database: Database) -> ClientRepository:
    return ClientRepository(db_session=database.get_db_session())


@pytest.fixture
def certificate_repository(database: Database) -> CertificateRepository:
    return CertificateRepository(db_session=database.get_db_session())


@pytest.fixture
def source_repository(database: Database) -> SourceRepository:
    return SourceRepository(db_session=database.get_db_session())


@pytest.fixture
def organization_service(database: Database) -> OrganizationService:
    return OrganizationService(database)


@pytest.fixture
def organization_referral_service(database: Database) -> OrganizationReferralService:
    return OrganizationReferralService(database)


def insert_referrals(database: Database, organization_id: UUID, amount: int) -> None:
    with database.get_db_session(commit=True) as session:
        session.execute(
            insert(referrals).values([{"id": uuid4(), "organization_id": organization_id} for _ in range(amount)])
        )


def count_referrals(database: Database, organization_id: UUID) -> int:
    stmt = select(func.count()).select_from(referrals).where(referrals.c.organization_id == organization_id)
    with database.get_db_session() as session:
        return int(session.execute(stmt).scalar_one())


@pytest.fixture
def client_service(
    database: Database,
) -> ClientService:
    return ClientService(database)


@pytest.fixture
def organization_certificate_service(database: Database) -> OrganizationCertificateService:
    return OrganizationCertificateService(database)


@pytest.fixture
def client_certificate_service(database: Database) -> ClientCertificateService:
    return ClientCertificateService(database)


@pytest.fixture
def organization_source_service(database: Database) -> OrganizationSourceService:
    return OrganizationSourceService(database)


@pytest.fixture
def client_source_service(database: Database) -> ClientSourceService:
    return ClientSourceService(database)


@pytest.fixture
def org_scopes_service(database: Database) -> OrganizationScopesService:
    return OrganizationScopesService(database)


@pytest.fixture
def client_scopes_service(database: Database) -> ClientScopesService:
    return ClientScopesService(database)


@pytest.fixture
def organization_entity() -> OrganizationEntity:
    return OrganizationEntity(external_id=TEST_EXTERNAL_ID, name=TEST_ORG_NAME)


@pytest.fixture
def client_entity() -> ClientEntity:
    return ClientEntity(name=TEST_CLIENT_NAME, description="Test description")


@pytest.fixture
def certificate_entity() -> CertificateEntity:
    return CertificateEntity(organization_identifier=TEST_OIN, domain="example.com")


@pytest.fixture
def source_entity() -> SourceEntity:
    return SourceEntity(source_id=TEST_SOURCE_ID, name="Source Example")


@pytest.fixture
def cert_create_dto_1() -> CertificateCreate:
    return CertificateCreate(organization_identifier=TEST_OIN, domain=TEST_DOMAIN)


@pytest.fixture
def cert_create_dto_2() -> CertificateCreate:
    return CertificateCreate(organization_identifier=SECOND_OIN, domain=SECOND_DOMAIN)


@pytest.fixture
def source_create_dto_1() -> SourceCreate:
    return SourceCreate(source_id=TEST_SOURCE_ID, name=TEST_SOURCE_NAME)


@pytest.fixture
def source_create_dto_2() -> SourceCreate:
    return SourceCreate(source_id=SECOND_SOURCE_ID, name=SECOND_SOURCE_NAME)


@pytest.fixture
def client_create_dto_1(
    cert_create_dto_1: CertificateCreate, source_create_dto_1: SourceCreate, source_create_dto_2: SourceCreate
) -> ClientCreate:
    return ClientCreate(
        name=TEST_CLIENT_NAME,
        scopes=[AuthorizationScope("nvi:create"), AuthorizationScope("nvi:read")],
        certificates=[cert_create_dto_1],
        sources=[source_create_dto_1, source_create_dto_2],
    )


@pytest.fixture
def org_create_dto_1(
    cert_create_dto_1: CertificateCreate,
    cert_create_dto_2: CertificateCreate,
    source_create_dto_1: SourceCreate,
    client_create_dto_1: ClientCreate,
    source_create_dto_2: SourceCreate,
) -> OrganizationCreate:
    return OrganizationCreate(
        external_id=TEST_EXTERNAL_ID,
        name=TEST_ORG_NAME,
        scopes=TEST_SCOPES,
        certificates=[cert_create_dto_1, cert_create_dto_2],
        sources=[source_create_dto_1, source_create_dto_2],
        clients=[client_create_dto_1],
    )


@pytest.fixture
def org_create_dto_2() -> OrganizationCreate:
    return OrganizationCreate(
        external_id=SECOND_EXTERNAL_ID,
        name=SECOND_ORG_NAME,
        scopes=SECOND_SCOPES,
        sources=[SourceCreate(source_id="source-3", name="third-source")],
        certificates=[CertificateCreate(organization_identifier=SECOND_OIN, domain=SECOND_DOMAIN)],
        clients=[
            ClientCreate(
                name=SECOND_CLIENT_NAME,
                scopes=[AuthorizationScope("nvi:localize")],
                sources=[SourceCreate(source_id="source-3", name="third-source")],
            )
        ],
    )


@pytest.fixture
def mock_client_service() -> MagicMock:
    return MagicMock(spec=ClientService)


@pytest.fixture
def api(
    organization_service: OrganizationService,
    client_service: ClientService,
    organization_certificate_service: OrganizationCertificateService,
    organization_source_service: OrganizationSourceService,
    client_certificate_service: ClientCertificateService,
    client_source_service: ClientSourceService,
    organization_referral_service: OrganizationReferralService,
) -> TestClient:
    app = setup_fastapi()
    app.dependency_overrides[get_client_service] = lambda: client_service
    app.dependency_overrides[get_organization_service] = lambda: organization_service
    app.dependency_overrides[get_org_certificate_service] = lambda: organization_certificate_service
    app.dependency_overrides[get_organization_source_service] = lambda: organization_source_service
    app.dependency_overrides[get_client_certificate_service] = lambda: client_certificate_service
    app.dependency_overrides[get_client_source_service] = lambda: client_source_service
    app.dependency_overrides[get_organization_referral_service] = lambda: organization_referral_service
    return TestClient(app)
