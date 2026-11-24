from pathlib import Path
from uuid import UUID
from typing import Literal
from fastapi import Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, Response
from pydantic import Field
from . import db
from .security import authenticate, admin
from .schemas import Input

class Entry(Input):
    kind: Literal['startup', 'area', 'faq', 'briefing']
    team: str | None = Field(default=None, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=12000)
    position: int = Field(ge=0, le=999)
    enabled: bool = True

def register(app):
    @app.get('/', include_in_schema=False)
    @app.get('/admin', include_in_schema=False)
    def console():
        return FileResponse(Path(__file__).with_name('console.html'))

    @app.get('/v1/exhibit/entries/{entry_id}', summary='读取讲解词及音频地址')
    def detail(entry_id: UUID,user=Depends(authenticate)):
        user.require('read','exhibition')
        row=db.one('SELECT id,kind,title,team,content,position,audio_type,audio_status FROM exhibit_entries WHERE id=%s AND (enabled OR %s)',(entry_id,user.admin))
        if not row:
            raise HTTPException(404,'内容不存在')
        row['audio_url']=f'/v1/exhibit/{entry_id}/audio' if row['audio_type'] and row['audio_status'] in (None,'ready') else None
        return row

    @app.get('/v1/exhibit')
    def manifest(user=Depends(authenticate)):
        user.require('read', 'exhibition')
        return db.many("""SELECT id,kind,title,content,position,team,audio_status,audio_type FROM exhibit_entries
                       WHERE enabled ORDER BY position,id""")

    @app.get('/v1/admin/exhibit')
    def entries(user=Depends(admin)):
        return db.many('SELECT id,kind,title,content,position,team,audio_status,audio_error,enabled,audio_type FROM exhibit_entries ORDER BY position,id')

    @app.put('/v1/admin/exhibit/{entry_id}')
    def save(entry_id: UUID, body: Entry, user=Depends(admin)):
        with db.connection() as c:
            c.execute('SELECT pg_advisory_xact_lock(73629143)')
            if not body.content.strip() or (body.kind=='briefing' and not (body.team or '').strip()):
                raise HTTPException(422,'请填写讲解词及微宣讲所属班组')
            if body.kind=='startup' and c.execute("SELECT id FROM exhibit_entries WHERE kind='startup' AND id<>%s",(entry_id,)).fetchone():
                raise HTTPException(409,'已有开机播报，请编辑现有条目')
            if body.kind == 'faq' and c.execute("SELECT count(*) n FROM exhibit_entries WHERE kind='faq' AND id<>%s",(entry_id,)).fetchone()['n'] >= 50:
                raise HTTPException(409,'标准问答最多 50 条')
            c.execute("""INSERT INTO exhibit_entries(id,kind,title,content,position,enabled,team) VALUES(%s,%s,%s,%s,%s,%s,%s)
                      ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,title=excluded.title,content=excluded.content,
                      position=excluded.position,enabled=excluded.enabled,team=excluded.team""",(entry_id,body.kind,body.title,body.content,body.position,body.enabled,body.team.strip() if body.kind=="briefing" else None))
        return {'id':entry_id}

    @app.delete('/v1/admin/exhibit/{entry_id}')
    def remove(entry_id: UUID,user=Depends(admin)):
        if not db.execute('DELETE FROM exhibit_entries WHERE id=%s',(entry_id,)):
            raise HTTPException(404,'内容不存在')
        return {'deleted':True}

    @app.post('/v1/admin/exhibit/{entry_id}/audio')
    def attach(entry_id: UUID,file: UploadFile=File(...),user=Depends(admin)):
        types={'mp3':'audio/mpeg','wav':'audio/wav','ogg':'audio/ogg','m4a':'audio/mp4'}
        mime=types.get((file.filename or '').split('.')[-1].lower())
        data=file.file.read(10*1024*1024+1)
        if not mime or not data or len(data)>10*1024*1024:
            raise HTTPException(422,'支持 MP3/WAV/OGG/M4A，最大 10 MiB')
        if not db.execute('UPDATE exhibit_entries SET audio=%s,audio_type=%s WHERE id=%s AND audio_status IS NULL',(data,mime,entry_id)):
            raise HTTPException(404,'内容不存在')
        return {'saved':True}

    @app.get('/v1/exhibit/{entry_id}/audio')
    def audio(entry_id: UUID,user=Depends(authenticate)):
        user.require('read','exhibition')
        row=db.one('SELECT audio_status,audio,audio_type FROM exhibit_entries WHERE id=%s AND (enabled OR %s)',(entry_id,user.admin))
        if row and row['audio_status']=='ready':
            from .narration import DIRECTORY
            path=DIRECTORY / f'{entry_id}.wav'
            if not path.is_file():
                raise HTTPException(503,'本地 WAV 文件缺失')
            return FileResponse(path,media_type='audio/wav')
        if row and row['audio_status']:
            raise HTTPException(409,'音频尚未就绪')
        if not row or not row['audio']:
            raise HTTPException(404,'无录音')
        return Response(bytes(row['audio']),media_type=row['audio_type'])
