"""Call state in Redis (ADR-006) and the per-call decision stream the console watches.

Keys carry the tenant, so a console user can only ever read their own tenant's calls:
  call:{tenant}:{conversation}       CallState JSON, 24 h TTL
  decisions:{tenant}:{conversation}  Redis stream of decision records, 24 h TTL
"""

import json
from typing import Any

from redis.asyncio import Redis

from voice_orchestrator.contracts import CallState

TTL_SECS = 24 * 3600
STREAM_MAXLEN = 500


def state_key(tenant_id: str, conversation_id: str) -> str:
    return f"call:{tenant_id}:{conversation_id}"


def stream_key(tenant_id: str, conversation_id: str) -> str:
    return f"decisions:{tenant_id}:{conversation_id}"


def qual_stream_key(tenant_id: str) -> str:
    return f"qual:{tenant_id}"


class CallStore:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def get(self, tenant_id: str, conversation_id: str) -> CallState | None:
        raw = await self.redis.get(state_key(tenant_id, conversation_id))
        return None if raw is None else CallState.model_validate_json(raw)

    async def put(self, state: CallState) -> None:
        await self.redis.set(
            state_key(state.tenant_id, state.conversation_id),
            state.model_dump_json(),
            ex=TTL_SECS,
        )

    async def publish_stream(self, key: str, record: dict[str, Any]) -> str:
        entry_id = await self.redis.xadd(
            key, {"data": json.dumps(record, default=str)}, maxlen=STREAM_MAXLEN, approximate=True
        )
        await self.redis.expire(key, TTL_SECS)
        return entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id)

    async def read_stream(
        self, key: str, after: str, block_ms: int
    ) -> list[tuple[str, dict[str, Any]]]:
        """Records after stream id `after` ("0" = from the start), waiting up to block_ms.

        block_ms <= 0 returns at once (Redis treats BLOCK 0 as "wait forever").
        """
        block = block_ms if block_ms > 0 else None
        result = await self.redis.xread({key: after}, block=block, count=100)
        out: list[tuple[str, dict[str, Any]]] = []
        for _, entries in result or []:
            for entry_id, fields in entries:
                eid = entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id)
                data = fields.get(b"data", fields.get("data"))
                if isinstance(data, bytes):
                    data = data.decode()
                out.append((eid, json.loads(data)))
        return out

    async def publish(self, tenant_id: str, conversation_id: str, record: dict[str, Any]) -> str:
        return await self.publish_stream(stream_key(tenant_id, conversation_id), record)

    async def read(
        self, tenant_id: str, conversation_id: str, after: str, block_ms: int
    ) -> list[tuple[str, dict[str, Any]]]:
        return await self.read_stream(stream_key(tenant_id, conversation_id), after, block_ms)
