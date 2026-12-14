"""Shared test doubles for the tenant registry."""

from __future__ import annotations


class FakePipeline:
    def __init__(self, redis):
        self.redis = redis
        self.ops = []

    def delete(self, *keys):
        self.ops.append(("delete", keys))
        return self

    def sadd(self, key, *values):
        self.ops.append(("sadd", (key, values)))
        return self

    def srem(self, key, *values):
        self.ops.append(("srem", (key, values)))
        return self

    def rename(self, src, dst):
        self.ops.append(("rename", (src, dst)))
        return self

    async def execute(self):
        for op, args in self.ops:
            if op == "delete":
                for key in args:
                    self.redis.hashes.pop(key, None)
                    self.redis.kv.pop(key, None)
                    self.redis.sets.pop(key, None)
            elif op == "sadd":
                key, values = args
                self.redis.sets.setdefault(key, set()).update(values)
            elif op == "srem":
                key, values = args
                self.redis.sets.setdefault(key, set()).difference_update(values)
            elif op == "rename":
                src, dst = args
                if src in self.redis.sets:
                    self.redis.sets[dst] = self.redis.sets.pop(src)
                if src in self.redis.hashes:
                    self.redis.hashes[dst] = self.redis.hashes.pop(src)
                if src in self.redis.kv:
                    self.redis.kv[dst] = self.redis.kv.pop(src)
        self.ops.clear()
        return [True]


class FakeRedis:
    """Tiny in-memory Redis subset used by the registry, queue and admin routes."""

    def __init__(self):
        self.hashes: dict[str, dict] = {}
        self.kv: dict[str, str] = {}
        self.sets: dict[str, set] = {}
        self.expirations: dict[str, int] = {}
        self.lists: dict[str, list] = {}
        self.published: list[tuple] = []

    # hashes
    async def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    async def hset(self, key, mapping=None):
        target = self.hashes.setdefault(key, {})
        for field, value in (mapping or {}).items():
            target[field] = str(value)
        return len(mapping or {})

    # strings
    async def get(self, key):
        return self.kv.get(key)

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self.kv:
            return None
        self.kv[key] = str(value)
        if ex:
            self.expirations[key] = int(ex)
        return True

    async def delete(self, *keys):
        count = 0
        for key in keys:
            for store in (self.hashes, self.kv, self.sets, self.expirations):
                if key in store:
                    store.pop(key, None)
                    count += 1
        return count

    async def expire(self, key, ttl):
        self.expirations[key] = int(ttl)
        return True

    # sets
    async def smembers(self, key):
        return set(self.sets.get(key, set()))

    async def sadd(self, key, *values):
        target = self.sets.setdefault(key, set())
        before = len(target)
        target.update(str(v) for v in values)
        return len(target) - before

    async def srem(self, key, *values):
        target = self.sets.get(key, set())
        before = len(target)
        target.difference_update(str(v) for v in values)
        return before - len(target)

    async def scard(self, key):
        return len(self.sets.get(key, set()))

    # lists
    async def rpush(self, key, *values):
        target = self.lists.setdefault(key, [])
        target.extend(str(v) for v in values)
        return len(target)

    async def lpush(self, key, *values):
        target = self.lists.setdefault(key, [])
        for value in values:
            target.insert(0, str(value))
        return len(target)

    async def lpop(self, key):
        if not self.lists.get(key):
            return None
        return self.lists[key].pop(0)

    async def llen(self, key):
        return len(self.lists.get(key, []))

    async def setex(self, key, ttl, value):
        self.kv[key] = str(value)
        return True

    async def incr(self, key, amount=1):
        current = int(self.kv.get(key, 0))
        current += int(amount)
        self.kv[key] = str(current)
        return current

    async def publish(self, channel, message):
        self.published.append((channel, message))
        return 1

    def pipeline(self):
        return FakePipeline(self)


class CountingMemoryRepository:
    """Delegating wrapper that counts repository reads."""

    durable = True

    def __init__(self, inner):
        self.inner = inner
        self.config_reads = 0
        self.detail_reads = 0

    async def get_config(self, client_id):
        self.config_reads += 1
        return await self.inner.get_config(client_id)

    async def get_detail(self, client_id):
        self.detail_reads += 1
        return await self.inner.get_detail(client_id)

    def __getattr__(self, name):
        return getattr(self.inner, name)
