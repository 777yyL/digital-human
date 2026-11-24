"""Durable, leased indexing jobs. Expired jobs fail explicitly instead of retrying billable work."""
import json
import logging
import signal
import time
from fastapi import HTTPException
from . import db, models, text
from .knowledge import index_fingerprint
from .settings import settings

log = logging.getLogger(__name__)
stopping = False


def claim():
    with db.connection() as conn:
        expired = conn.execute("""SELECT d.id FROM rag_documents d JOIN rag_jobs j ON j.document_id=d.id
                         WHERE j.status='RUNNING' AND j.lease_until<now() FOR UPDATE OF d SKIP LOCKED""").fetchall()
        for row in expired:
            changed = conn.execute("""UPDATE rag_jobs SET status='FAILED',error='Worker lease expired; explicit retry required',
                      updated_at=now() WHERE document_id=%s AND status='RUNNING' AND lease_until<now() RETURNING id""", (row['id'],)).fetchone()
            if changed:
                conn.execute("UPDATE rag_documents SET status='FAILED',error='Worker lease expired' WHERE id=%s", (row['id'],))
        doc = conn.execute("""SELECT d.id FROM rag_documents d JOIN rag_jobs j ON j.document_id=d.id
                      WHERE j.status='QUEUED' ORDER BY j.created_at FOR UPDATE OF d SKIP LOCKED LIMIT 1""").fetchone()
        if not doc:
            return None
        job = conn.execute("SELECT * FROM rag_jobs WHERE document_id=%s AND status='QUEUED' FOR UPDATE", (doc['id'],)).fetchone()
        if not job:
            return None
        token = db.uid()
        conn.execute("UPDATE rag_jobs SET status='RUNNING',lease_token=%s,lease_until=now()+%s*interval '1 second',updated_at=now() WHERE id=%s",
                     (token, settings().job_lease_seconds, job['id']))
        conn.execute("UPDATE rag_documents SET status='INDEXING' WHERE id=%s", (job['document_id'],))
        return {**job, 'lease_token': token}


def heartbeat(job, progress):
    updated = db.execute("""UPDATE rag_jobs SET progress=%s,lease_until=now()+%s*interval '1 second',updated_at=now()
                      WHERE id=%s AND lease_token=%s AND status='RUNNING' AND lease_until>now()""",
                      (progress, settings().job_lease_seconds, job['id'], job['lease_token']))
    if not updated:
        raise HTTPException(409, '索引任务已取消或租约过期')


def process(job):
    try:
        doc = db.one('SELECT * FROM rag_documents WHERE id=%s', (job['document_id'],))
        if not doc:
            return
        base = db.one('SELECT * FROM rag_kbs WHERE id=%s', (doc['kb_id'],))
        model = models.load(base['embedding_model_id'], 'EMBEDDING')
        fingerprint = index_fingerprint(base, model)
        parts = text.chunks(doc['pages'], base['chunk_size'], base['chunk_overlap'], base['strategy'])
        vectors, dimension = [], None
        for offset in range(0, len(parts), 16):
            heartbeat(job, int(offset / max(1, len(parts)) * 90))
            batch = models.embed(model, [p['text'] for p in parts[offset:offset+16]], base['namespace'])
            if dimension is not None and len(batch[0]) != dimension:
                raise HTTPException(502, '模型在索引过程中改变了向量维度')
            dimension = len(batch[0])
            vectors.extend(batch)
        heartbeat(job, 95)
        with db.connection() as conn:
            current_base = conn.execute('SELECT * FROM rag_kbs WHERE id=%s FOR SHARE', (base['id'],)).fetchone()
            current_doc = conn.execute('SELECT id FROM rag_documents WHERE id=%s FOR UPDATE', (doc['id'],)).fetchone()
            if not current_doc or not current_base:
                raise HTTPException(409, '文档或知识库已删除')
            current = conn.execute('SELECT * FROM rag_jobs WHERE id=%s FOR UPDATE', (job['id'],)).fetchone()
            if not current or current['status'] != 'RUNNING' or str(current['lease_token']) != job['lease_token']:
                raise HTTPException(409, '任务已取消')
            current_model = conn.execute('SELECT * FROM rag_models WHERE id=%s FOR SHARE', (model['id'],)).fetchone()
            if (current_base['embedding_model_id'] != model['id'] or not current_model
                    or not current_model['enabled'] or index_fingerprint(current_base, current_model) != fingerprint):
                raise HTTPException(409, '模型或分段配置已变化，请重新索引')
            conn.execute('DELETE FROM rag_chunks WHERE document_id=%s', (doc['id'],))
            with conn.cursor() as cursor:
                cursor.executemany('''INSERT INTO rag_chunks(id,kb_id,document_id,ordinal,content,page,start_offset,end_offset,embedding,search_text,fingerprint)
                     VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,to_tsvector('simple',%s),%s)''',
                     [(db.uid(), base['id'], doc['id'], p['ordinal'], p['text'], p['page'], p['start'], p['end'],
                       json.dumps(v), text.terms(p['text']), fingerprint) for p, v in zip(parts, vectors)])
            conn.execute("UPDATE rag_documents SET status='READY',fingerprint=%s,error=NULL WHERE id=%s", (fingerprint, doc['id']))
            conn.execute("UPDATE rag_jobs SET status='SUCCEEDED',progress=100,updated_at=now(),lease_until=NULL WHERE id=%s", (job['id'],))
    except Exception as error:
        message = str(error.detail)[:300] if isinstance(error, HTTPException) else 'Index failed; check worker logs and provider configuration'
        log.error('Index job %s failed (%s)', job['id'], type(error).__name__)
        with db.connection() as conn:
            conn.execute('SELECT id FROM rag_documents WHERE id=%s FOR UPDATE', (job['document_id'],))
            updated = conn.execute("""UPDATE rag_jobs SET status='FAILED',error=%s,updated_at=now()
                     WHERE id=%s AND status='RUNNING' AND lease_token=%s RETURNING document_id""",
                     (message, job['id'], job['lease_token'])).fetchone()
            if updated:
                conn.execute("UPDATE rag_documents SET status='FAILED',error=%s WHERE id=%s", (message, job['document_id']))


def run_once():
    job = claim()
    if job:
        process(job)
    return bool(job)


def main():
    global stopping
    logging.basicConfig(level=logging.INFO)
    def stop(*_):
        global stopping
        stopping = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    db.migrate()
    try:
        while not stopping:
            from .narration import process_one
            indexed = run_once()
            if not process_one() and not indexed:
                time.sleep(1)
    finally:
        db.close()


if __name__ == '__main__':
    main()
