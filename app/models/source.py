from collections import Counter
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.db.models.source import SourceEntity
from app.models.base import CommonModel


class SourceFields(BaseModel):
    source_id: str
    name: str

    def into_entity(self, organization_id: UUID | None = None) -> SourceEntity:
        source = SourceEntity(source_id=self.source_id, name=self.name)
        if organization_id:
            source.organization_id = organization_id

        return source


class SourceCreate(SourceFields):
    pass


def validate_unique_source_ids(sources: list[SourceCreate] | None) -> list[SourceCreate] | None:
    if sources:
        source_id_counts = Counter(source.source_id for source in sources)
        duplicate_source_ids = [source_id for source_id, count in source_id_counts.items() if count > 1]
        if duplicate_source_ids:
            raise ValueError(f"Duplicate source_id values: {' '.join(duplicate_source_ids)}")

    return sources


class SourceUpdateRequest(SourceFields):
    pass


class SourceUpdate(SourceUpdateRequest):
    id: UUID

    @classmethod
    def from_entity(cls, entity: SourceEntity) -> Self:
        return cls(id=entity.id, source_id=entity.source_id, name=entity.name)


class SourceQueryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str | None = None
    name: str | None = None


class Source(SourceFields, CommonModel):
    organization_id: UUID
    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_entity(cls, entity: SourceEntity) -> Self:
        return cls(
            id=entity.id,
            organization_id=entity.organization_id,
            source_id=entity.source_id,
            name=entity.name,
            created_at=entity.created_at,
            modified_at=entity.modified_at,
            deleted_at=entity.deleted_at,
        )
