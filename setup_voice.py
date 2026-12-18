"""Set up local Mock Interview dictation from the command line."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from app_config import data_root
from interview_voice import equipment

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
        subprocess.run(['curl', '-fL', '--proto', '=https', '--retry', '2', '--max-time', '600',
                        '-o', str(download), url], check=True)
        if checksum(download) != MODEL_SHA256:
            raise RuntimeError('Model checksum mismatch. Download discarded.')
        download.replace(model)


def setup(root):
    executable, model = equipment(root)
    custom = os.environ.get('ARCHITECT_INTERVIEW_WHISPER_MODEL')
    if custom and not model.is_file():
        raise RuntimeError('Check ARCHITECT_INTERVIEW_WHISPER_MODEL.')
    if not executable and os.environ.get('ARCHITECT_INTERVIEW_WHISPER_BIN'):
        raise RuntimeError('Check ARCHITECT_INTERVIEW_WHISPER_BIN.')
    if not executable and sys.platform == 'darwin' and shutil.which('brew'):
        subprocess.run(['brew', 'install', 'whisper-cpp'], check=True)
        executable, _ = equipment(root)
    if not executable:
        raise RuntimeError('Install whisper.cpp and put whisper-cli on PATH, then rerun setup.')
    if not custom:
        install_model(model)


if __name__ == '__main__':
    try:
        setup(data_root())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
    print('Local dictation is ready. Reload Mock Interview.')
