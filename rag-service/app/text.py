"""Deterministic parsing, chunking and rank fusion, independent of model vendors."""
from io import BytesIO
import logging
import re
import zipfile


def extract(filename: str, data: bytes) -> list[dict]:
    suffix = filename.rsplit('.', 1)[-1].lower()
    if suffix in {'txt', 'md', 'csv'}:
        pages = [{'page': 1, 'text': data.decode('utf-8-sig')}]
    elif suffix == 'pdf':
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ValueError('不支持加密 PDF')
        pages = [{'page': i + 1, 'text': page.extract_text() or ''} for i, page in enumerate(reader.pages)]
    elif suffix == 'docx':
        from docx import Document
        from docx.text.paragraph import Paragraph
        with zipfile.ZipFile(BytesIO(data)) as archive:
            if sum(x.file_size for x in archive.infolist()) > 100 * 1024 * 1024:
                raise ValueError('DOCX 解压后超过 100MiB')
        document = Document(BytesIO(data))
        lines, headings, offset = [], [], 0
        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                line = block.text.strip()
                if not line:
                    continue
                if block.style and block.style.name.startswith('Heading '):
                    headings.append(offset)
            else:
                line = '\n'.join(' | '.join(c.text for c in row.cells) for row in block.rows).strip()
                if not line:
                    continue
            line = line.replace('\x00', '').replace('\r\n', '\n')
            lines.append(line)
            offset += len(line) + 1
        pages = [{'page': None, 'text': '\n'.join(lines), 'headings': headings}]
    else:
        raise ValueError('仅支持 UTF-8 TXT/MD/CSV、PDF、DOCX')
    for page in pages:
        page['text'] = page['text'].replace('\x00', '').replace('\r\n', '\n').strip()
    pages = [p for p in pages if p['text']]
    if not pages:
        raise ValueError('未提取到文字；扫描件需先 OCR')
    if sum(len(p['text']) for p in pages) > 2_000_000:
        raise ValueError('解析后文本超过 200 万字符')
    return pages


STRUCTURE = {
    'heading': re.compile(r'^(?:#{1,6}[ \t]+\S|第[一二三四五六七八九十百零〇\d]+[章节篇][ \t　：:]?.*)', re.M),
    'qa': re.compile(r'^[ \t]*(?:问题|问|Question|Q)[ \t]*[0-9]*[ \t]*[:：]', re.M | re.I),
}


def analyze(content):
    if STRUCTURE['qa'].search(content):
        return 'qa'
    if STRUCTURE['heading'].search(content):
        return 'heading'
    return 'recursive'


def chunks(pages: list[dict], size: int, overlap: int, strategy: str) -> list[dict]:
    if overlap < 0 or size <= overlap or size < 1:
        raise ValueError('分段长度必须大于重叠长度')
    result = []
    for page in pages:
        text = page['text']
        method = analyze(text) if strategy == 'auto' else strategy
        if strategy == 'auto' and method == 'recursive' and page.get('headings'):
            method = 'heading'
        if method in STRUCTURE:
            cuts = {0, len(text), *(m.start() for m in STRUCTURE[method].finditer(text))}
            if method == 'heading':
                cuts.update(page.get('headings', []))
            cuts = sorted(cuts)
            for left, right in zip(cuts, cuts[1:]):
                for part in chunks([{'text': text[left:right], 'page': page['page']}], size, overlap, 'recursive'):
                    result.append({**part, 'start': left + part['start'], 'end': left + part['end'],
                                   'ordinal': len(result), 'method': method})
            continue
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            if method == 'recursive' and end < len(text):
                for separator in ['\n\n', '\n', '。', '. ', '；', ' ']:
                    boundary = text.rfind(separator, start + size // 2, end)
                    if boundary >= 0:
                        end = boundary + len(separator)
                        break
            part = text[start:end]
            if part.strip():
                result.append({'text': part, 'page': page['page'], 'start': start, 'end': end,
                               'ordinal': len(result), 'method': method})
            if end == len(text):
                break
            start = max(start + 1, end - overlap)
    return result


def terms(text: str) -> str:
    import jieba
    jieba.setLogLevel(logging.ERROR)
    return ' '.join(t.lower() for t in jieba.cut_for_search(text) if re.search(r'\w', t))


def fuse(rankings: list[list[dict]], constant: int = 60) -> list[dict]:
    merged = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            key = str(item['id'])
            if key not in merged:
                merged[key] = {**item, 'score': 0.0}
            merged[key]['score'] += 1 / (constant + rank)
            for name in ('vector_score', 'keyword_score'):
                if name in item:
                    merged[key][name] = item[name]
    return sorted(merged.values(), key=lambda item: (-item['score'], str(item['id'])))
