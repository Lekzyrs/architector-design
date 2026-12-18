import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import setup_voice


class VoiceSetupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.model = Path(folder.name) / 'speech' / 'model.bin'

    @staticmethod
    def download(args, check):
        Path(args[args.index('-o') + 1]).write_bytes(b'model')

    @patch('setup_voice.MODEL_SHA256', hashlib.sha256(b'model').hexdigest())
    def test_download_once(self):
        with patch('setup_voice.subprocess.run', side_effect=self.download) as run:
            setup_voice.install_model(self.model)
            setup_voice.install_model(self.model)
            run.assert_called_once()
        self.assertEqual(self.model.read_bytes(), b'model')

    def test_corrupt_download_is_discarded(self):
        with patch('setup_voice.subprocess.run', side_effect=self.download):
            with self.assertRaisesRegex(RuntimeError, 'checksum'):
                setup_voice.install_model(self.model)
        self.assertEqual(list(self.model.parent.iterdir()), [])

    def test_preserve_existing_model(self):
        self.model.parent.mkdir()
        self.model.write_bytes(b'custom')
        with self.assertRaisesRegex(RuntimeError, 'Unexpected model'):
            setup_voice.install_model(self.model)
        self.assertEqual(self.model.read_bytes(), b'custom')

    @patch.dict('os.environ', {}, clear=True)
    @patch('setup_voice.sys.platform', 'darwin')
    @patch('setup_voice.shutil.which', return_value='/opt/homebrew/bin/brew')
    def test_homebrew(self, which):
        with patch('setup_voice.equipment', side_effect=[(None, self.model), ('whisper-cli', self.model)]), \
                patch('setup_voice.subprocess.run') as run, patch('setup_voice.install_model') as install:
            setup_voice.setup(self.model.parent)
            run.assert_called_once_with(['brew', 'install', 'whisper-cpp'], check=True)
            install.assert_called_once_with(self.model)

    @patch.dict('os.environ', {}, clear=True)
    @patch('interview_voice.shutil.which', return_value=None)
    def test_in_app_setup_reuses_engine_without_homebrew(self, which):
        root = self.model.parent.parent
        model = setup_voice.equipment(root)[1]
        model.parent.mkdir(parents=True)
        model.touch()
        self.enterContext(patch('setup_voice.MODEL_SHA256', hashlib.sha256(b'').hexdigest()))

        def simulate(command, **kwargs):
            if 'venv' in command:
                python = setup_voice.engine_python(Path(command[-1]))
                python.parent.mkdir(parents=True)
                python.touch()

        with patch('setup_voice.subprocess.run', side_effect=simulate) as run:
            self.assertTrue(setup_voice.install(root)['available'])
            self.assertTrue(setup_voice.install(root)['available'])
            self.assertEqual(run.call_count, 3)
            self.assertIn('venv', run.call_args_list[0].args[0])
            self.assertIn('--only-binary=:all:', run.call_args_list[1].args[0])

    @patch.dict('os.environ', {}, clear=True)
    @patch('setup_voice.equipment')
    @patch('setup_voice.install_model')
    def test_failed_install_can_retry(self, download, equipment):
        root = self.model.parent.parent
        equipment.return_value = (None, self.model)
        with patch('setup_voice.subprocess.run', side_effect=OSError('failed')):
            with self.assertRaises(setup_voice.ContractError) as failure:
                setup_voice.install(root)
        self.assertEqual(failure.exception.status, 503)
        self.assertFalse(setup_voice.engine_path(root).exists())
        self.assertFalse(setup_voice.INSTALL_LOCK.locked())
