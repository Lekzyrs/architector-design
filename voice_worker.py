"""Run inside the optional, isolated whisper.cpp environment."""
import sys
import wave
from pathlib import Path


def main(model, *files):
    import numpy as np
    from pywhispercpp.model import Model

    recognizer = Model(model, language='auto', print_progress=False, print_realtime=False)
    if files:
        recording, output = files
        with wave.open(recording, 'rb') as audio:
            samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
        segments = recognizer.transcribe(samples.astype(np.float32) / 32768)
        Path(output).write_text(' '.join(s.text for s in segments), encoding='utf-8')


if __name__ == '__main__':
    main(*sys.argv[1:])
