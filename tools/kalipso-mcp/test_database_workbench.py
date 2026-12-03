from pathlib import Path
import sqlite3
import tempfile
import unittest

import database_workbench as workbench


class DatabaseWorkbenchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / 'PDT.db'
        with sqlite3.connect(self.database) as connection:
            connection.execute('CREATE TABLE sample (value TEXT UNIQUE)')
            connection.execute("INSERT INTO sample VALUES ('original')")
        connection.close()

    def run_sql(self, sql, mode='preview', parameters=None):
        return workbench.execute(self.database, [workbench.Statement(
            sql=sql, parameters=parameters or []
        )], self.root / 'backups', mode)

    def read_value(self, path=None):
        connection = sqlite3.connect(path or self.database)
        try:
            return connection.execute('SELECT value FROM sample').fetchone()[0]
        finally:
            connection.close()

    def test_preview_rolls_back(self):
        result = self.run_sql('UPDATE sample SET value=?', parameters=['test'])
        self.assertFalse(result['committed'])
        self.assertEqual(self.read_value(), 'original')

    def test_apply_and_consistent_backup(self):
        result = self.run_sql('UPDATE sample SET value=?', 'apply', ['test'])
        self.assertTrue(result['committed'])
        self.assertEqual(self.read_value(), 'test')
        self.assertEqual(self.read_value(result['backup']), 'original')

    def test_failed_batch_rolls_back_every_statement(self):
        statements = [workbench.Statement(sql='UPDATE sample SET value=?',
                                           parameters=['test']),
                      workbench.Statement(sql='INSERT INTO missing VALUES (1)')]
        with self.assertRaises(sqlite3.OperationalError):
            workbench.execute(self.database, statements, self.root / 'backups',
                              'apply')
        self.assertEqual(self.read_value(), 'original')

    def test_external_access_and_transaction_control_denied(self):
        for sql in ("ATTACH ':memory:' AS other", 'COMMIT',
                    'PRAGMA user_version',
                    "SELECT load_extension('bad')", 'SAVEPOINT escape'):
            with self.subTest(sql=sql):
                with self.assertRaises(sqlite3.DatabaseError):
                    self.run_sql(sql)
        self.assertEqual(self.read_value(), 'original')

    def test_result_limit(self):
        sql = ('WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 '
               'FROM n WHERE x<101) SELECT x FROM n')
        with self.assertRaises(ValueError):
            self.run_sql(sql)


if __name__ == '__main__':
    unittest.main()
