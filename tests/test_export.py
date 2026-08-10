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
                    "--source", "log",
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


import struct  # noqa: E402

import mtga_memory  # noqa: E402


def _pack_pairs(pairs):
    """Serializza una lista di (id, qty) come coppie uint32 little-endian."""
    return b"".join(struct.pack("<II", k, v) for k, v in pairs)


class MemoryScanUnitTest(unittest.TestCase):
    def setUp(self):
        self.cfg = mtga_memory.ScanConfig(min_block_size=5)
        # Blocco "collezione" di 60 coppie id->qty con id noti.
        self.block = [(10000 + i, (i % 4) + 1) for i in range(60)]
        self.known = {k for k, _ in self.block}

    def test_extract_recovers_planted_block_stride2(self):
        # Rumore, poi il blocco, poi rumore: deve isolare il blocco.
        data = b"\x00" * 512 + _pack_pairs(self.block) + b"\xff" * 512
        blocks = mtga_memory._extract_blocks(data, self.cfg, stride_w=2, off_w=0)
        self.assertTrue(blocks)
        best = max(blocks, key=len)
        for k, v in self.block:
            self.assertEqual(best.get(k), v)

    def test_gap_splits_blocks(self):
        # Due mini-blocchi separati da un buco piu' largo di max_gap.
        cfg = mtga_memory.ScanConfig(min_block_size=3, max_gap=2)
        left = [(20000 + i, 1) for i in range(5)]
        right = [(30000 + i, 2) for i in range(5)]
        gap = _pack_pairs([(0, 0)] * 10)  # 20 slot non validi
        data = _pack_pairs(left) + gap + _pack_pairs(right)
        blocks = mtga_memory._extract_blocks(data, cfg, stride_w=2, off_w=0)
        self.assertGreaterEqual(len(blocks), 2)

    def test_select_best_prefers_anchor_and_known(self):
        anchors = [mtga_memory.Anchor("A", 3, [10002]),
                   mtga_memory.Anchor("B", 1, [10004]),
                   mtga_memory.Anchor("C", 2, [10001])]
        good = dict(self.block)
        junk = {900001 + i: 1 for i in range(60)}  # id non noti
        best = mtga_memory._select_best([junk, good], anchors, self.known)
        self.assertEqual(best, good)

    def test_validate_rejects_low_known_ratio(self):
        mostly_unknown = {900000 + i: 1 for i in range(50)}
        self.assertFalse(mtga_memory._validate(mostly_unknown, self.known))
        self.assertTrue(mtga_memory._validate(dict(self.block), self.known))

    def test_clean_drops_impossible_nonbasic(self):
        index = {
            1: {"name": "Some Common", "rarity": "Common"},
            2: {"name": "Forest", "rarity": "Basic"},
            3: {"name": "Some Rare", "rarity": "Rare"},
        }
        raw = {1: 397, 2: 250, 3: 4}   # 1 impossibile, 2 base (ok), 3 valida
        clean, dropped = mtga_export.clean_memory_collection(raw, index)
        self.assertEqual(clean, {2: 250, 3: 4})
        self.assertEqual([d[0] for d in dropped], [1])

    def test_resolve_anchor_and_name_index(self):
        index = {
            111: {"name": "Lightning Bolt"},
            222: {"name": "Lightning Bolt"},  # seconda stampa
            333: {"name": "Forest"},
        }
        name_index = mtga_memory.build_name_index(index)
        anchor = mtga_memory.resolve_anchor("lightning bolt", 4, name_index)
        self.assertEqual(sorted(anchor.arena_ids), [111, 222])
        self.assertEqual(anchor.quantity, 4)
        with self.assertRaises(mtga_memory.MemoryScanError):
            mtga_memory.resolve_anchor("Nonexistent", 1, name_index)


if __name__ == "__main__":
    unittest.main()
