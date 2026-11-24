"""Integration tests use an isolated PostgreSQL database supplied via RAG_TEST_DATABASE_URL."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Provider(BaseHTTPRequestHandler):
    dimension = 3
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        if self.path.endswith('embeddings'):
            items = json.loads(body)['input']
            result = {'data': [{'index': i, 'embedding': [1] + [0] * (Provider.dimension - 1)} for i in range(len(items))], 'usage': {'prompt_tokens': 12}}
        elif self.path.endswith('rerank'):
            result = {'results': [{'index': 0, 'relevance_score': 0.99}]}
        elif self.path.endswith('chat/completions'):
            result = {'choices': [{'message': {'content': '必须佩戴安全帽。[1]'}}], 'usage': {'prompt_tokens': 20, 'completion_tokens': 8}}
        elif self.path.endswith('transcriptions'):
            result = {'text': '安全帽'}
        elif self.path.endswith('speech'):
            self.send_response(200)
            self.send_header('Content-Type', 'audio/mpeg')
            self.end_headers()
            self.wfile.write(b'ID3mock')
            return
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())


@unittest.skipUnless(os.environ.get('RAG_TEST_DATABASE_URL'), 'requires isolated PostgreSQL test database')
class APITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['RAG_DATABASE_URL'] = os.environ['RAG_TEST_DATABASE_URL']
        os.environ['RAG_ADMIN_KEY'] = 'test-admin-key-at-least-24-characters'
        os.environ['RAG_ALLOW_HTTP_MODELS'] = 'true'
        os.environ['RAG_CREDENTIAL_TEST'] = 'mock-secret'
        os.environ['RAG_RATE_LIMIT_PER_MINUTE'] = '10000'
        from app.settings import settings
        settings.cache_clear()
        from fastapi.testclient import TestClient
        from app.main import app
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Provider)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.client = TestClient(app)
        cls.client.__enter__()
        cls.headers = {'Authorization': 'Bearer ' + os.environ['RAG_ADMIN_KEY']}

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Provider.dimension = 3
        from app import db
        db.execute('TRUNCATE rag_models,rag_keys,rag_kbs,rag_documents,rag_chunks,rag_jobs,rag_traces,rag_feedback,rag_usage CASCADE')

    def call(self, method, path, payload=None, code=200, headers=None):
        response = self.client.request(method, '/v1' + path, json=payload, headers=headers or self.headers)
        self.assertEqual(response.status_code, code, response.text)
        return response.json()

    def model(self, kind='EMBEDDING'):
        return self.call('POST', '/admin/models', {'name': kind, 'kind': kind, 'model': kind,
                         'base_url': f'http://127.0.0.1:{self.server.server_port}/v1',
                         'credential_env': 'RAG_CREDENTIAL_TEST'}, 201)['id']

    def test_model_connection_probes(self):
        for kind in ('LLM', 'EMBEDDING', 'RERANK', 'ASR', 'TTS'):
            with self.subTest(kind=kind):
                model_id = self.model(kind)
                result = self.call('POST', f'/admin/models/{model_id}/test')
                self.assertTrue(result['detail'])
                self.assertGreaterEqual(result['latency_ms'], 0)

    def test_auto_chunk_preview_matches_index(self):
        kb, model = self.base()
        self.call('PUT', f'/knowledge-bases/{kb}', {'embedding_model_id':model,'strategy':'auto','namespace':'test','name':'safety'})
        source = '问：参观从哪开始？\n答：从入口开始。\n问：哪里集合？\n答：按现场指引集合。'
        doc = self.call('POST',f'/knowledge-bases/{kb}/documents/text',{'filename':'参观问答.txt','text':source},201)['id']
        sample = self.call('GET',f'/documents/{doc}/chunk-preview?strategy=auto')
        self.assertEqual(sample['total'],2)
        self.assertTrue(all(x['method']=='qa' and x['text']==source[x['start']:x['end']] for x in sample['chunks']))
        self.index(doc)
        self.assertEqual([x['text'] for x in sample['chunks']], [x['content'] for x in self.call('GET',f'/documents/{doc}/chunks')])

    def test_exhibit_bootstrap_prompt_and_default_rerank(self):
        from unittest.mock import patch
        from app import models
        llm = self.model('LLM')
        ranker = self.model('RERANK')
        kb, _ = self.base(namespace='exhibition')
        self.index(self.ingest(kb))
        prompt = '请用简明的参观提示回答。'
        row = next(r for r in self.call('GET','/admin/models') if r['id'] == llm)
        body = {k:row[k] for k in ('kind','name','model','parameters','base_url','credential_env','enabled')}
        self.call('PUT',f'/admin/models/{llm}',{**body,'system_prompt':prompt})
        self.call('PUT',f'/admin/models/{llm}',body)
        cfg = self.call('GET','/exhibit/config')
        self.assertEqual(cfg['models']['LLM']['system_prompt'],prompt)
        self.assertNotIn('credential_env',cfg['models']['LLM'])
        self.assertIn(kb,[b['id'] for b in cfg['knowledge_bases']])
        search = {'kb_ids':[kb],'mode':'keyword','query':'安全帽'}
        with patch('app.models.completion', wraps=models.completion) as fn:
            answer = self.call('POST','/chat',{'llm_model_id':llm,'retrieval':search})
            self.assertIn(prompt,fn.call_args.args[1][0]['content'])
            self.assertEqual(answer['reranked_by'],ranker)
        self.assertIsNone(self.call('POST','/retrieve',{**search,'rerank_enabled':False})['reranked_by'])
        for ns,scopes in [('private',['read']),('exhibition',['query'])]:
            key=self.call('POST','/admin/keys',{'name':'test','namespace':ns,'scopes':scopes},201)
            self.call('GET','/exhibit/config',code=403,headers={'Authorization':'Bearer '+key['key']})

    def base(self, namespace='test', name='safety'):
        model_id = self.model()
        return self.call('POST', '/knowledge-bases', {'name': name, 'namespace': namespace,
                         'embedding_model_id': model_id}, 201)['id'], model_id

    def ingest(self, kb_id):
        return self.call('POST', f'/knowledge-bases/{kb_id}/documents/text',
                         {'filename': 'safety.txt', 'text': '进入施工区域必须佩戴安全帽。禁止吸烟。', 'metadata': {'category': 'safety'}}, 201)['id']

    def index(self, doc_id):
        from app.worker import run_once
        job = self.call('POST', f'/documents/{doc_id}/index', code=202)
        self.assertTrue(run_once())
        self.assertEqual(self.call('GET', f"/jobs/{job['id']}")['status'], 'SUCCEEDED')
        return job

    def test_rag_lifecycle_hybrid_filters_eval_and_persistence(self):
        kb_id, model_id = self.base()
        doc_id = self.ingest(kb_id)
        self.assertEqual(doc_id, self.ingest(kb_id))
        self.index(doc_id)
        query = {'kb_ids': [kb_id], 'query': '安全帽', 'mode': 'hybrid'}
        result = self.call('POST', '/retrieve', query)
        self.assertEqual(result['hits'][0]['document_id'], doc_id)
        self.assertIn('keyword_score', result['hits'][0])
        self.assertIn('vector_score', result['hits'][0])
        self.assertEqual(self.call('POST', '/retrieve', {**query, 'metadata_filter': {'category': 'other'}})['hits'], [])
        from app import db
        db.close()
        self.assertEqual(self.call('POST', '/retrieve', query)['hits'][0]['document_id'], doc_id)
        llm = self.model('LLM')
        response = self.call('POST', '/chat', {'retrieval': query, 'llm_model_id': llm})
        self.assertEqual(response['citations'][0]['document_id'], doc_id)
        metrics = self.call('POST', '/evaluate', {'retrieval': query, 'cases': [{'query': '安全帽', 'relevant_document_ids': [doc_id]}]})
        self.assertEqual(metrics['mrr'], 1)
        self.call('POST', f"/traces/{result['trace_id']}/feedback", {'relevant': True}, 201)
        self.call('PATCH', f'/documents/{doc_id}', {'enabled': False})
        self.assertEqual(self.call('POST', '/retrieve', query)['hits'], [])
        self.call('PATCH', f'/documents/{doc_id}', {'enabled': True})
        config = self.call('GET', '/admin/models')[0]
        self.call('PUT', f'/admin/models/{model_id}', {k: ('changed' if k == 'model' else config[k]) for k in ['name','kind','model','base_url','credential_env','parameters','enabled']})
        self.assertEqual(self.call('GET', f'/documents/{doc_id}')['status'], 'STALE')
        stale = self.call('POST', '/retrieve', query)
        self.assertEqual(stale['hits'], [])
        self.assertTrue(stale['warnings'])

    def test_namespace_isolation_and_scopes(self):
        kb_id, _ = self.base(namespace='private')
        key = self.call('POST', '/admin/keys', {'name': 'agent', 'namespace': 'other', 'scopes': ['query', 'read']}, 201)
        headers = {'Authorization': 'Bearer ' + key['key']}
        self.call('POST', '/retrieve', {'kb_ids': [kb_id], 'query': '秘密'}, 403, headers)
        self.assertEqual(self.call('GET', '/knowledge-bases', headers=headers), [])
        self.call('GET', '/admin/models', code=403, headers=headers)
        self.call('DELETE', f"/admin/keys/{key['id']}")
        self.call('GET', '/knowledge-bases', code=401, headers=headers)

    def test_provider_dimension_change_is_explicit(self):
        kb_id, _ = self.base()
        self.index(self.ingest(kb_id))
        Provider.dimension = 4
        self.call('POST', '/retrieve', {'kb_ids': [kb_id], 'query': '安全'}, 409)

    def test_quota_is_enforced_under_concurrent_uploads(self):
        from concurrent.futures import ThreadPoolExecutor
        from app import db, knowledge
        from app.security import Principal
        kb_id, _ = self.base()
        db.execute('UPDATE rag_kbs SET max_documents=1 WHERE id=%s', (kb_id,))
        def add(index):
            from fastapi import HTTPException
            try:
                knowledge.upload(kb_id, f'{index}.txt', f'document {index}'.encode(), {}, Principal(True, None, []))
                return 201
            except HTTPException as error:
                return error.status_code
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(add, [1, 2]))
        self.assertEqual(sorted(results), [201, 409])

    def test_jobs_cancel_and_expired_lease(self):
        from app import db
        from app.worker import claim
        kb_id, _ = self.base()
        doc_id = self.ingest(kb_id)
        job = self.call('POST', f'/documents/{doc_id}/index', code=202)
        again = self.call('POST', f'/documents/{doc_id}/index', code=202)
        self.assertEqual(job['id'], again['id'])
        self.call('POST', f"/jobs/{job['id']}/cancel")
        self.assertEqual(self.call('GET', f"/jobs/{job['id']}")['status'], 'CANCELLED')
        job = self.call('POST', f'/documents/{doc_id}/index', code=202)
        self.assertIsNotNone(claim())
        db.execute("UPDATE rag_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (job['id'],))
        self.assertIsNone(claim())
        self.assertEqual(self.call('GET', f"/jobs/{job['id']}")['status'], 'FAILED')
        self.index(doc_id)

    def test_model_switch_during_index_does_not_publish(self):
        from unittest.mock import patch
        from app import db, models
        from app.worker import run_once
        kb_id, original_id = self.base()
        doc_id = self.ingest(kb_id)
        new_model = self.call('POST', '/admin/models', {'name': 'replacement', 'kind': 'EMBEDDING', 'model': 'different',
                         'base_url': f'http://127.0.0.1:{self.server.server_port}/v1',
                         'credential_env': 'RAG_CREDENTIAL_TEST'}, 201)['id']
        job = self.call('POST', f'/documents/{doc_id}/index', code=202)
        original = models.embed
        def switch(*args, **kwargs):
            result = original(*args, **kwargs)
            db.execute('UPDATE rag_kbs SET embedding_model_id=%s WHERE id=%s', (new_model, kb_id))
            return result
        with patch('app.models.embed', side_effect=switch):
            run_once()
        self.assertEqual(self.call('GET', f"/jobs/{job['id']}")['status'], 'FAILED')
        self.assertEqual(self.call('GET', f'/documents/{doc_id}/chunks'), [])

    def test_validation_quotas_and_speech(self):
        kb_id, model_id = self.base()
        self.call('POST', '/retrieve', {'kb_ids': [kb_id], 'query': 'x', 'top_k': 1.5}, 422)
        config = self.call('GET', '/admin/models')[0]
        self.assertNotIn('mock-secret', json.dumps(config))
        self.call('POST', '/admin/models', {'name': 'bad', 'kind': 'LLM', 'model': 'x',
                  'base_url': 'https://example.com', 'credential_env': 'ADMIN_PASSWORD'}, 422)
        for kind, path in [('TTS', '/tts'), ('ASR', '/asr')]:
            model_id = self.model(kind)
            if kind == 'TTS':
                response = self.client.post('/v1/tts', json={'model_id': model_id, 'text': 'hello'}, headers=self.headers)
                self.assertEqual(response.content, b'ID3mock')
            else:
                response = self.client.post('/v1/asr', data={'model_id': model_id}, files={'file': ('test.wav', b'RIFFmock')}, headers=self.headers)
                self.assertEqual(response.json()['text'], '安全帽')

    def test_siliconflow_tts_settings_and_script(self):
        from unittest.mock import patch
        from app.models import speech
        cfg = {'name': 'test', 'kind': 'TTS', 'model': 'fnlp/MOSS-TTSD-v0.5', 'base_url': 'https://api.siliconflow.cn/v1'}
        self.call('POST', '/admin/models', cfg, 422)
        cfg['parameters'] = {'voice': cfg['model'] + ':alex', 'sample_rate': 16000}
        self.call('POST', '/admin/models', cfg, 422)
        cfg['parameters']['sample_rate'] = 32000
        self.call('POST', '/admin/models', cfg, 201)
        with patch('app.models.call') as provider:
            for source, expected in [('欢迎', '[S1]欢迎'), ('[S2]你好', '[S2]你好')]:
                speech(cfg, source)
                self.assertEqual(provider.call_args.args[2]['input'], expected)

    def test_faq_limit_and_edit_at_capacity(self):
        from app import db
        from uuid import uuid4
        with db.connection() as conn:
            conn.execute("DELETE FROM exhibit_entries WHERE kind='faq'")
            conn.execute("INSERT INTO exhibit_entries(id,kind,title,content,position) SELECT gen_random_uuid(),'faq','问题','回答',i FROM generate_series(1,50) i")
        entry = {'kind':'faq', 'title':'验收问题', 'content':'验收回答', 'position':1}
        self.call('PUT', f'/admin/exhibit/{uuid4()}', entry, 409)
        existing = db.one("SELECT id FROM exhibit_entries WHERE kind='faq' LIMIT 1")['id']
        self.call('PUT', f'/admin/exhibit/{existing}', entry)

    def test_oversize_request_rejected_before_parsing(self):
        response = self.client.post('/v1/retrieve', content=b'{}', headers={**self.headers, 'Content-Length': '999999999'})
        self.assertEqual(response.status_code, 413)

    def test_streamed_body_limit_without_content_length(self):
        from app.settings import settings
        previous = settings().upload_mb
        settings().upload_mb = 1
        try:
            response = self.client.post('/v1/retrieve', content=iter([b' ' * (1024*1024)] * 3),
                                        headers={**self.headers, 'Content-Type': 'application/json'})
            self.assertEqual(response.status_code, 413)
        finally:
            settings().upload_mb = previous

    def test_cancelled_worker_cannot_publish_into_retry(self):
        from app.worker import claim, process, run_once
        kb_id, _ = self.base()
        doc_id = self.ingest(kb_id)
        old_job = self.call('POST', f'/documents/{doc_id}/index', code=202)
        claimed = claim()
        self.call('POST', f"/jobs/{old_job['id']}/cancel")
        new_job = self.call('POST', f'/documents/{doc_id}/index', code=202)
        process(claimed)
        self.assertEqual(self.call('GET', f"/jobs/{new_job['id']}")['status'], 'QUEUED')
        self.assertEqual(self.call('GET', f'/documents/{doc_id}/chunks'), [])
        run_once()
        self.assertEqual(self.call('GET', f"/jobs/{new_job['id']}")['status'], 'SUCCEEDED')


if __name__ == '__main__':
    unittest.main()
