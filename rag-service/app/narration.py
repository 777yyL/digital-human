"""Generate locally stored exhibition narration from queued entries."""
import io
import logging
import re
import wave
from pathlib import Path
from fastapi import HTTPException
from . import db, models

DIRECTORY = Path('/service/narration')


def segments(text):
    remaining = text.strip()
    while remaining:
        end = min(len(remaining), 240)
        if end < len(remaining):
            breaks = list(re.finditer(r'[。！？；，、\n ]', remaining[:end]))
            if breaks:
                end = breaks[-1].end()
        yield remaining[:end]
        remaining = remaining[end:].lstrip()


def generate(entry):
    configured = models.available('TTS')
    if not configured:
        raise HTTPException(503, '请先配置并启用 TTS 模型')
    model = configured[0]
    target = DIRECTORY / f"{entry['id']}.wav"
    temp = target.with_suffix('.tmp')
    try:
        with wave.open(str(temp), 'wb') as output:
            fmt = None
            for part in segments(entry['content']):
                data = models.call(model, 'audio/speech', {'input': models.speech_input(model, part),
                                   'response_format': 'wav'}, namespace='exhibition', binary=True)
                with wave.open(io.BytesIO(data)) as source:
                    current = (source.getnchannels(), source.getsampwidth(), source.getframerate())
                    if fmt is None:
                        fmt = current
                        output.setparams((*fmt, 0, 'NONE', 'not compressed'))
                    frames = source.readframes(source.getnframes())
                    if not frames or fmt != current:
                        raise ValueError('无效音频分段')
                    output.writeframes(frames)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def process_one():
    with db.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock_shared(73629142)")
        entry = conn.execute("""SELECT id,content FROM exhibit_entries WHERE audio_status='pending'
                                ORDER BY position,id LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if not entry:
            return False
        try:
            generate(entry)
        except Exception as error:
            logging.exception('Narration generation failed for %s', entry['id'])
            detail = error.detail if isinstance(error, HTTPException) else 'WAV 生成或写入失败，请检查 worker 日志'
            conn.execute("UPDATE exhibit_entries SET audio_status='failed',audio_error=%s WHERE id=%s",
                         (detail, entry['id']))
        else:
            conn.execute("UPDATE exhibit_entries SET audio_status='ready',audio_type='audio/wav',audio_error=NULL WHERE id=%s",
                         (entry['id'],))
    return True
