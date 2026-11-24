import hashlib
import json
import logging
import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID
from fastapi import FastAPI, Depends, File, Form, HTTPException, UploadFile, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from psycopg import IntegrityError
from psycopg.types.json import Jsonb
from . import db, knowledge, models, retrieval, schemas
from .security import Principal, authenticate, admin
from .settings import settings
from .middleware import RequestSizeLimit

Auth = Annotated[Principal, Depends(authenticate)]
Admin = Annotated[Principal, Depends(admin)]
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    if len(settings().admin_key) < 24:
        raise RuntimeError('RAG_ADMIN_KEY must contain at least 24 characters')
    db.migrate()
    yield
    db.close()


app = FastAPI(title='RAG Foundation API', version='1.0.0', lifespan=lifespan,
              description='独立 RAG 底座：多知识库、索引任务、混合召回、模型配置及智能体 API。')
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings().cors_origins.split(',') if o.strip()],
                   allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'], allow_headers=['Authorization', 'Content-Type'])
app.add_middleware(RequestSizeLimit)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    return JSONResponse(status_code=422, content={'error': '请求参数不合法',
                         'fields': [{'location': list(e['loc']), 'message': e['msg']} for e in error.errors()]})


@app.exception_handler(HTTPException)
async def api_error(request, error):
    return JSONResponse(status_code=error.status_code, content={'error': error.detail}, headers=error.headers)


@app.exception_handler(IntegrityError)
async def conflict(request, error):
    return JSONResponse(status_code=409, content={'error': '记录重复或仍被其他资源引用'})


@app.exception_handler(Exception)
async def unexpected(request, error):
    log.error('Unhandled API exception type=%s', type(error).__name__)
    return JSONResponse(status_code=500, content={'error': '内部服务异常，请按时间检查服务日志'})


@app.get('/health', tags=['health'])
def health():
    db.one('SELECT 1')
    return {'status': 'ok', 'version': '1.0.0'}


@app.post('/v1/admin/models', status_code=201, tags=['models'])
def create_model(body: schemas.ModelInput, principal: Admin):
    model_id = db.uid()
    data = body.model_dump()
    with db.connection() as conn:
        conn.execute('''INSERT INTO rag_models(id,name,kind,base_url,model,credential_env,parameters,enabled,fingerprint)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                   (model_id, body.name, body.kind, body.base_url, body.model, body.credential_env,
                    Jsonb(body.parameters), body.enabled, models.fingerprint(data)))
        models.save_key(conn, model_id, body.api_key)
        if body.system_prompt:
            conn.execute('UPDATE rag_models SET system_prompt=%s WHERE id=%s', (body.system_prompt, model_id))
    return models.public(db.one('SELECT * FROM rag_models WHERE id=%s', (model_id,)))


@app.get('/v1/admin/models', tags=['models'])
def list_models(principal: Admin):
    return [models.public(row) for row in db.many('SELECT * FROM rag_models ORDER BY name')]


@app.put('/v1/admin/models/{model_id}', tags=['models'])
def update_model(model_id: UUID, body: schemas.ModelInput, principal: Admin):
    with db.connection() as conn:
        row = conn.execute('SELECT * FROM rag_models WHERE id=%s FOR UPDATE', (model_id,)).fetchone()
        if not row:
            raise HTTPException(404, '模型不存在')
        if row['kind'] != body.kind:
            raise HTTPException(409, '模型类型不可修改，请新建配置')
        conn.execute('''UPDATE rag_models SET name=%s,base_url=%s,model=%s,credential_env=%s,parameters=%s,
                       enabled=%s,fingerprint=%s,updated_at=now() WHERE id=%s''',
                    (body.name, body.base_url, body.model, body.credential_env, Jsonb(body.parameters), body.enabled,
                     models.fingerprint(body.model_dump()), model_id))
        models.save_key(conn, model_id, body.api_key)
        if 'system_prompt' in body.model_fields_set:
            conn.execute('UPDATE rag_models SET system_prompt=%s WHERE id=%s', (body.system_prompt or None, model_id))
    return models.public(db.one('SELECT * FROM rag_models WHERE id=%s', (model_id,)))


@app.get('/v1/admin/models/{model_id}/voices', tags=['models'], summary='同步已保存 TTS 连接的账户音色')
def model_voices(model_id: UUID, principal: Admin):
    return models.custom_voices(models.load(model_id, 'TTS'))


@app.post('/v1/admin/exhibit/{entry_id}/regenerate', status_code=202, tags=['exhibit'], summary='按当前默认 TTS 重新生成单条讲解 WAV')
def regenerate_audio(entry_id: UUID, principal: Admin):
    if not db.execute("""UPDATE exhibit_entries SET audio_status='pending',audio_error=NULL,audio_type=NULL
                         WHERE id=%s AND kind IN ('startup','area','briefing')""", (entry_id,)):
        raise HTTPException(404, '未找到支持语音合成的讲解')
    return {'audio_status': 'pending'}


@app.post('/v1/admin/models/{model_id}/test', tags=['models'])
def test_model_connection(model_id: UUID, principal: Admin):
    return models.probe(models.load(model_id))


@app.delete('/v1/admin/models/{model_id}', tags=['models'])
def delete_model(model_id: UUID, principal: Admin):
    if not db.execute('DELETE FROM rag_models WHERE id=%s', (model_id,)):
        raise HTTPException(404, '模型不存在')
    return {'deleted': True}


@app.post('/v1/admin/keys', status_code=201, tags=['access'])
def create_key(body: schemas.KeyInput, principal: Admin):
    key, key_id = 'rag_' + secrets.token_urlsafe(32), db.uid()
    db.execute('INSERT INTO rag_keys(id,name,digest,namespace,scopes) VALUES(%s,%s,%s,%s,%s)',
               (key_id, body.name, hashlib.sha256(key.encode()).hexdigest(), body.namespace, Jsonb(body.scopes)))
    return {'id': key_id, 'key': key, 'namespace': body.namespace, 'scopes': body.scopes}


@app.get('/v1/admin/keys', tags=['access'])
def list_keys(principal: Admin):
    return db.many('SELECT id,name,namespace,scopes,enabled,created_at FROM rag_keys ORDER BY created_at DESC')


@app.delete('/v1/admin/keys/{key_id}', tags=['access'])
def revoke_key(key_id: UUID, principal: Admin):
    if not db.execute('UPDATE rag_keys SET enabled=false WHERE id=%s', (key_id,)):
        raise HTTPException(404, 'Key 不存在')
    return {'revoked': True}


@app.post('/v1/knowledge-bases', status_code=201, tags=['knowledge'])
def create_kb(body: schemas.KBInput, principal: Auth):
    principal.require('write', body.namespace)
    models.load(body.embedding_model_id, 'EMBEDDING')
    key = db.uid()
    db.execute('''INSERT INTO rag_kbs(id,namespace,name,embedding_model_id,chunk_size,chunk_overlap,strategy,max_documents,max_bytes)
                  VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
               (key, body.namespace, body.name, body.embedding_model_id, body.chunk_size, body.chunk_overlap,
                body.strategy, body.max_documents, body.max_bytes))
    return knowledge.kb(key, principal, 'write')


@app.get('/v1/knowledge-bases', tags=['knowledge'])
def list_kbs(principal: Auth):
    principal.require('read')
    if principal.admin:
        return db.many('SELECT * FROM rag_kbs ORDER BY created_at DESC')
    return db.many('SELECT * FROM rag_kbs WHERE namespace=%s ORDER BY created_at DESC', (principal.namespace,))


@app.get('/v1/knowledge-bases/{kb_id}', tags=['knowledge'])
def get_kb(kb_id: UUID, principal: Auth):
    base = knowledge.kb(kb_id, principal)
    stats = db.one('''SELECT count(*) AS documents,coalesce(sum(byte_size),0) AS bytes,
                     (SELECT count(*) FROM rag_chunks WHERE kb_id=%s) AS chunks FROM rag_documents WHERE kb_id=%s''', (kb_id, kb_id))
    return {**base, 'stats': stats}


@app.put('/v1/knowledge-bases/{kb_id}', tags=['knowledge'])
def update_kb(kb_id: UUID, body: schemas.KBInput, principal: Auth):
    base = knowledge.kb(kb_id, principal, 'write')
    if base['namespace'] != body.namespace:
        raise HTTPException(409, '知识库 namespace 不可迁移')
    models.load(body.embedding_model_id, 'EMBEDDING')
    with db.connection() as conn:
        conn.execute('SELECT id FROM rag_kbs WHERE id=%s FOR UPDATE', (kb_id,))
        totals = conn.execute('SELECT count(*) AS n,coalesce(sum(byte_size),0) AS bytes FROM rag_documents WHERE kb_id=%s', (kb_id,)).fetchone()
        if totals['n'] > body.max_documents or totals['bytes'] > body.max_bytes:
            raise HTTPException(409, '不能将配额降低到已有用量以下')
        conn.execute('''UPDATE rag_kbs SET name=%s,embedding_model_id=%s,chunk_size=%s,chunk_overlap=%s,strategy=%s,
                        max_documents=%s,max_bytes=%s WHERE id=%s''',
                     (body.name, body.embedding_model_id, body.chunk_size, body.chunk_overlap, body.strategy,
                      body.max_documents, body.max_bytes, kb_id))
    return knowledge.kb(kb_id, principal, 'write')


@app.delete('/v1/knowledge-bases/{kb_id}', tags=['knowledge'])
def delete_kb(kb_id: UUID, principal: Auth):
    knowledge.kb(kb_id, principal, 'write')
    db.execute('DELETE FROM rag_kbs WHERE id=%s', (kb_id,))
    return {'deleted': True}


@app.post('/v1/knowledge-bases/{kb_id}/documents/text', status_code=201, tags=['documents'])
def add_text(kb_id: UUID, body: schemas.TextDocument, principal: Auth):
    if not body.filename.lower().endswith(('.txt', '.md', '.csv')):
        raise HTTPException(400, '文本导入文件名须为 TXT/MD/CSV')
    return knowledge.upload(kb_id, body.filename, body.text.encode(), body.metadata, principal)


@app.post('/v1/knowledge-bases/{kb_id}/documents', status_code=201, tags=['documents'])
def add_file(kb_id: UUID, principal: Auth, file: UploadFile = File(...), metadata: str = Form('{}')):
    knowledge.kb(kb_id, principal, 'write')
    try:
        attributes = json.loads(metadata)
    except ValueError:
        raise HTTPException(400, 'metadata 必须是 JSON') from None
    return knowledge.upload(kb_id, file.filename, file.file.read(settings().upload_mb*1024*1024+1), attributes, principal)


@app.get('/v1/knowledge-bases/{kb_id}/documents', tags=['documents'])
def list_documents(kb_id: UUID, principal: Auth, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    base = knowledge.kb(kb_id, principal)
    rows = db.many('SELECT * FROM rag_documents WHERE kb_id=%s ORDER BY created_at DESC LIMIT %s OFFSET %s', (kb_id, limit, offset))
    return [knowledge.document_status(row, base) for row in rows]


@app.get('/v1/documents/{doc_id}', tags=['documents'])
def get_document(doc_id: UUID, principal: Auth):
    doc = knowledge.document(doc_id, principal)
    return knowledge.document_status(doc, knowledge.kb(doc['kb_id'], principal))


@app.patch('/v1/documents/{doc_id}', tags=['documents'])
def patch_document(doc_id: UUID, body: schemas.DocumentPatch, principal: Auth):
    knowledge.document(doc_id, principal, 'write')
    if body.metadata is not None:
        knowledge.check_metadata(body.metadata)
        db.execute('UPDATE rag_documents SET metadata=%s WHERE id=%s', (Jsonb(body.metadata), doc_id))
    if body.enabled is not None:
        db.execute('UPDATE rag_documents SET enabled=%s WHERE id=%s', (body.enabled, doc_id))
    return {'updated': True}


@app.delete('/v1/documents/{doc_id}', tags=['documents'])
def delete_document(doc_id: UUID, principal: Auth):
    knowledge.document(doc_id, principal, 'write')
    db.execute('DELETE FROM rag_documents WHERE id=%s', (doc_id,))
    return {'deleted': True}


@app.get('/v1/documents/{doc_id}/chunks', tags=['documents'])
def list_chunks(doc_id: UUID, principal: Auth, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    knowledge.document(doc_id, principal)
    return db.many('''SELECT id,ordinal,content,page,start_offset,end_offset,fingerprint FROM rag_chunks
                     WHERE document_id=%s ORDER BY ordinal LIMIT %s OFFSET %s''', (doc_id, limit, offset))


@app.get('/v1/documents/{doc_id}/chunk-preview', tags=['documents'])
def preview_chunks(doc_id: UUID, strategy: schemas.ChunkStrategy, principal: Auth):
    from .text import chunks
    doc = knowledge.document(doc_id, principal)
    base = knowledge.kb(doc['kb_id'], principal)
    parts = chunks(doc['pages'], base['chunk_size'], base['chunk_overlap'], strategy)
    return {'total': len(parts), 'chunks': parts[:8]}


@app.post('/v1/documents/{doc_id}/index', status_code=202, tags=['indexing'])
def index(doc_id: UUID, principal: Auth):
    return knowledge.enqueue(doc_id, principal)


@app.post('/v1/knowledge-bases/{kb_id}/index', status_code=202, tags=['indexing'])
def index_all(kb_id: UUID, principal: Auth):
    knowledge.kb(kb_id, principal, 'write')
    return {'jobs': [knowledge.enqueue(row['id'], principal) for row in db.many('SELECT id FROM rag_documents WHERE kb_id=%s AND enabled', (kb_id,))]}


@app.get('/v1/jobs/{job_id}', tags=['indexing'])
def get_job(job_id: UUID, principal: Auth):
    job = db.one('SELECT * FROM rag_jobs WHERE id=%s', (job_id,))
    if not job:
        raise HTTPException(404, '任务不存在')
    knowledge.document(job['document_id'], principal)
    return {k: v for k, v in job.items() if k != 'lease_token'}


@app.post('/v1/jobs/{job_id}/cancel', tags=['indexing'])
def cancel_job(job_id: UUID, principal: Auth):
    job = db.one('SELECT * FROM rag_jobs WHERE id=%s', (job_id,))
    if not job:
        raise HTTPException(404, '任务不存在')
    knowledge.document(job['document_id'], principal, 'write')
    with db.connection() as conn:
        conn.execute('SELECT id FROM rag_documents WHERE id=%s FOR UPDATE', (job['document_id'],))
        updated = conn.execute("UPDATE rag_jobs SET status='CANCELLED',updated_at=now() WHERE id=%s AND status IN ('QUEUED','RUNNING') RETURNING document_id", (job_id,)).fetchone()
        if updated:
            conn.execute("UPDATE rag_documents SET status='CANCELLED' WHERE id=%s", (job['document_id'],))
    return {'cancelled': bool(updated)}


@app.post('/v1/retrieve', tags=['retrieval'])
def retrieve(body: schemas.Search, principal: Auth):
    return retrieval.retrieve(body, principal)


@app.post('/v1/chat', tags=['retrieval'])
def chat(body: schemas.Chat, principal: Auth):
    if len(body.retrieval.kb_ids) == 1:
        base = knowledge.kb(body.retrieval.kb_ids[0], principal, 'query')
        if base['namespace'] == 'exhibition':
            faq = db.one("""SELECT id,title,content FROM exhibit_entries WHERE kind='faq' AND enabled
                          AND title=%s ORDER BY position,id LIMIT 1""", (body.retrieval.query.strip(),))
            if faq:
                return {'answer': faq['content'], 'answer_type': 'faq', 'faq_id': faq['id'],
                        'query': faq['title'], 'effective_query': faq['title'], 'hits': [],
                        'citations': [{'number': 1, 'filename': '标准问答', 'content': faq['content']}],
                        'citations_valid': True, 'warnings': [], 'trace_id': None, 'elapsed_ms': 0}
    return retrieval.answer(body, principal)


@app.post('/v1/evaluate', tags=['evaluation'])
def evaluate(body: schemas.Evaluation, principal: Auth):
    principal.require('query')
    cases = []
    for case in body.cases:
        for doc_id in case.relevant_document_ids:
            doc = knowledge.document(doc_id, principal, 'query')
            if doc['kb_id'] not in body.retrieval.kb_ids:
                raise HTTPException(400, '评测期望文档必须属于查询的知识库')
        request = body.retrieval.model_copy(update={'query': case.query})
        result = retrieval.retrieve(request, principal)
        expected = {str(i) for i in case.relevant_document_ids}
        ranked = list(dict.fromkeys(str(hit['document_id']) for hit in result['hits']))
        ranks = [i+1 for i, key in enumerate(ranked) if key in expected]
        cases.append({'query': case.query, 'trace_id': result['trace_id'], 'recall': len(set(ranked)&expected)/len(expected),
                      'reciprocal_rank': 1/min(ranks) if ranks else 0, 'hit': bool(ranks), 'elapsed_ms': result['elapsed_ms']})
    return {'recall_at_k': sum(c['recall'] for c in cases)/len(cases),
            'mrr': sum(c['reciprocal_rank'] for c in cases)/len(cases),
            'hit_rate': sum(c['hit'] for c in cases)/len(cases), 'cases': cases}


@app.post('/v1/traces/{trace_id}/feedback', status_code=201, tags=['evaluation'])
def feedback(trace_id: UUID, body: schemas.Feedback, principal: Auth):
    trace = db.one('SELECT * FROM rag_traces WHERE id=%s', (trace_id,))
    if not trace:
        raise HTTPException(404, '检索记录不存在')
    principal.require('query', trace['namespace'])
    key = db.uid()
    db.execute('INSERT INTO rag_feedback(id,trace_id,relevant,note) VALUES(%s,%s,%s,%s)', (key, trace_id, body.relevant, body.note))
    return {'id': key}


@app.get('/v1/traces', tags=['evaluation'])
def traces(principal: Auth, limit: int = Query(50, ge=1, le=500)):
    principal.require('read')
    if principal.admin:
        return db.many('SELECT * FROM rag_traces ORDER BY created_at DESC LIMIT %s', (limit,))
    return db.many('SELECT * FROM rag_traces WHERE namespace=%s ORDER BY created_at DESC LIMIT %s', (principal.namespace, limit))


@app.get('/v1/usage', tags=['models'])
def usage(principal: Auth, limit: int = Query(50, ge=1, le=500)):
    principal.require('read')
    if principal.admin:
        return db.many('SELECT * FROM rag_usage ORDER BY id DESC LIMIT %s', (limit,))
    return db.many('SELECT * FROM rag_usage WHERE namespace=%s ORDER BY id DESC LIMIT %s', (principal.namespace, limit))


MODEL_OPERATIONS = {
    'LLM': 'chat/completions', 'EMBEDDING': 'embeddings', 'RERANK': 'rerank',
    'TTS': 'audio/speech', 'ASR': 'audio/transcriptions',
}


def voice_settings(row):
    params = row['parameters']
    silicon = row['base_url'].rstrip('/') == 'https://api.siliconflow.cn/v1'
    supported = silicon and row['model'] in ('FunAudioLLM/CosyVoice2-0.5B', 'fnlp/MOSS-TTSD-v0.5')
    names = ('alex','benjamin','charles','david','anna','bella','claire','diana') if supported else ()
    return {'voice': params.get('voice'), 'speed': params.get('speed', 1 if supported else None),
            'gain': params.get('gain', 0 if supported else None), 'sample_rate': params.get('sample_rate'),
            'preset_voices': [{'name': name, 'id': f"{row['model']}:{name}"} for name in names],
            'account_sync_supported': silicon, 'voices_url': f"/v1/models/{row['id']}/voices"}


@app.get('/v1/models/{model_id}/voices', tags=['models'], summary='获取 TTS 音色设置与账户音色')
def service_voices(model_id: UUID, principal: Auth):
    principal.require('invoke')
    row = models.load(model_id, 'TTS')
    settings = voice_settings(row)
    return {**settings, 'model_id': model_id,
            'custom_voices': models.custom_voices(row) if settings['account_sync_supported'] else []}


def runtime_models():
    catalog = []
    seen = set()
    for row in models.available():
        item = models.public(row)
        item.pop('credential_env')
        if row['kind'] == 'TTS':
            item['voice_settings'] = voice_settings(row)
        item['invoke_url'] = f"/v1/models/{row['id']}/invoke"
        item['is_default'] = row['kind'] not in seen
        seen.add(row['kind'])
        catalog.append(item)
    return catalog


@app.get('/v1/models', tags=['models'], summary='列出可调用的模型')
def model_catalog(principal: Auth):
    principal.require('invoke')
    return runtime_models()


@app.post('/v1/models/{model_id}/invoke', tags=['models'], summary='按模型 ID 调用供应商能力',
          openapi_extra={'requestBody': {'required': True, 'content': {
              'application/json': {'schema': {'type': 'object', 'additionalProperties': True}},
              'multipart/form-data': {'schema': {'type': 'object', 'required': ['file'],
                  'properties': {'file': {'type': 'string', 'format': 'binary'}}}}}}})
async def invoke_model(model_id: UUID, request: Request, principal: Auth):
    """需要 invoke 权限。各模型的参数示例、响应格式和在线调试见 /docs/frontend。"""
    from starlette.concurrency import run_in_threadpool
    from starlette.datastructures import UploadFile as FormFile

    principal.require('invoke')
    config = await run_in_threadpool(models.load, model_id)
    kind = config['kind']
    mime = request.headers.get('content-type', '').split(';')[0].strip().lower()
    files = None
    if kind == 'ASR':
        if mime != 'multipart/form-data':
            raise HTTPException(415, 'ASR 需要 multipart/form-data')
        async with request.form(max_files=1, max_fields=64) as form:
            upload = form.get('file')
            if not isinstance(upload, FormFile):
                raise HTTPException(422, '缺少音频文件 file')
            audio = await upload.read(settings().upload_mb * 1024 * 1024 + 1)
            if not audio or len(audio) > settings().upload_mb * 1024 * 1024:
                raise HTTPException(413, '音频为空或超过限额')
            files = {'file': (upload.filename or 'audio.wav', audio, upload.content_type)}
            payload = {k: v for k, v in form.items() if k != 'file'}
    else:
        if mime != 'application/json':
            raise HTTPException(415, '此模型需要 application/json')
        try:
            payload = await request.json()
        except (ValueError, UnicodeError):
            raise HTTPException(422, '无效 JSON') from None
        if not isinstance(payload, dict):
            raise HTTPException(422, '请求体必须是 JSON 对象')
    if 'model' in payload and payload['model'] != config['model']:
        raise HTTPException(422, 'model 与路径选择的模型不一致')
    if payload.get('stream', config['parameters'].get('stream')) not in (None, False, 'false'):
        raise HTTPException(422, '此接口支持同步响应，请关闭 stream')
    if kind == 'ASR' and payload.get('response_format', config['parameters'].get('response_format', 'json')) not in ('json', 'verbose_json'):
        raise HTTPException(422, 'ASR 支持 json 或 verbose_json 响应')
    if kind == 'TTS':
        value = payload.get('input')
        if not isinstance(value, str) or not value.strip():
            raise HTTPException(422, 'input 必须是非空文本')
        payload['input'] = models.speech_input(config, value)
    result = await run_in_threadpool(models.call, config, MODEL_OPERATIONS[kind], payload,
                                     files=files, namespace=principal.namespace, binary=kind == 'TTS',
                                     include_media_type=kind == 'TTS')
    if kind == 'TTS':
        content, media_type = result
        return Response(content, media_type=media_type)
    return result


@app.post('/v1/tts', tags=['speech'])
def tts(body: schemas.TTS, principal: Auth):
    principal.require('invoke')
    audio = models.speech(models.load(body.model_id, 'TTS'), body.text, namespace=principal.namespace)
    return Response(audio, media_type='audio/mpeg')


@app.post('/v1/asr', tags=['speech'])
def asr(principal: Auth, model_id: UUID = Form(...), file: UploadFile = File(...)):
    principal.require('invoke')
    data = file.file.read(settings().upload_mb*1024*1024+1)
    if not data or len(data) > settings().upload_mb*1024*1024:
        raise HTTPException(413, '音频为空或超过限额')
    suffix = (file.filename or '').rsplit('.', 1)[-1].lower()
    if suffix not in {'wav', 'mp3', 'webm', 'm4a', 'ogg', 'flac', 'mp4'}:
        raise HTTPException(400, '不支持的音频格式')
    result = models.call(models.load(model_id, 'ASR'), 'audio/transcriptions',
                         files={'file': (f'audio.{suffix}', data, 'application/octet-stream')}, namespace=principal.namespace)
    if not isinstance(result.get('text'), str):
        raise HTTPException(502, 'ASR 响应缺少文本')
    return {'text': result['text']}

from .exhibit import register as register_exhibit
register_exhibit(app)


@app.get('/docs/frontend', include_in_schema=False)
def frontend_reference():
    from pathlib import Path
    from fastapi.responses import FileResponse
    return FileResponse(Path(__file__).with_name('frontend-api.html'))


@app.get('/v1/exhibit/config', tags=['exhibit'])
def exhibit_config(principal: Auth):
    principal.require('read', 'exhibition')
    entries = db.many('SELECT id,kind,title,content,position,team,audio_status,audio_type FROM exhibit_entries WHERE enabled ORDER BY position,id')
    for entry in entries:
        entry['audio_url'] = f"/v1/exhibit/{entry['id']}/audio" if entry['audio_type'] and entry['audio_status'] in (None,'ready') else None
    bases = db.many("SELECT id,name,embedding_model_id FROM rag_kbs WHERE namespace='exhibition' ORDER BY name,id")
    catalog = runtime_models()
    defaults = {item['kind']: item for item in catalog if item['is_default']}
    images = db.many("SELECT id,kind,name,('/v1/exhibit/images/' || id::text) AS url FROM exhibit_images ORDER BY name,id")
    regions = db.many("SELECT r.* FROM exhibit_regions r JOIN exhibit_entries e ON e.id=r.entry_id WHERE e.enabled AND e.kind='area' ORDER BY e.position,e.id")
    entries_by_id = {e['id']: e for e in entries}
    for region in regions:
        x,y,w,h = region['rect']
        region['points'] = region['points'] or [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]
        region['image_url'] = f"/v1/exhibit/images/{region['image_id']}"
        region['area'] = entries_by_id.get(region['entry_id'])
    return {'images': images, 'regions': regions, 'entries': entries, 'knowledge_bases': bases, 'models': defaults, 'model_catalog': catalog,
            'retrieval': {'mode': 'hybrid', 'top_k': 5, 'rerank_enabled': True},
            'endpoints': {'model_catalog': '/v1/models', 'model_invoke': '/v1/models/{model_id}/invoke', 'retrieve': '/v1/retrieve', 'chat': '/v1/chat', 'tts': '/v1/tts', 'asr': '/v1/asr'}}

from typing import Literal
from pydantic import BaseModel, Field, model_validator

class VoicePreview(schemas.Input):
    text: str = Field(min_length=1, max_length=300)
    parameters: dict = Field(default_factory=dict)


@app.post('/v1/admin/models/{model_id}/speech-preview', tags=['models'], summary='使用草稿音色参数试听 WAV')
def voice_preview(model_id: UUID, body: VoicePreview, principal: Admin):
    from pydantic import ValidationError
    row = models.load(model_id, 'TTS')
    try:
        validated = schemas.ModelInput(name=row['name'],kind='TTS',model=row['model'],
                                       base_url=row['base_url'],parameters=body.parameters)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]['msg']) from None
    data = models.call({**row, 'parameters': validated.parameters}, 'audio/speech',
                       {'input': models.speech_input(row,body.text), 'response_format':'wav'},
                       binary=True, namespace='exhibition')
    return Response(data,media_type='audio/wav')


class RegionInput(BaseModel):
    title: str = Field(min_length=1,max_length=200)
    content: str = Field(min_length=1,max_length=12000)
    rect: tuple[float,float,float,float]

    @model_validator(mode='after')
    def bounds(self):
        x,y,w,h=self.rect
        if not (0<=x<1 and 0<=y<1 and w>0 and h>0 and x+w<=1.00000001 and y+h<=1.00000001):
            raise ValueError('区域必须位于图片内')
        return self

@app.post('/v1/admin/exhibit-images/{kind}',status_code=201)
def upload_image(kind: Literal['map','background'],principal: Admin,file: UploadFile=File(...)):
    data=file.file.read(10*1024*1024+1)
    if len(data)>10*1024*1024:
        raise HTTPException(413,'图片最大 10 MiB')
    mime='image/png' if data.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if data.startswith(b'\xff\xd8\xff') else None
    if not mime:
        raise HTTPException(422,'请上传 PNG 或 JPEG 图片')
    ident=db.uid()
    db.execute('INSERT INTO exhibit_images VALUES (%s,%s,%s,%s,%s)',(ident,kind,(file.filename or '图片')[:255],mime,data))
    return {'id':ident}

@app.get('/v1/exhibit/images/{ident}')
def exhibit_image(ident:UUID,principal:Auth):
    principal.require('read','exhibition')
    row=db.one('SELECT mime,data FROM exhibit_images WHERE id=%s',(ident,))
    if not row: raise HTTPException(404,'图片不存在')
    return Response(bytes(row['data']),media_type=row['mime'])

@app.delete('/v1/admin/exhibit-images/{ident}')
def remove_image(ident:UUID,principal:Admin):
    if not db.execute('DELETE FROM exhibit_images WHERE id=%s',(ident,)):
        raise HTTPException(404,'图片不存在')
    return {'deleted':True}

@app.post('/v1/admin/exhibit-images/{ident}/regions',status_code=201)
def create_region(ident:UUID,body:RegionInput,principal:Admin):
    eid=db.uid()
    with db.connection() as conn:
        if not conn.execute("SELECT id FROM exhibit_images WHERE id=%s AND kind='map' FOR UPDATE",(ident,)).fetchone():
            raise HTTPException(404,'展区图不存在')
        conn.execute("INSERT INTO exhibit_entries(id,kind,title,content,position) VALUES(%s,'area',%s,%s,10)",(eid,body.title,body.content))
        conn.execute('INSERT INTO exhibit_regions(entry_id,image_id,rect) VALUES (%s,%s,%s)',(eid,ident,Jsonb(list(body.rect))))
    return {'id':eid}

class DirectQuestion(BaseModel):
    llm_model_id: UUID
    question: str = Field(min_length=1,max_length=4000)

@app.post('/v1/llm/ask',tags=['models'])
def direct_question(body:DirectQuestion,principal:Auth):
    principal.require('invoke')
    config=models.load(body.llm_model_id,'LLM')
    answer=models.completion(config,[{'role':'system','content':config.get('system_prompt') or models.EXHIBIT_PROMPT},
                                     {'role':'user','content':body.question}],principal.namespace)
    return {'answer':answer}

class PolygonInput(BaseModel):
    points: list[tuple[float,float]] = Field(min_length=3,max_length=256)

@app.put('/v1/admin/exhibit-images/{ident}/regions/{entry_id}')
def link_polygon(ident:UUID,entry_id:UUID,body:PolygonInput,principal:Admin):
    points=body.points
    if any(not 0<=v<=1 for point in points for v in point):
        raise HTTPException(422,'顶点超出图片范围')
    area=sum(x*points[(i+1)%len(points)][1]-y*points[(i+1)%len(points)][0] for i,(x,y) in enumerate(points))
    if abs(area)<1e-10:
        raise HTTPException(422,'请沿边界顺序选择至少三个不共线的顶点')
    xs,ys=zip(*points)
    rect=[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)]
    count=db.execute("""INSERT INTO exhibit_regions(entry_id,image_id,rect,points)
        SELECT e.id,i.id,%s,%s FROM exhibit_entries e,exhibit_images i
        WHERE e.id=%s AND e.kind='area' AND i.id=%s AND i.kind='map'
        ON CONFLICT(entry_id) DO UPDATE SET image_id=excluded.image_id,rect=excluded.rect,points=excluded.points""",
        (Jsonb(rect),Jsonb(points),entry_id,ident))
    if not count: raise HTTPException(404,'展区或底图不存在')
    return {'entry_id':entry_id}
