import asyncio
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        scope = patch.object(server, 'ROOT', self.root)
        scope.start()
        self.addCleanup(scope.stop)
        (self.root / 'Style').mkdir()
        (self.root / 'Style/test.css').write_text('hello world')
        with sqlite3.connect(self.root / 'PDT.db') as db:
            db.execute('CREATE TABLE sample (id INTEGER)')
            db.execute('INSERT INTO sample VALUES (1)')
        db.close()

    def test_paths_and_binary(self):
        for path in ('../outside', 'C:/Windows/win.ini', 'PDT.db:stream'):
            with self.assertRaises(ValueError):
                server.project_path(path)
        with self.assertRaises(ValueError):
            server.read_project_text('PDT.db')

    def test_text(self):
        result = server.read_project_text('Style/test.css', 6, 5)
        self.assertEqual(result['text'], 'world')
        self.assertFalse(result['truncated'])

    def test_inventory_pagination(self):
        (self.root / 'Style/second.css').write_text('second')
        full = server.project_inventory(directory='Style')['files']
        first = server.project_inventory(directory='Style', limit=1)
        last = server.project_inventory(
            directory='Style', offset=first['next_offset'], limit=1
        )
        self.assertTrue(first['truncated'])
        self.assertFalse(last['truncated'])
        self.assertIsNone(last['next_offset'])
        self.assertEqual(full, first['files'] + last['files'])
        self.assertEqual(
            server.project_inventory(directory='Style', offset=99)['files'],
            [],
        )

    def test_inventory_scope(self):
        (self.root / '.secret').write_text('secret')
        (self.root / 'tools').mkdir()
        (self.root / 'tools/hidden.txt').write_text('hidden')
        paths = [item['path'] for item in
                 server.project_inventory()['files']]
        self.assertNotIn('.secret', paths)
        self.assertNotIn('tools/hidden.txt', paths)
        for directory in ('../outside', 'tools', 'Style/..'):
            with self.assertRaises(ValueError):
                server.project_inventory(directory=directory)
        for options in ({'offset': -1}, {'limit': 0}, {'limit': 5001}):
            with self.assertRaises(ValueError):
                server.project_inventory(**options)

    def test_oversized_text(self):
        (self.root / 'large.txt').write_bytes(b'x' * 2_000_001)
        with self.assertRaises(ValueError):
            server.read_project_text('large.txt')

    def test_oversized_database_value(self):
        with sqlite3.connect(self.root / 'PDT.db') as db:
            db.execute('CREATE TABLE large (value BLOB)')
            db.execute('INSERT INTO large VALUES (zeroblob(100001))')
        db.close()
        with self.assertRaises(sqlite3.DataError):
            server.database_sample('large')

    def test_database_result_budget(self):
        with sqlite3.connect(self.root / 'PDT.db') as db:
            db.execute('CREATE TABLE large (value BLOB)')
            db.executemany('INSERT INTO large VALUES (?)',
                           [(b'x' * 30000,), (b'x' * 30000,)])
        db.close()
        self.assertEqual(len(server.database_sample('large', 1)['rows']), 1)
        with self.assertRaises(ValueError):
            server.database_sample('large', 2)

    def test_database(self):
        self.assertEqual(server.database_schema()[0]['name'], 'sample')
        self.assertEqual(server.database_sample('sample')['rows'], [[1]])
        with self.assertRaises(ValueError):
            server.database_sample('missing')
        db = server.database()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('INSERT INTO sample VALUES (2)')
        finally:
            db.close()

    def test_apk(self):
        with zipfile.ZipFile(self.root / 'test.apk', 'w') as archive:
            archive.writestr('AndroidManifest.xml', b'test')
            archive.writestr('classes.dex', b'test')
        result = server.inspect_apk('test.apk')
        self.assertTrue(result['has_manifest'])
        self.assertFalse(result['signature_verified'])

    def test_stdio(self):
        async def run():
            params = StdioServerParameters(
                command=sys.executable,
                args=[str(Path(server.__file__).resolve())],
                env={**os.environ, 'KALIPSO_PROJECT_ROOT': str(self.root)},
            )
            async with stdio_client(params) as (reader, writer):
                await self.check_session(reader, writer)
        asyncio.run(run())

    async def check_session(self, reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            result = await session.list_tools()
            names = {tool.name for tool in result.tools}
            self.assertTrue({'database_schema', 'edit_project_text',
                             'android_run_scenario', 'tooling_status'} <= names)
            response = await session.call_tool('database_schema')
            self.assertFalse(response.isError)
            response = await session.call_tool(
                'project_inventory', {'directory': 'Style', 'limit': 1}
            )
            self.assertFalse(response.isError)
            response = await session.call_tool(
                'read_project_text', {'path': '../outside'}
            )
            self.assertTrue(response.isError)
            response = await session.call_tool('android_run_scenario', {
                'serial': 'not-connected',
                'scenario': {'name': 'validation', 'package': 'com.test.app',
                             'steps': [{'action': 'wait', 'seconds': 0}]},
            })
            self.assertFalse(response.isError)


if __name__ == '__main__':
    unittest.main()
