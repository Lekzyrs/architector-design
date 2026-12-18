"""Networked smoke test using the public whisper.cpp speech sample."""
import base64
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interview_voice
import setup_voice


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / 'Voice test'
        assert not interview_voice.capability(root)['available']
        print('Installing model and isolated speech engine')
        setup_voice.setup(root, in_app=True)
        assert interview_voice.local_python(root)
        assert setup_voice.install(root)['available']
        print('Installation and repeat setup passed')
        sample = subprocess.check_output([
            'curl', '-q', '-fsSL', '--retry', '2', '--max-time', '60',
            'https://raw.githubusercontent.com/ggml-org/whisper.cpp/v1.7.6/samples/jfk.wav'])
        assert hashlib.sha256(sample).hexdigest() == '59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e'
        with wave.open(io.BytesIO(sample)) as audio:
            assert audio.getparams()[:3] == (1, 2, interview_voice.SAMPLE_RATE)
            data = base64.b64encode(audio.readframes(audio.getnframes())).decode('ascii')
        result = interview_voice.transcribe(root, {'audio': data})
        print(result['text'])
        assert 'your country' in result['text'].lower()


if __name__ == '__main__':
    main()
