import codecs
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import editing
import server


class EditingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.file = self.root / "test.css"
        self.backups = self.root / "backups"

    def change(self, data, old="hello", new="world"):
        self.file.write_bytes(data)
        return editing.replace(self.file, editing.digest(data), old, new,
                               1, self.backups)

    def test_preserves_encodings_and_newlines(self):
        samples = [b"hello\r\n", codecs.BOM_UTF8 + b"hello\r\n",
                   b"hello \xe9\r\n",
                   codecs.BOM_UTF16_LE + "hello\r\n".encode("utf-16-le"),
                   codecs.BOM_UTF16_BE + "hello\r\n".encode("utf-16-be")]
        for sample in samples:
            with self.subTest(sample=sample):
                result = self.change(sample)
                self.assertEqual(Path(result['backup']).read_bytes(), sample)
                content, encoding = editing.decode(sample)
                expected = editing.encode(content.replace('hello', 'world'),
                                          encoding)
                self.assertEqual(self.file.read_bytes(), expected)

    def test_stale_hash_does_not_write(self):
        self.file.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            editing.replace(self.file, '0' * 64, 'changed', 'bad', 1,
                            self.backups)
        self.assertEqual(self.file.read_bytes(), b'changed')
        self.assertFalse(self.backups.exists())

    def test_ambiguous_replacement_does_not_write(self):
        with self.assertRaises(ValueError):
            self.change(b'hello hello')
        self.assertEqual(self.file.read_bytes(), b'hello hello')

    def test_encoding_error_does_not_write(self):
        with self.assertRaises(UnicodeEncodeError):
            self.change(b'hello \xe9', new='\u2603')
        self.assertEqual(self.file.read_bytes(), b'hello \xe9')

    def test_noop_does_not_create_backup(self):
        result = self.change(b'hello', new='hello')
        self.assertFalse(result['changed'])
        self.assertFalse(self.backups.exists())

    def test_restore_and_stale_restore(self):
        with patch.object(server, 'ROOT', self.root):
            self.file.write_bytes(b'hello')
            original = editing.digest(b'hello')
            change = server.edit_project_text('test.css', original,
                                               'hello', 'world')
            with self.assertRaises(ValueError):
                server.restore_project_text('test.css', original, original)
            server.restore_project_text('test.css', change['sha256'], original)
        self.assertEqual(self.file.read_bytes(), b'hello')

    def test_binary_and_source_are_not_editable(self):
        (self.root / 'Source').mkdir()
        (self.root / 'Source/object.txt').write_text('hello')
        (self.root / 'project.mfs').write_bytes(b'hello')
        with patch.object(server, 'ROOT', self.root):
            for path in ('Source/object.txt', 'project.mfs'):
                with self.assertRaises(ValueError):
                    server.edit_project_text(path, editing.digest(b'hello'),
                                             'hello', 'world')

    def test_concurrent_change_before_replace(self):
        self.file.write_bytes(b'newer')
        with self.assertRaises(ValueError):
            editing.atomic_write(self.file, b'old', b'bad')
        self.assertEqual(self.file.read_bytes(), b'newer')
        self.assertEqual(list(self.root.glob('.kalipso-*')), [])


if __name__ == '__main__':
    unittest.main()
