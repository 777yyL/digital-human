import hashlib
import json
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from . import db, models, text


def kb(kb_id, principal, scope='read'):
    row = db.one('SELECT * FROM rag_kbs WHERE id=%s', (str(kb_id),))
    if not row:
        raise HTTPException(404, '知识库不存在')
    principal.require(scope, row['namespace'])
    return row


def document(doc_id, principal, scope='read'):
    row = db.one('SELECT * FROM rag_documents WHERE id=%s', (str(doc_id),))
    if not row:
        raise HTTPException(404, '文档不存在')
    kb(row['kb_id'], principal, scope)
    return row


def index_fingerprint(knowledge_base, model):
    config = [model['fingerprint'], knowledge_base['chunk_size'], knowledge_base['chunk_overlap'],
              knowledge_base['strategy'], 'parser-v1']
    return hashlib.sha256(json.dumps(config).encode()).hexdigest()


def check_metadata(metadata):
    if not isinstance(metadata, dict) or len(json.dumps(metadata, ensure_ascii=False).encode()) > 8192:
        raise HTTPException(400, 'metadata 须为不超过 8KB 的 JSON 对象')


def upload(kb_id, filename, data, metadata, principal):
    kb(kb_id, principal, 'write')
    if not filename or len(filename) > 255:
        raise HTTPException(400, '文件名长度应为 1–255')
    check_metadata(metadata)
    from .settings import settings
    if not data or len(data) > settings().upload_mb * 1024 * 1024:
        raise HTTPException(413, '文件为空或超过单文件限额')
    digest = hashlib.sha256(data).hexdigest()
    try:
        pages = text.extract(filename, data)
    except Exception as error:
        message = str(error) if isinstance(error, (ValueError, UnicodeError)) else '文档解析失败，请检查文件内容'
        raise HTTPException(422, message[:300]) from None
    with db.connection() as conn:
        base = conn.execute('SELECT * FROM rag_kbs WHERE id=%s FOR UPDATE', (str(kb_id),)).fetchone()
        if not base:
            raise HTTPException(404, '知识库已删除')
        previous = conn.execute('SELECT id,status FROM rag_documents WHERE kb_id=%s AND digest=%s',
                                (str(kb_id), digest)).fetchone()
        if previous:
            return {**previous, 'deduplicated': True}
        quota = conn.execute('SELECT count(*) AS count,coalesce(sum(byte_size),0) AS bytes FROM rag_documents WHERE kb_id=%s', (str(kb_id),)).fetchone()
        if quota['count'] >= base['max_documents'] or quota['bytes'] + len(data) > base['max_bytes']:
            raise HTTPException(409, '知识库文档数量或总容量超限')
        doc_id = db.uid()
        conn.execute('''INSERT INTO rag_documents(id,kb_id,filename,digest,byte_size,pages,metadata)
                        VALUES(%s,%s,%s,%s,%s,%s,%s)''',
                     (doc_id, str(kb_id), filename, digest, len(data), Jsonb(pages), Jsonb(metadata)))
        return {'id': doc_id, 'status': 'UPLOADED', 'deduplicated': False}


def enqueue(doc_id, principal):
    document(doc_id, principal, 'write')
    with db.connection() as conn:
        row = conn.execute('SELECT id FROM rag_documents WHERE id=%s FOR UPDATE', (str(doc_id),)).fetchone()
        if not row:
            raise HTTPException(404, '文档已删除')
        job = conn.execute("SELECT * FROM rag_jobs WHERE document_id=%s AND status IN ('QUEUED','RUNNING')", (str(doc_id),)).fetchone()
        if job:
            return job
        job_id = db.uid()
        conn.execute('INSERT INTO rag_jobs(id,document_id) VALUES(%s,%s)', (job_id, str(doc_id)))
        conn.execute("UPDATE rag_documents SET status='QUEUED',error=NULL WHERE id=%s", (str(doc_id),))
        return conn.execute('SELECT * FROM rag_jobs WHERE id=%s', (job_id,)).fetchone()


def document_status(row, base):
    result = {k: v for k, v in row.items() if k != 'pages'}
    if row['status'] == 'READY':
        model = db.one('SELECT * FROM rag_models WHERE id=%s', (base['embedding_model_id'],))
        if not model or index_fingerprint(base, model) != row['fingerprint']:
            result['status'] = 'STALE'
    return result
