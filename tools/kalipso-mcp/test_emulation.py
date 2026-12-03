from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import emulation
import setup_emulator


class EmulationTests(unittest.TestCase):
    def test_physical_device_cannot_be_stopped(self):
        with self.assertRaises(ValueError):
            emulation.stop('24146A0157')
        with self.assertRaises(ValueError):
            emulation.debug_root('24146A0157')

    def test_invalid_start_parameters(self):
        for avd, port in (('../escape', 5580), ('valid', 5581), ('valid', 22)):
            with self.assertRaises(ValueError):
                emulation.start(avd, port)

    def test_missing_avd(self):
        with patch.object(emulation, 'status', return_value={'avds': []}):
            with self.assertRaises(ValueError):
                emulation.start('missing')

    def test_archive_path_traversal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as stream:
                stream.writestr('../escaped.txt', 'bad')
            with self.assertRaises(ValueError):
                setup_emulator.extract(archive, root / 'out')
            self.assertFalse((root / 'escaped.txt').exists())

    def test_valid_archive_and_checksum(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / 'good.zip'
            with zipfile.ZipFile(archive, 'w') as stream:
                stream.writestr('folder/a.txt', 'hello')
            setup_emulator.extract(archive, root / 'out')
            target = root / 'out/folder/a.txt'
            self.assertEqual(target.read_text(), 'hello')
            self.assertEqual(setup_emulator.checksum_file(target, '0' * 40),
                             'aaf4c61ddcc5e8a2dabede0f3b482cd9aea9434d')


if __name__ == '__main__':
    unittest.main()
