import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from . import db
from .settings import settings

bearer = HTTPBearer(auto_error=False)
_buckets = {}
_lock = threading.Lock()


@dataclass
class Principal:
    admin: bool
    namespace: str | None
    scopes: list[str]

    def require(self, scope: str, namespace: str | None = None):
        if self.admin:
            return
        if scope not in self.scopes or (namespace is not None and namespace != self.namespace):
            raise HTTPException(403, 'API Key 权限不足')


def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not credentials:
        raise HTTPException(401, '需要 Bearer API Key')
    key = credentials.credentials
    digest = hashlib.sha256(key.encode()).hexdigest()
    if settings().admin_key and secrets.compare_digest(key, settings().admin_key):
        principal = Principal(True, None, [])
    else:
        row = db.one('SELECT * FROM rag_keys WHERE digest=%s AND enabled=true', (digest,))
        if not row:
            raise HTTPException(401, 'API Key 无效或已撤销')
        principal = Principal(False, row['namespace'], row['scopes'])
    minute = int(time.time() // 60)
    with _lock:
        if len(_buckets) > 10000:
            _buckets.clear()
        old_minute, count = _buckets.get(digest, (minute, 0))
        count = count + 1 if old_minute == minute else 1
        _buckets[digest] = (minute, count)
        if count > settings().rate_limit_per_minute:
            raise HTTPException(429, '请求频率超限', headers={'Retry-After': '60'})
    return principal


def admin(principal: Principal = Depends(authenticate)):
    if not principal.admin:
        raise HTTPException(403, '仅管理员可操作')
    return principal
