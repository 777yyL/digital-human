"""Check the running Compose deployment without contacting any cloud provider."""
import json
from pathlib import Path
import subprocess
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main():
    env = dict(line.split('=', 1) for line in (ROOT / '.env').read_text().splitlines()
               if '=' in line and not line.startswith('#'))
    base = 'http://127.0.0.1:' + env.get('RAG_PORT', '8080')
    def call(method, path, body=None):
        headers = {'Authorization': 'Bearer ' + env['RAG_ADMIN_KEY']}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        with urlopen(Request(base+path, data=data, headers=headers, method=method), timeout=10) as response:
            return json.load(response)
    suffix = uuid4().hex
    model_id = kb_id = None
    try:
        model_id = call('POST', '/v1/admin/models', {
            'name': 'smoke-' + suffix, 'kind': 'EMBEDDING', 'model': 'no-cloud-test',
            'base_url': 'https://example.invalid/v1', 'credential_env': 'RAG_CREDENTIAL_SMOKE_' + suffix.upper(),
        })['id']
        kb_id = call('POST', '/v1/knowledge-bases', {
            'name': 'smoke-' + suffix, 'namespace': 'deployment-smoke', 'embedding_model_id': model_id,
        })['id']
        document = call('POST', f'/v1/knowledge-bases/{kb_id}/documents/text', {'filename': 'smoke.txt', 'text': 'Deployment smoke document.'})
        job = call('POST', f"/v1/documents/{document['id']}/index")
        for _ in range(30):
            state = call('GET', f"/v1/jobs/{job['id']}")
            if state['status'] == 'FAILED':
                break
            time.sleep(0.5)
        else:
            raise AssertionError('Separate worker did not consume the task')
        assert '凭据' in state['error'], state
        subprocess.run(['docker', 'compose', 'restart', 'api', 'worker'], cwd=ROOT, check=True, capture_output=True)
        for _ in range(60):
            try:
                call('GET', '/health')
                break
            except (URLError, ConnectionError):
                time.sleep(0.5)
        assert call('GET', f"/v1/documents/{document['id']}")['status'] == 'FAILED'
        assert call('GET', f'/v1/knowledge-bases/{kb_id}')['stats']['documents'] == 1
        print('PASS: deployed HTTP API, independent worker failure reporting, persistent data after container restart. No cloud requests.')
    finally:
        if kb_id:
            call('DELETE', f'/v1/knowledge-bases/{kb_id}')
        if model_id:
            call('DELETE', f'/v1/admin/models/{model_id}')


if __name__ == '__main__':
    main()
