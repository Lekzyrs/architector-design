"""Transcribe microphone recordings locally and return their draft text."""

import base64
import binascii
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import wave

from block_contracts import ContractError
from project_store import ProjectStore


SAMPLE_RATE = 16_000
MAX_SECONDS = 300
MAX_BYTES = SAMPLE_RATE * 2 * MAX_SECONDS
LOCK = threading.Lock()
UNAVAILABLE = 'Локальный распознаватель речи ещё не установлен.'
INVALID = 'Запись повреждена или превышает предел в пять минут.'
EMPTY = 'Речь не распознана. Попробуйте ещё раз.'
FAILED = 'Не удалось расшифровать запись. Попробуйте ещё раз.'


def equipment(root):
    bundle = ProjectStore(root).path('workspace/interviews/speech')
    configured_bin = os.environ.get('ARCHITECT_INTERVIEW_WHISPER_BIN')
    executable = (shutil.which(str(Path(configured_bin).expanduser())) if configured_bin
                  else shutil.which(str(bundle / 'whisper-cli')) or shutil.which('whisper-cli'))
    configured_model = os.environ.get('ARCHITECT_INTERVIEW_WHISPER_MODEL')
    model = Path(configured_model).expanduser() if configured_model else bundle / 'ggml-base-q5_1.bin'
    return executable, model


def engine_python(directory):
    return directory / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def engine_path(root):
    return ProjectStore(root).path('workspace/interviews/speech/engine-v1')


def local_python(root):
    directory = engine_path(root)
    python = engine_python(directory)
    if not os.environ.get('ARCHITECT_INTERVIEW_WHISPER_BIN') and (directory / 'ready').is_file() and python.is_file():
        return python


def worker(python, model):
    return [str(python), '-I', str(Path(__file__).with_name('voice_worker.py')), str(model.resolve())]


def capability(root):
    executable, model = equipment(root)
    return {'available': bool((executable or local_python(root)) and model.is_file()), 'sample_rate': SAMPLE_RATE, 'max_seconds': MAX_SECONDS}


def transcribe(root, body):
    encoded = body.get('audio')
    if not isinstance(encoded, str) or len(encoded) > ((MAX_BYTES + 2) // 3) * 4:
        raise ContractError(INVALID)
    try:
        audio = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ContractError(INVALID) from None
    if len(audio) > MAX_BYTES or len(audio) % 2:
        raise ContractError(INVALID)
    if len(audio) < SAMPLE_RATE // 2 or not any(audio):
        raise ContractError(EMPTY, 422)

    executable, model = equipment(root)
    python = None if executable else local_python(root)
    if not (executable or python) or not model.is_file():
        raise ContractError(UNAVAILABLE, 503)
    if not LOCK.acquire(blocking=False):
        raise ContractError('Локальная диктовка ещё обрабатывает предыдущую запись.', 409)
    try:
        with tempfile.TemporaryDirectory(prefix='architect-interview-audio-') as directory:
            file = Path(directory) / 'response.wav'
            output = Path(directory) / 'response-text'
            with wave.open(str(file), 'wb') as recording:
                recording.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
                recording.writeframes(audio)

            if python:
                command = worker(python, model) + [str(file), str(output.with_suffix('.txt'))]
            else:
                command = [executable, '-m', str(model), '-f', str(file), '-l', 'auto',
                           '-t', str(min(6, os.cpu_count() or 1)), '-nt', '-np', '-otxt', '-of', str(output)]
            result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
            if result.returncode != 0:
                raise ContractError(FAILED, 502)
            text = ' '.join(output.with_suffix('.txt').read_text(encoding='utf-8').split())
            if not text:
                raise ContractError(EMPTY, 422)
            return {'text': text}
    except subprocess.TimeoutExpired:
        raise ContractError('Локальная расшифровка заняла слишком много времени. Попробуйте более короткий ответ.', 504) from None
    except (OSError, UnicodeError):
        raise ContractError(FAILED, 502) from None
    finally:
        LOCK.release()
