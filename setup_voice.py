"""Set up local Mock Interview dictation on demand."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from app_config import data_root
from block_contracts import ContractError
from interview_voice import capability, engine_path, engine_python, equipment, local_python, worker

INSTALL_LOCK = threading.Lock()

MODEL_SHA256 = '422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898'


def checksum(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def install_model(model):
    if model.exists():
        if checksum(model) != MODEL_SHA256:
            raise RuntimeError(f'Unexpected model at {model}. Move it aside or set ARCHITECT_INTERVIEW_WHISPER_MODEL.')
        return
    model.parent.mkdir(parents=True, exist_ok=True)
    url = f'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{model.name}'
    with tempfile.TemporaryDirectory(dir=model.parent) as directory:
        download = Path(directory) / model.name
        subprocess.run(['curl', '-q', '-fsSL', '--proto', '=https', '--retry', '2', '--max-time', '600',
                        '-o', str(download), url], check=True)
        if checksum(download) != MODEL_SHA256:
            raise RuntimeError('Model checksum mismatch. Download discarded.')
        download.replace(model)


def install_engine(root, model):
    destination = engine_path(root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        directory = Path(staging) / 'engine'
        python = engine_python(directory)
        options = dict(check=True, timeout=300, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([sys.executable, '-I', '-m', 'venv', str(directory)], **options)
        subprocess.run([str(python), '-I', '-m', 'pip', '--isolated', 'install', '--disable-pip-version-check',
                        '--only-binary=:all:', 'pywhispercpp==1.5.1'], **options)
        subprocess.run(worker(python, model), **options)
        (directory / 'ready').touch()
        directory.rename(destination)


def setup(root, *, in_app=False):
    executable, model = equipment(root)
    custom = os.environ.get('ARCHITECT_INTERVIEW_WHISPER_MODEL')
    if custom and not model.is_file():
        raise RuntimeError('Check ARCHITECT_INTERVIEW_WHISPER_MODEL.')
    if not executable and os.environ.get('ARCHITECT_INTERVIEW_WHISPER_BIN'):
        raise RuntimeError('Check ARCHITECT_INTERVIEW_WHISPER_BIN.')
    if not in_app and not executable and not local_python(root) and sys.platform == 'darwin' and shutil.which('brew'):
        subprocess.run(['brew', 'install', 'whisper-cpp'], check=True)
        executable, _ = equipment(root)
    if not custom:
        install_model(model)
    if not executable and not local_python(root):
        install_engine(root, model)


def install(root):
    if not INSTALL_LOCK.acquire(blocking=False):
        raise ContractError('Установка уже идёт. Повторите попытку позже.', 409)
    try:
        setup(root, in_app=True)
        return capability(root)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise ContractError('Не удалось установить распознавание речи. Проверьте интернет и требования в README.', 503) from None
    finally:
        INSTALL_LOCK.release()


if __name__ == '__main__':
    try:
        setup(data_root())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
    print('Local dictation is ready. Reload Mock Interview.')
