import json
import logging
from typing import Any, Optional
import redis.asyncio as aioredis
from app.config import settings

logger = logging.getLogger(__name__)


class InMemoryRedisMock:
    """In-memory fallback for local development or testing when Redis server is offline."""
    def __init__(self):
        self._data: dict[str, str] = {}
        self._lists: dict[str, list[str]] = {}

    async def get(self, name: str) -> Optional[str]:
        return self._data.get(name)

    async def set(self, name: str, value: Any, ex: Optional[int] = None) -> bool:
        self._data[name] = str(value)
        return True

    async def delete(self, *names: str) -> int:
        count = 0
        for k in names:
            if k in self._data:
                del self._data[k]
                count += 1
        return count

    async def ping(self) -> bool:
        return True

    async def rpush(self, name: str, *values: Any) -> int:
        if name not in self._lists:
            self._lists[name] = []
        for v in values:
            self._lists[name].append(str(v))
        return len(self._lists[name])

    async def lrange(self, name: str, start: int, end: int) -> list[str]:
        lst = self._lists.get(name, [])
        if end == -1:
            return lst[start:]
        return lst[start:end + 1]

    async def close(self):
        pass


class RedisClient:
    """Redis connection manager with seamless in-memory fallback."""
    def __init__(self):
        self._client: Optional[Any] = None
        self._is_mock = False

    async def connect(self):
        if settings.ENVIRONMENT in ["test", "development"]:
            self._client = InMemoryRedisMock()
            self._is_mock = True
            return

        try:
            client = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=0.5
            )
            await client.ping()
            self._client = client
            self._is_mock = False
        except Exception as e:
            logger.info(f"Using InMemoryRedisMock (Redis not active: {e})")
            self._client = InMemoryRedisMock()
            self._is_mock = True

    async def get_client(self):
        if self._client is None:
            await self.connect()
        return self._client

    async def ping(self) -> bool:
        if self._client is None:
            await self.connect()
        try:
            return await self._client.ping()
        except Exception:
            return False

    async def close(self):
        if self._client:
            await self._client.close()
            self._client = None


redis_manager = RedisClient()


async def get_redis():
    """Dependency helper for FastAPI endpoints."""
    return await redis_manager.get_client()
