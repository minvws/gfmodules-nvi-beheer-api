import configparser
import os
from enum import Enum
from typing import Any

from gfmodules.logging import ConfigLogging as GFConfigLogging
from gfmodules.logging.ini import split_comma_separated
from pydantic import BaseModel, Field, SecretStr, ValidationError, field_validator

from app.db.types.external_id_type import StorageFormat

_PATH = "app.conf"
_ENVIRONMENT_CONFIG_PATH_NAME = "FASTAPI_CONFIG_PATH"
_CONFIG = None


class LogLevel(str, Enum):
    debug = "debug"
    info = "info"
    warning = "warning"
    error = "error"
    critical = "critical"


class ConfigApp(BaseModel):
    loglevel: LogLevel = Field(default=LogLevel.info)
    # How organization and certificate identifiers are written to the shared admin schema: bare (12345678) for
    # as long as components that only read bare identifiers may run (NVI before v0.2.10, nvi-beheer-api before
    # v0.2.3), typed (ura:12345678) after that. Both forms are always read.
    external_id_storage: StorageFormat = Field(default=StorageFormat.BARE)


class ConfigLogging(GFConfigLogging):
    _split_console_streams = field_validator("console_streams", mode="before")(split_comma_separated())
    _split_syslog_streams = field_validator("syslog_streams", mode="before")(split_comma_separated())


class ConfigDatabase(BaseModel):
    # SecretStr so the DSN password never appears in reprs or logs
    dsn: SecretStr
    create_tables: bool = Field(default=False)
    retry_backoff: list[float] = Field(default=[0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 4.8, 6.4, 10.0])
    pool_size: int = Field(default=5, ge=0, lt=100)
    max_overflow: int = Field(default=10, ge=0, lt=100)
    pool_pre_ping: bool = Field(default=False)
    pool_recycle: int = Field(default=3600, ge=0)

    _split_retry_backoff = field_validator("retry_backoff", mode="before")(split_comma_separated(float))


class ConfigUvicorn(BaseModel):
    swagger_enabled: bool = Field(default=False)
    docs_url: str = Field(default="/docs")
    redoc_url: str = Field(default="/redoc")
    document_gf_headers: bool = Field(default=False)
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8502, gt=0, lt=65535)
    reload: bool = Field(default=True)
    reload_delay: float = Field(default=1)
    reload_dirs: list[str] = Field(default=["app"])
    use_ssl: bool = Field(default=False)
    ssl_base_dir: str | None = None
    ssl_cert_file: str | None = None
    ssl_key_file: str | None = None
    root_path: str = Field(default="")


class ConfigTelemetry(BaseModel):
    enabled: bool = Field(default=False)
    endpoint: str | None = None
    service_name: str | None = None
    tracer_name: str | None = None


class ConfigStats(BaseModel):
    enabled: bool = Field(default=False)
    host: str | None = None
    port: int | None = None
    module_name: str | None = None


class Config(BaseModel):
    app: ConfigApp
    logging: ConfigLogging = Field(default_factory=ConfigLogging)
    database: ConfigDatabase
    telemetry: ConfigTelemetry
    stats: ConfigStats
    uvicorn: ConfigUvicorn


def read_ini_file(path: str) -> Any:
    ini_data = configparser.ConfigParser()
    ini_data.read(path)

    ret = {}
    for section in ini_data.sections():
        ret[section] = dict(ini_data[section])
        remove_empty_values(ret[section])
    return ret


def remove_empty_values(section: dict[str, Any]) -> None:
    for key in list(section.keys()):
        if section[key] == "":
            del section[key]


def reset_config() -> None:
    global _CONFIG
    _CONFIG = None


def set_config(config: Config) -> None:
    global _CONFIG
    _CONFIG = config


def get_config(path: str | None = None) -> Config:
    global _CONFIG

    if _CONFIG is not None:
        return _CONFIG

    if path is None:
        path = os.environ.get(_ENVIRONMENT_CONFIG_PATH_NAME) or _PATH

    # To be inline with other python code, we use INI-type files for configuration. Since this isn't
    # a standard format for pydantic, we need to do some manual parsing first.
    ini_data = read_ini_file(path)

    try:
        _CONFIG = Config.model_validate(ini_data)
    except ValidationError as e:
        # pydantic's message embeds the rejected input, which can be a whole config section including the DSN
        # password. Re-raise without it, and without chaining, so the startup traceback cannot print it either.
        raise ConfigError(f"Configuration validation error: {describe_validation_error(e)}") from None

    return _CONFIG


class ConfigError(Exception):
    """The configuration failed validation. The message names fields and reasons, never values."""


def describe_validation_error(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in exc.errors(include_input=False, include_url=False, include_context=False)
    )
