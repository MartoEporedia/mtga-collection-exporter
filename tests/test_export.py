"""Test end-to-end per mtga_export, usando solo la libreria standard.

Costruisce un database SQLite minimo (con le sole colonne che lo script legge) e un
Player.log sintetico, poi esegue l'export e verifica i file prodotti.
"""

import contextlib
import csv
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest

# Permette di importare mtga_export.py dalla root del repo.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mtga_export  # noqa: E402


def _build_test_db(path):
    """Crea un DB con lo stretto necessario per load_card_index()."""
    conn = sqlite3.connect(path)
    with conn:
        conn.execute(
            "CREATE TABLE Cards (GrpId INT, TitleId INT, ExpansionCode TEXT, "
            "CollectorNumber TEXT, Rarity INT)"
        )
        conn.execute(
            "CREATE TABLE Localizations_enUS (LocId INT, Formatted INT, Loc TEXT)"
        )
        conn.executemany(
            "INSERT INTO Cards VALUES (?, ?, ?, ?, ?)",
            [
                (1001, 5001, "AFR", "19", 2),   # Common
                (1002, 5002, "AKR", "247", 5),  # Mythic, nome con virgola
            ],
        )
        conn.executemany(
            "INSERT INTO Localizations_enUS VALUES (?, ?, ?)",
            [
                (5001, 0, "Half-Elf Monk"),
                (5001, 1, "<nobr>Half-Elf</nobr> Monk"),  # variante con HTML: NON deve vincere
                (5002, 0, "Nicol Bolas, God-Pharaoh"),
            ],
        )
    conn.close()


class ExportEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "cards.mtga")
        self.log_path = os.path.join(self.tmp.name, "Player.log")
        self.out_dir = os.path.join(self.tmp.name, "out")
        _build_test_db(self.db_path)
        # grpId 9999 e' assente dal DB -> deve diventare "Unknown (9999)".
        with open(self.log_path, "w", encoding="utf-8") as fh:
            fh.write(
                '[UnityCrossThreadLogger]<== PlayerInventory.GetPlayerCardsV3(1) '
                '{"1001": 4, "1002": 1, "9999": 2}\n'
            )

    def _run(self, formats="csv,json,arena"):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = mtga_export.main(
                [
                    "--log", self.log_path,
                    "--db", self.db_path,
                    "--out-dir", self.out_dir,
                    "--formats", formats,
                ]
            )
        self.assertEqual(rc, 0)

    def test_csv_output(self):
        self._run("csv")
        path = os.path.join(self.out_dir, "collection.csv")
        with open(path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        by_name = {r["Name"]: r for r in rows}
        self.assertEqual(by_name["Half-Elf Monk"]["Quantity"], "4")
        self.assertEqual(by_name["Half-Elf Monk"]["Rarity"], "Common")
        # Nome con virgola presente e rarita' Mythic risolta.
        self.assertIn("Nicol Bolas, God-Pharaoh", by_name)
        self.assertEqual(by_name["Nicol Bolas, God-Pharaoh"]["Rarity"], "Mythic")
        # grpId sconosciuto gestito senza crash.
        self.assertIn("Unknown (9999)", by_name)

    def test_html_tags_stripped(self):
        self._run("csv")
        with open(os.path.join(self.out_dir, "collection.csv"), encoding="utf-8") as fh:
            content = fh.read()
        self.assertNotIn("<nobr>", content)

    def test_json_meta(self):
        self._run("json")
        with open(os.path.join(self.out_dir, "collection.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["meta"]["unique_cards"], 3)
        self.assertEqual(data["meta"]["total_copies"], 7)
        self.assertEqual(data["meta"]["unknown_cards"], 1)

    def test_arena_format(self):
        self._run("arena")
        with open(os.path.join(self.out_dir, "collection_arena.txt"), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertIn("4 Half-Elf Monk (AFR) 19", lines)
        self.assertIn("1 Nicol Bolas, God-Pharaoh (AKR) 247", lines)

    def test_latest_dump_wins(self):
        # Due dump: il piu' recente (in basso) deve prevalere.
        with open(self.log_path, "w", encoding="utf-8") as fh:
            fh.write(
                '<== PlayerInventory.GetPlayerCardsV3(1) {"1001": 1}\n'
                'junk\n'
                '<== PlayerInventory.GetPlayerCardsV3(2) {"1001": 4}\n'
            )
        self._run("json")
        with open(os.path.join(self.out_dir, "collection.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        qty = {c["name"]: c["quantity"] for c in data["cards"]}
        self.assertEqual(qty["Half-Elf Monk"], 4)


class ParsingUnitTest(unittest.TestCase):
    def test_multiline_json(self):
        text = (
            "PlayerInventory.GetPlayerCardsV3(1)\n{\n  \"1001\": 3,\n  \"1002\": 2\n}\n"
        )
        result = mtga_export._parse_from_text(text)
        self.assertEqual(result, {1001: 3, 1002: 2})

    def test_no_dump_returns_none(self):
        self.assertIsNone(mtga_export._parse_from_text("nothing relevant here"))

    def test_clean_name(self):
        self.assertEqual(mtga_export._clean_name("<nobr>Half-Elf</nobr> Monk"), "Half-Elf Monk")


if __name__ == "__main__":
    unittest.main()
