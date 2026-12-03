"""SQL regressions for the Designer actions (not a runtime UI test)."""

import sqlite3
import unittest


NUMBER = "CAST(SUBSTR(registoID,6) AS INTEGER)"


class LinesNavigationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute(
            "CREATE TABLE linesPDT "
            "(registoID TEXT, value TEXT, created_at TEXT)"
        )
        for number in range(1, 13):
            self.db.executemany(
                "INSERT INTO linesPDT VALUES (?, ?, ?)",
                [(f"LINE_{number}", f"000{number}", "same-time"),
                 (f"LINE_{number}", str(number), "same-time")],
            )

    def ids(self):
        return [row[0] for row in self.db.execute(
            f"SELECT registoID FROM linesPDT GROUP BY registoID "
            f"ORDER BY {NUMBER}, registoID"
        )]

    def next_id(self, current):
        # Equivalent to the SQL expression in btnNextRecord.
        return self.db.execute(
            f"SELECT {NUMBER} AS nextID FROM linesPDT "
            f"WHERE {NUMBER} > CAST(? AS INTEGER) AND ? <> '' "
            f"GROUP BY registoID ORDER BY {NUMBER} ASC LIMIT 1",
            (str(current), str(current)),
        ).fetchone()

    def previous_id(self, candidate):
        return self.db.execute(
            f"SELECT {NUMBER} AS previousID FROM linesPDT "
            f"WHERE {NUMBER} <= ? GROUP BY registoID "
            f"ORDER BY {NUMBER} DESC LIMIT 1", (candidate,),
        ).fetchone()

    def allocate(self):
        last = self.db.execute(
            f"SELECT 'LINE_' || COALESCE(MAX({NUMBER}),0) "
            "AS registoID FROM linesPDT"
        ).fetchone()[0]
        return int(last[5:]) + 1

    def test_numeric_order_with_twelve_records(self):
        self.assertEqual(self.ids(), [f"LINE_{n}" for n in range(1, 13)])
        self.assertEqual(self.next_id(9), (10,))
        self.assertEqual(self.previous_id(11), (11,))

    def test_delete_preserves_all_other_ids_and_values(self):
        expected = self.db.execute(
            "SELECT * FROM linesPDT WHERE registoID <> 'LINE_5'"
        ).fetchall()
        self.db.execute("DELETE FROM linesPDT WHERE registoID='LINE_5'")
        self.assertEqual(self.db.execute(
            "SELECT * FROM linesPDT"
        ).fetchall(), expected)
        self.assertEqual(len(self.ids()), 11)
        self.assertEqual(self.next_id(4), (6,))
        self.assertEqual(self.previous_id(5), (4,))
        self.assertEqual(self.allocate(), 13)

    def test_first_last_and_empty_boundaries(self):
        self.assertIsNone(self.previous_id(0))
        self.assertIsNone(self.next_id(12))
        self.assertIsNone(self.next_id(""))
        self.db.execute("DELETE FROM linesPDT")
        self.assertEqual(self.allocate(), 1)
        self.assertIsNone(self.next_id(1))
        self.assertIsNone(self.previous_id(0))

    def test_repeated_deletion_and_creation_do_not_merge_records(self):
        for number in (1, 5, 9, 12):
            self.db.execute(
                "DELETE FROM linesPDT WHERE registoID=?",
                (f"LINE_{number}",),
            )
        new_id = f"LINE_{self.allocate()}"
        self.assertNotIn(new_id, self.ids())
        self.db.execute(
            "INSERT INTO linesPDT VALUES (?, 'new', 'earlier-time')",
            (new_id,),
        )
        self.assertEqual(len(self.ids()), 9)
        self.assertEqual(self.allocate(), 13)

    def test_filtered_row_identity_and_apostrophe(self):
        self.db.execute(
            "UPDATE linesPDT SET value=? WHERE registoID='LINE_10'",
            ("O'Brien",),
        )
        for term, expected in (("O'Brien", ["LINE_10"]),
                               ("no-match", []),
                               ("0001", ["LINE_1", "LINE_11", "LINE_12"])):
            escaped = term.replace("'", "''")
            query = (
                "SELECT registoID FROM linesPDT "
                f"WHERE value LIKE '%{escaped}%' GROUP BY registoID "
                f"ORDER BY {NUMBER}, registoID"
            )
            # Both table content and DisplayDataOnTable use this query.
            actual = [row[0] for row in self.db.execute(query)]
            self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
