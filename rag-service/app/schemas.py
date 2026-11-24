import json
import re
from typing import Literal
from uuid import UUID
from urllib.parse import urlparse
from pydantic import BaseModel, SecretStr, Field, ConfigDict, model_validator, field_validator
from .settings import settings


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)


class ModelInput(Input):
    system_prompt: str | None = Field(default=None, max_length=8000)
    name: str = Field(min_length=1, max_length=100)
    kind: Literal['LLM', 'EMBEDDING', 'RERANK', 'ASR', 'TTS']
    base_url: str = Field(max_length=500)
    model: str = Field(min_length=1, max_length=200)
    api_key: SecretStr | None = Field(default=None, min_length=1, max_length=4096, exclude=True)
    credential_env: str = Field(default='RAG_CREDENTIAL_UNSET', pattern=r'^RAG_CREDENTIAL_[A-Z0-9_]+$', max_length=100)
    parameters: dict = Field(default_factory=dict)
    enabled: bool = True

    @model_validator(mode='after')
    def valid(self):
        if self.system_prompt and self.kind != 'LLM':
            raise ValueError('仅 LLM 支持默认提示词')
        url = urlparse(self.base_url)
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('base_url 不合法')
        if url.scheme != 'https' and not (settings().allow_http_models and url.scheme == 'http'):
            raise ValueError('模型 URL 必须 HTTPS；内网 HTTP 需要显式开启 RAG_ALLOW_HTTP_MODELS')
        self.base_url = self.base_url.rstrip('/')
        allowed = {'LLM': {'temperature', 'max_tokens', 'top_p'}, 'EMBEDDING': {'dimensions'},
                   'RERANK': set(), 'TTS': {'voice', 'speed', 'gain', 'sample_rate'}, 'ASR': {'language'}}
        for key, value in self.parameters.items():
            if key not in allowed[self.kind]:
                raise ValueError(f'不支持参数 {key}')
            if key in {'voice', 'language'}:
                if not isinstance(value, str) or not value.strip() or len(value) > 200:
                    raise ValueError(f'{key} 必须为非空字符串')
            elif isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f'{key} 必须为数字')
            else:
                ranges = {'temperature': (0, 2), 'max_tokens': (1, 131072), 'top_p': (0.001, 1),
                          'dimensions': (1, 16000), 'speed': (0.25, 4), 'gain': (-10, 10), 'sample_rate': (8000, 192000)}
                low, high = ranges[key]
                if not low <= value <= high:
                    raise ValueError(f'{key} 超出范围')
                if key in {'dimensions', 'sample_rate', 'max_tokens'} and int(value) != value:
                    raise ValueError(f'{key} 必须为整数')
        if (self.enabled and self.kind == 'TTS' and url.hostname == 'api.siliconflow.cn'
                and self.model in {'fnlp/MOSS-TTSD-v0.5', 'FunAudioLLM/CosyVoice2-0.5B'}):
            if not self.parameters.get('voice'):
                raise ValueError(f'请填写音色 ID，例如 {self.model}:alex')
            if self.parameters.get('sample_rate', 44100) not in (32000, 44100):
                raise ValueError('此连接使用 MP3，采样率请选 32000 或 44100 Hz')
        return self


class KeyInput(Input):
    name: str = Field(min_length=1, max_length=100)
    namespace: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    scopes: list[Literal['read', 'write', 'query', 'invoke']] = Field(min_length=1, max_length=4)


ChunkStrategy = Literal['fixed', 'recursive', 'heading', 'qa', 'auto']


class KBInput(Input):
    namespace: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    name: str = Field(min_length=1, max_length=100)
    embedding_model_id: UUID
    chunk_size: int = Field(default=900, ge=100, le=4000, strict=True)
    chunk_overlap: int = Field(default=150, ge=0, le=1000, strict=True)
    strategy: ChunkStrategy = 'recursive'
    max_documents: int = Field(default=30, ge=1, le=10000)
    max_bytes: int = Field(default=314572800, ge=1024, le=10737418240)

    @model_validator(mode='after')
    def overlap(self):
        if self.chunk_overlap >= self.chunk_size // 2:
            raise ValueError('chunk_overlap 必须小于 chunk_size 的一半')
        return self


class TextDocument(Input):
    filename: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=2_000_000)
    metadata: dict = Field(default_factory=dict)


class DocumentPatch(Input):
    metadata: dict | None = None
    enabled: bool | None = None


class Search(Input):
    kb_ids: list[UUID] = Field(min_length=1, max_length=10)
    query: str = Field(min_length=1, max_length=4000)
    mode: Literal['vector', 'keyword', 'hybrid'] = 'hybrid'
    top_k: int = Field(default=5, ge=1, le=50, strict=True)
    candidate_k: int = Field(default=30, ge=1, le=200, strict=True)
    min_score: float = Field(default=0, ge=-1, le=1)
    metadata_filter: dict = Field(default_factory=dict)
    document_ids: list[UUID] = Field(default_factory=list, max_length=100)
    rerank_model_id: UUID | None = None
    rerank_enabled: bool = True
    neighbor_window: int = Field(default=0, ge=0, le=2, strict=True)
    rewrite_model_id: UUID | None = None

    @model_validator(mode='after')
    def limits(self):
        if self.candidate_k < self.top_k:
            raise ValueError('candidate_k 不得小于 top_k')
        if len(json.dumps(self.metadata_filter)) > 8192:
            raise ValueError('metadata_filter 超过 8KB')
        return self


class Chat(Input):
    retrieval: Search
    llm_model_id: UUID
    max_context_chars: int = Field(default=16000, ge=1000, le=64000)


class TTS(Input):
    model_id: UUID
    text: str = Field(min_length=1, max_length=4000)


class Feedback(Input):
    relevant: bool
    note: str = Field(default='', max_length=2000)


class EvalCase(Input):
    query: str = Field(min_length=1, max_length=4000)
    relevant_document_ids: list[UUID] = Field(min_length=1, max_length=100)


class Evaluation(Input):
    retrieval: Search
    cases: list[EvalCase] = Field(min_length=1, max_length=50)
