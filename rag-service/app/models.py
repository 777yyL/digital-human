import hashlib
import io
import json
import math
import os
import re
import threading
import time
import wave
import httpx
from fastapi import HTTPException
from . import db
from .settings import settings

_limit = threading.BoundedSemaphore(max(1, settings().model_concurrency))

EXHIBIT_PROMPT = ('你是企业安全生产体验中心的数字讲解员，面向参观者，用简体中文口语回答。'
                  '先直接回答问题，再用两三句话解释风险和参观者可以采取的安全行动。'
                  '优先采用资料中与现场相关的表述，保留事故案例中的时间、地点和事实边界。'
                  '涉及正在发生的险情，提醒访客远离危险、报告现场负责人并听从现场应急指挥。'
                  '不要编造场馆电话、集合点、法律条文或作业参数。')


def available(kind=None):
    rows = (db.many('SELECT * FROM rag_models WHERE enabled AND kind=%s ORDER BY name,id', (kind,))
            if kind else db.many('SELECT * FROM rag_models WHERE enabled ORDER BY name,id'))
    return [row for row in rows if row['encrypted_key'] or os.environ.get(row['credential_env'])]


def fingerprint(value: dict):
    fields = {k: value[k] for k in ('kind', 'base_url', 'model', 'parameters')}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def load(model_id, kind=None):
    row = db.one('SELECT * FROM rag_models WHERE id=%s', (str(model_id),))
    if not row or not row['enabled']:
        raise HTTPException(503, '模型未配置或已停用')
    if kind and row['kind'] != kind:
        raise HTTPException(400, f'需要 {kind} 模型')
    return row


def master_key():
    value = os.environ.get('RAG_MODEL_MASTER_KEY', '')
    if len(value) < 32:
        raise HTTPException(503, '服务端尚未初始化模型加密密钥')
    return value


def save_key(conn, model_id, secret):
    if secret is not None:
        value = secret.get_secret_value().strip()
        if not value or any(ord(c) < 32 or ord(c) > 126 for c in value):
            raise HTTPException(422, 'API Key 含有无效字符')
        conn.execute("UPDATE rag_models SET encrypted_key=pgp_sym_encrypt(%s,%s,'cipher-algo=aes256') WHERE id=%s",
                     (value, master_key(), model_id))


def public(row):
    result = {k: row[k] for k in ('id','name','kind','base_url','model','credential_env','parameters','enabled','fingerprint','updated_at')}
    result['credential_configured'] = bool(row.get('encrypted_key') or os.environ.get(row['credential_env']))
    if row['kind'] == 'LLM':
        result['system_prompt'] = row.get('system_prompt') or EXHIBIT_PROMPT
    return result


def provider_key(config):
    if config.get('encrypted_key'):
        key = db.one('SELECT pgp_sym_decrypt(%s::bytea,%s) AS value', (config['encrypted_key'], master_key()))['value']
    else:
        key = os.environ.get(config['credential_env'])
    if not key:
        raise HTTPException(503, '请在模型连接页面填写供应商 API Key')
    return key


def custom_voices(config):
    if config['base_url'] != 'https://api.siliconflow.cn/v1':
        raise HTTPException(422, '此供应商尚未适配账户音色同步')
    try:
        response = httpx.get(config['base_url'] + '/audio/voice/list',
                             headers={'Authorization': 'Bearer ' + provider_key(config)},
                             timeout=15, follow_redirects=False)
        if response.status_code != 200:
            raise HTTPException(502, f'音色列表服务 HTTP {response.status_code}')
        body = response.json()
        rows = body.get('result', body.get('data')) if isinstance(body, dict) else body
        if not isinstance(rows, list):
            raise ValueError()
        result = []
        for row in rows:
            if row.get('model', row.get('modelName')) not in (None, config['model']):
                continue
            uri = row['uri']
            if not isinstance(uri, str) or not uri:
                raise ValueError()
            result.append({'id': uri, 'name': row.get('customName') or uri})
        return result
    except httpx.TimeoutException:
        raise HTTPException(504, '音色同步超时') from None
    except (httpx.HTTPError, ValueError, KeyError, AttributeError):
        raise HTTPException(502, '无法读取供应商音色列表') from None


def call(config, endpoint, payload=None, files=None, namespace=None, binary=False, include_media_type=False):
    key = provider_key(config)
    if not _limit.acquire(blocking=False):
        raise HTTPException(429, '模型并发额度已满')
    start = time.monotonic()
    success, usage = False, {}
    try:
        fields = {**config['parameters'], **(payload or {}), 'model': config['model']}
        with httpx.Client(timeout=httpx.Timeout(settings().model_timeout, connect=10), follow_redirects=False) as client:
            args = {'data': fields, 'files': files} if files else {'json': fields}
            with client.stream('POST', config['base_url'] + '/' + endpoint,
                               headers={'Authorization': f'Bearer {key}'}, **args) as response:
                if response.status_code >= 400 or response.is_redirect:
                    raise HTTPException(502, f'模型服务 HTTP {response.status_code}')
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > 32 * 1024 * 1024:
                        raise HTTPException(502, '模型响应过大')
        if binary:
            if not content or not response.headers.get('content-type', '').startswith(('audio/', 'application/octet-stream')):
                raise HTTPException(502, 'TTS 未返回音频')
            result = (bytes(content), response.headers["content-type"]) if include_media_type else bytes(content)
        else:
            try:
                result = json.loads(content)
                if not isinstance(result, dict):
                    raise ValueError()
                usage = result.get('usage') or {}
            except (ValueError, TypeError):
                raise HTTPException(502, '模型返回非法 JSON') from None
        success = True
        return result
    except httpx.TimeoutException:
        raise HTTPException(504, '模型调用超时；未自动重试') from None
    except httpx.HTTPError:
        raise HTTPException(502, '模型网络连接失败') from None
    finally:
        _limit.release()
        def token(name):
            v = usage.get(name) if isinstance(usage, dict) else None
            return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
        db.execute('''INSERT INTO rag_usage(model_id,model,kind,namespace,input_tokens,output_tokens,
                   characters,latency_ms,success) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                   (config['id'], config['model'], config['kind'], namespace, token('prompt_tokens'),
                    token('completion_tokens'), len((payload or {}).get('input', '')) if config['kind'] == 'TTS' else None,
                    int((time.monotonic()-start)*1000), success))


def embed(config, texts, namespace=None):
    data = call(config, 'embeddings', {'input': texts}, namespace=namespace)
    try:
        rows = data['data']
        if len(rows) != len(texts) or sorted(r['index'] for r in rows) != list(range(len(texts))):
            raise ValueError()
        vectors = [r['embedding'] for r in sorted(rows, key=lambda r: r['index'])]
        dim = len(vectors[0])
        if not 1 <= dim <= 16000:
            raise ValueError()
        for vector in vectors:
            if len(vector) != dim or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in vector):
                raise ValueError()
            if sum(v*v for v in vector) <= 0:
                raise ValueError()
        return vectors
    except (KeyError, ValueError, TypeError, IndexError):
        raise HTTPException(502, 'Embedding 响应缺失、维度不一致或含无效数值') from None


def completion(config, messages, namespace=None):
    result = call(config, 'chat/completions', {'messages': messages}, namespace=namespace)
    try:
        content = result['choices'][0]['message']['content']
        if not isinstance(content, str) or not content.strip():
            raise ValueError()
        return content
    except (KeyError, ValueError, TypeError, IndexError):
        raise HTTPException(502, 'LLM 响应缺少文本') from None


def probe(config):
    started = time.monotonic()
    kind = config['kind']
    try:
        if kind == 'LLM':
            parameters = dict(config['parameters'])
            parameters['max_tokens'] = min(parameters.get('max_tokens', 64), 64)
            completion({**config, 'parameters': parameters}, [{'role': 'user', 'content': '请只回答 OK'}])
            detail = '已收到模型文本回复'
        elif kind == 'EMBEDDING':
            vector, = embed(config, ['连接测试'])
            detail = f'已返回 {len(vector)} 维向量'
        elif kind == 'RERANK':
            response = call(config, 'rerank', {'query': '安全', 'documents': ['安全生产'], 'top_n': 1})
            rows = response.get('results')
            row = rows[0] if isinstance(rows, list) and len(rows) == 1 else None
            score = row.get('relevance_score') if isinstance(row, dict) else None
            if type(score) not in (int, float) or not math.isfinite(score) or row.get('index') != 0:
                raise HTTPException(502, '重排接口未返回有效的排序分数')
            detail = '已返回测试文档的排序分数'
        elif kind == 'ASR':
            sample = io.BytesIO()
            with wave.open(sample, 'wb') as wav:
                wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                wav.writeframes(bytes(32000))
            result = call(config, 'audio/transcriptions', files={'file': ('test.wav', sample.getvalue(), 'audio/wav')})
            if not isinstance(result.get('text'), str):
                raise HTTPException(502, '语音识别接口未返回文本字段')
            detail = '已完成 1 秒静音样本请求'
        elif kind == 'TTS':
            audio = speech(config, '欢迎来到安全体验中心。请跟随讲解员有序参观。')
            detail = f'已收到 {len(audio)} 字节音频'
        else:
            raise HTTPException(422, '未知模型类型')
    except HTTPException as exc:
        reasons = {'401': '供应商拒绝了 API Key', '403': '当前凭据无权访问该模型',
                   '404': '请检查服务地址和模型 ID', '429': '供应商限流或额度不足'}
        if str(exc.detail).startswith('模型服务 HTTP '):
            reason = reasons.get(exc.detail.split()[-1], '请核对供应商配置或稍后再试')
            raise HTTPException(502, f'{exc.detail} · {reason}') from None
        raise
    return {'detail': detail, 'latency_ms': round((time.monotonic() - started) * 1000)}


def speech_input(config, text):
    if config['model'] == 'fnlp/MOSS-TTSD-v0.5' and not re.search(r'\[S[12]\]', text):
        text = '[S1]' + text
    return text


def speech(config, text, namespace=None):
    return call(config, 'audio/speech', {'input': speech_input(config, text), 'response_format': 'mp3'},
                namespace=namespace, binary=True)
