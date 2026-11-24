"""Framework-independent retrieval tool. Requires httpx and scoped API credentials."""
import os
import httpx

TOOL = {
    'type': 'function',
    'function': {
        'name': 'search_enterprise_knowledge',
        'description': '检索企业知识库，返回资料内容及可引用的文档和页码。',
        'parameters': {
            'type': 'object',
            'properties': {'query': {'type': 'string', 'description': '需要检索的具体问题'}},
            'required': ['query'],
            'additionalProperties': False,
        },
    },
}


def search_enterprise_knowledge(query: str) -> dict:
    """Dispatch this function from an agent's tool-call handler; never expose the key to the model."""
    with httpx.Client(timeout=90) as client:
        response = client.post(
            os.environ.get('RAG_API_URL', 'http://localhost:8080') + '/v1/retrieve',
            headers={'Authorization': 'Bearer ' + os.environ['RAG_AGENT_KEY']},
            json={'kb_ids': os.environ['RAG_KB_IDS'].split(','), 'query': query,
                  'mode': 'hybrid', 'top_k': 5, 'candidate_k': 30},
        )
        response.raise_for_status()
        return response.json()
