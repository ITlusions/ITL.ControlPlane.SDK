"""
Base repository pattern for all resource providers

Provides common CRUD operations for SQLAlchemy ORM models.
"""

import logging
from abc import ABC, abstractmethod
from typing import Generic, List, Optional, Type, TypeVar
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")

logger = logging.getLogger(__name__)


class BaseRepository(ABC, Generic[T]):
    """
    Abstract base repository for CRUD operations on ORM models.
    
    Subclasses must specify the ORM model type via Generic[T].
    All resource entities must have: id, subscription_id, resource_group, name fields.
    """

    def __init__(self, session: AsyncSession, model_class: Type[T]):
        """Initialize with async session and ORM model class"""
        self.session = session
        self.model_class = model_class

    async def create(self, data: dict) -> T:
        """Create and persist a new entity"""
        entity = self.model_class(**data)
        self.session.add(entity)
        await self.session.commit()
        await self.session.refresh(entity)
        logger.info(
            f"Created {self.model_class.__name__}: {entity.id}",
            extra={"entity_id": str(entity.id), "entity_type": self.model_class.__name__}
        )
        return entity

    async def get_by_id(self, entity_id: UUID) -> Optional[T]:
        """Retrieve entity by ID"""
        stmt = select(self.model_class).where(self.model_class.id == entity_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_subscription(
        self, subscription_id: str, resource_group: str
    ) -> List[T]:
        """List all entities in a resource group"""
        stmt = select(self.model_class).where(
            (self.model_class.subscription_id == subscription_id)
            & (self.model_class.resource_group == resource_group)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def update(self, entity_id: UUID, data: dict) -> Optional[T]:
        """Update entity with provided fields"""
        entity = await self.get_by_id(entity_id)
        if not entity:
            return None

        for key, value in data.items():
            if hasattr(entity, key):
                setattr(entity, key, value)

        await self.session.commit()
        await self.session.refresh(entity)
        logger.info(
            f"Updated {self.model_class.__name__}: {entity_id}",
            extra={"entity_id": str(entity_id), "entity_type": self.model_class.__name__}
        )
        return entity

    async def delete(self, entity_id: UUID) -> bool:
        """Delete entity by ID"""
        entity = await self.get_by_id(entity_id)
        if not entity:
            return False

        await self.session.delete(entity)
        await self.session.commit()
        logger.info(
            f"Deleted {self.model_class.__name__}: {entity_id}",
            extra={"entity_id": str(entity_id), "entity_type": self.model_class.__name__}
        )
        return True

    async def list_by_owner(self, owner_id: str) -> List[T]:
        """List all entities owned by a user (if model has owner_id field)"""
        if not hasattr(self.model_class, "owner_id"):
            raise NotImplementedError(f"{self.model_class.__name__} does not have owner_id field")

        stmt = select(self.model_class).where(self.model_class.owner_id == owner_id)
        result = await self.session.execute(stmt)
        return result.scalars().all()
