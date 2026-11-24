from fastapi import HTTPException
from starlette.responses import JSONResponse
from .settings import settings


class RequestSizeLimit:
    """Limit declared and streamed bodies, including multipart before disk spooling."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        limit = (settings().upload_mb + 1) * 1024 * 1024
        headers = dict(scope['headers'])
        try:
            length = int(headers.get(b'content-length', b'0'))
            if length < 0:
                raise ValueError()
        except ValueError:
            return await JSONResponse({'error': 'Content-Length 不合法'}, status_code=400)(scope, receive, send)
        if length > limit:
            return await JSONResponse({'error': '请求体超过限额'}, status_code=413)(scope, receive, send)
        total = 0
        async def limited_receive():
            nonlocal total
            message = await receive()
            if message['type'] == 'http.request':
                total += len(message.get('body', b''))
                if total > limit:
                    raise HTTPException(413, '请求体超过限额')
            return message
        return await self.app(scope, limited_receive, send)
