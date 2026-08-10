#!/usr/bin/env python3
"""
MTGA Collection Exporter (macOS)

Esporta la collezione di Magic: The Gathering Arena unendo due fonti locali:

  1. Le quantita' possedute, lette dal Player.log (payload
     `PlayerInventory.GetPlayerCardsV3`, presente solo se i "Detailed Logs"
     sono attivi in Arena).
  2. I metadati delle carte (nome, set, numero, rarita'), letti dal database
     SQLite `Raw_CardDatabase_*.mtga` di Arena.

Produce collection.csv, collection.json e collection_arena.txt.

Solo libreria standard: nessuna dipendenza da installare.
"""

import argparse
import csv
import datetime as _dt
import glob
import json
import os
import re
import sqlite3
import sys

import mtga_memory

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _clean_name(text):
    """Rimuove eventuali tag HTML (es. <nobr>) dai nomi localizzati."""
    if not text:
        return text
    return _HTML_TAG_RE.sub("", text).strip()

# ---------------------------------------------------------------------------
# Path di default, dipendenti dal sistema operativo
# ---------------------------------------------------------------------------
HOME = os.path.expanduser("~")


def _mac_log_candidates():
    base = os.path.join(HOME, "Library", "Logs", "Wizards Of The Coast", "MTGA")
    return [os.path.join(base, "Player.log"), os.path.join(base, "Player-prev.log")]


def _mac_db_globs():
    return [
        os.path.join(
            HOME,
            "Library",
            "Application Support",
            "com.wizards.mtga",
            "Downloads",
            "Raw",
            "Raw_CardDatabase_*.mtga",
        )
    ]


def _win_log_candidates():
    # Il log sta in %USERPROFILE%\AppData\LocalLow (LocalLow non ha una env var propria).
    base = os.path.join(
        HOME, "AppData", "LocalLow", "Wizards Of The Coast", "MTGA"
    )
    return [os.path.join(base, "Player.log"), os.path.join(base, "Player-prev.log")]


def _win_db_globs():
    raw = os.path.join("MTGA", "MTGA_Data", "Downloads", "Raw", "Raw_CardDatabase_*.mtga")
    prefixes = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        # Installazione via Steam
        os.path.join(
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            "Steam",
            "steamapps",
            "common",
        ),
        os.path.join(
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            "Steam",
            "steamapps",
            "common",
        ),
        # Installazione via Epic Games
        os.path.join(
            os.environ.get("ProgramFiles", r"C:\Program Files"), "Epic Games"
        ),
    ]
    return [os.path.join(p, "Wizards of the Coast", raw) for p in prefixes] + [
        os.path.join(p, raw) for p in prefixes
    ]


if sys.platform == "darwin":
    DEFAULT_LOG_CANDIDATES = _mac_log_candidates()
    DB_GLOBS = _mac_db_globs()
elif os.name == "nt":
    DEFAULT_LOG_CANDIDATES = _win_log_candidates()
    DB_GLOBS = _win_db_globs()
else:
    # Altri OS (es. Linux via Wine/Proton): nessun default affidabile.
    # Si usano comunque --log e --db.
    DEFAULT_LOG_CANDIDATES = _mac_log_candidates()
    DB_GLOBS = _mac_db_globs()

COLLECTION_MARKER = "PlayerInventory.GetPlayerCardsV3"

RARITY_LABELS = {
    0: "Token",
    1: "Basic",
    2: "Common",
    3: "Uncommon",
    4: "Rare",
    5: "Mythic",
}

DETAILED_LOGS_HINT = (
    "Nessun dump della collezione trovato nel Player.log.\n"
    "Con ogni probabilita' i 'Detailed Logs' di Arena sono DISATTIVATI.\n\n"
    "Per abilitarli (una tantum):\n"
    "  1. Apri MTG Arena\n"
    "  2. Settings (ingranaggio) -> Account\n"
    "  3. Spunta 'Detailed Logs (Plugin Support)'\n"
    "  4. RIAVVIA Arena\n"
    "  5. Apri la schermata Collection (o Decks): il client riscrive la collezione nel log\n"
    "  6. Riesegui questo script\n"
)


class ExporterError(Exception):
    """Errore gestito, mostrato all'utente senza traceback."""


# ---------------------------------------------------------------------------
# Localizzazione dei file sorgente
# ---------------------------------------------------------------------------
def find_card_database(explicit=None):
    if explicit:
        if not os.path.isfile(explicit):
            raise ExporterError(f"Database carte non trovato: {explicit}")
        return explicit
    matches = []
    for pattern in DB_GLOBS:
        matches.extend(glob.glob(pattern))
    if not matches:
        searched = "\n  ".join(os.path.dirname(p) for p in DB_GLOBS)
        raise ExporterError(
            "Database carte (Raw_CardDatabase_*.mtga) non trovato in:\n  "
            + searched
            + "\nArena e' installato? Usa --db per indicare il percorso."
        )
    # Il piu' recente per data di modifica.
    return max(matches, key=os.path.getmtime)


def resolve_log_paths(explicit=None):
    """Restituisce la lista di log da provare, in ordine di priorita'."""
    if explicit:
        if not os.path.isfile(explicit):
            raise ExporterError(f"Player.log non trovato: {explicit}")
        return [explicit]
    candidates = [p for p in DEFAULT_LOG_CANDIDATES if os.path.isfile(p)]
    if not candidates:
        searched = "\n  ".join(DEFAULT_LOG_CANDIDATES)
        raise ExporterError(
            "Player.log non trovato in:\n  "
            + searched
            + "\nAvvia Arena almeno una volta, oppure usa --log per indicare il percorso."
        )
    return candidates


# ---------------------------------------------------------------------------
# Parsing della collezione dal Player.log
# ---------------------------------------------------------------------------
def _extract_balanced_json(text, start):
    """Estrae il primo oggetto JSON bilanciato a partire da `start` (indice di '{')."""
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _parse_from_text(text):
    """Trova l'ultimo blob GetPlayerCardsV3 valido e lo decodifica."""
    search_end = len(text)
    while True:
        idx = text.rfind(COLLECTION_MARKER, 0, search_end)
        if idx == -1:
            return None
        brace = text.find("{", idx)
        if brace != -1:
            blob = _extract_balanced_json(text, brace)
            if blob:
                try:
                    data = json.loads(blob)
                except json.JSONDecodeError:
                    data = None
                if isinstance(data, dict):
                    collection = {}
                    for k, v in data.items():
                        try:
                            grp = int(k)
                            qty = int(v)
                        except (TypeError, ValueError):
                            continue
                        if qty >= 1:
                            collection[grp] = qty
                    if collection:
                        return collection
        # Questo marker non ha prodotto una collezione valida: prova quello prima.
        search_end = idx
    # (irraggiungibile)


def parse_collection(log_paths):
    """Prova ogni log in ordine e restituisce (collezione, path usato)."""
    for path in log_paths:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        collection = _parse_from_text(text)
        if collection:
            return collection, path
    raise ExporterError(DETAILED_LOGS_HINT)


# ---------------------------------------------------------------------------
# Metadati carte dal database SQLite
# ---------------------------------------------------------------------------
def load_card_index(db_path, lang):
    uri = "file:" + db_path.replace("?", "%3f") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.OperationalError as exc:
        raise ExporterError(f"Impossibile aprire il database carte: {exc}")

    loc_table = "Localizations_" + lang
    try:
        with conn:
            # Verifica che la tabella di localizzazione esista.
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (loc_table,),
            ).fetchone()
            if row is None:
                raise ExporterError(
                    f"Lingua '{lang}' non presente nel database (tabella {loc_table} assente).\n"
                    "Lingue tipiche: enUS, itIT, deDE, esES, frFR, jaJP, koKR, ptBR."
                )
            # Mappa TitleId -> nome. Nota: in enUS il nome "pulito" ha Formatted=0,
            # ma in molte lingue (es. itIT) esiste solo Formatted=1. Quindi per ogni
            # LocId prendiamo la riga con Formatted minimo disponibile, poi ripuliamo
            # eventuali tag HTML.
            titles = {}
            for loc_id, loc in conn.execute(
                f"SELECT LocId, Loc FROM {loc_table} "
                "WHERE Loc IS NOT NULL ORDER BY LocId, Formatted"
            ):
                if loc_id not in titles:  # prima riga = Formatted piu' basso
                    titles[loc_id] = _clean_name(loc)

            index = {}
            for grp, title_id, expansion, number, rarity in conn.execute(
                "SELECT GrpId, TitleId, ExpansionCode, CollectorNumber, Rarity FROM Cards"
            ):
                index[grp] = {
                    "name": titles.get(title_id, ""),
                    "set": expansion or "",
                    "collector_number": number or "",
                    "rarity": RARITY_LABELS.get(rarity, str(rarity)),
                }
            return index
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Join + output
# ---------------------------------------------------------------------------
def build_rows(collection, index):
    rows = []
    for grp, qty in collection.items():
        meta = index.get(grp)
        if meta is None:
            meta = {
                "name": f"Unknown ({grp})",
                "set": "",
                "collector_number": "",
                "rarity": "",
            }
        rows.append(
            {
                "grp_id": grp,
                "name": meta["name"],
                "set": meta["set"],
                "collector_number": meta["collector_number"],
                "rarity": meta["rarity"],
                "quantity": qty,
            }
        )

    def sort_key(r):
        num = r["collector_number"]
        try:
            num_key = (0, int(num))
        except (TypeError, ValueError):
            num_key = (1, num or "")
        return (r["set"], num_key, r["name"])

    rows.sort(key=sort_key)
    return rows


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Name", "Set", "CollectorNumber", "Rarity", "Quantity"])
        for r in rows:
            writer.writerow(
                [r["name"], r["set"], r["collector_number"], r["rarity"], r["quantity"]]
            )


def write_json(rows, path, meta):
    payload = {
        "meta": meta,
        "cards": [
            {
                "name": r["name"],
                "set": r["set"],
                "collector_number": r["collector_number"],
                "rarity": r["rarity"],
                "quantity": r["quantity"],
            }
            for r in rows
        ],
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def write_arena(rows, path):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            set_code = r["set"] or "???"
            number = r["collector_number"]
            if number:
                fh.write(f"{r['quantity']} {r['name']} ({set_code}) {number}\n")
            else:
                fh.write(f"{r['quantity']} {r['name']}\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args(argv):
    p = argparse.ArgumentParser(
        description="Esporta la collezione di MTG Arena (macOS)."
    )
    p.add_argument("--log", help="Percorso di Player.log (default: auto)")
    p.add_argument("--db", help="Percorso di Raw_CardDatabase_*.mtga (default: auto)")
    p.add_argument(
        "--out-dir",
        default=os.getcwd(),
        help="Cartella di output (default: cartella corrente)",
    )
    p.add_argument(
        "--lang",
        default="enUS",
        help="Lingua dei nomi carta (default: enUS; es. itIT, deDE, frFR...)",
    )
    p.add_argument(
        "--formats",
        default="csv,json,arena",
        help="Formati separati da virgola: csv,json,arena (default: tutti)",
    )
    p.add_argument(
        "--source",
        choices=("memory", "log"),
        default="memory",
        help=(
            "Sorgente delle quantita' possedute: 'memory' legge dalla RAM di "
            "Arena in esecuzione (default, richiede sudo su Mac); 'log' usa il "
            "Player.log (funziona solo su vecchie build che lo scrivono)."
        ),
    )
    p.add_argument(
        "--anchor",
        action="append",
        default=[],
        metavar="NOME:QTA",
        help=(
            "Carta posseduta con quantita' esatta, usata per il memory scan. "
            "Ripetibile (min 3). Es: --anchor 'Lightning Bolt:4'"
        ),
    )
    p.add_argument(
        "--anchors-file",
        help="File JSON con lista di [nome, quantita'] per le anchor.",
    )
    p.add_argument(
        "--scan-range",
        type=int,
        default=8,
        metavar="MB",
        help="Finestra di memoria letta attorno a ogni hit (default 8 MB).",
    )
    p.add_argument(
        "--max-gap",
        type=int,
        default=16,
        metavar="N",
        help=(
            "Slot non validi tollerati dentro il blocco collezione (default 16). "
            "Valori bassi restringono il blocco alla fine reale, riducendo il "
            "rumore dalla memoria adiacente."
        ),
    )
    p.add_argument(
        "--keep-impossible",
        action="store_true",
        help=(
            "Non scartare le carte non-base con quantita' >4 (impossibili in una "
            "collezione reale: di norma sono rumore del memory scan)."
        ),
    )
    return p.parse_args(argv)


# Terre base: le uniche carte che si possono possedere in piu' di 4 copie.
_BASIC_RARITIES = {"Basic"}
# Massimo copie possedibili per una carta non-base.
_MAX_NONBASIC_QTY = 4


def clean_memory_collection(collection, index):
    """Rimuove le quantita' impossibili (non-base con qta>4), tipiche del rumore.

    Ritorna (collezione_pulita, scartate) dove `scartate` e' la lista di
    (grp, name, qty) rimosse, per trasparenza.
    """
    clean = {}
    dropped = []
    for grp, qty in collection.items():
        meta = index.get(grp)
        rarity = meta["rarity"] if meta else ""
        if qty > _MAX_NONBASIC_QTY and rarity not in _BASIC_RARITIES:
            dropped.append((grp, meta["name"] if meta else f"({grp})", qty))
            continue
        clean[grp] = qty
    return clean, dropped


def _parse_anchor_arg(raw):
    """Interpreta 'Nome carta:QTA' -> (nome, qta). Il nome puo' contenere ':'."""
    name, sep, qty = raw.rpartition(":")
    if not sep or not name.strip():
        raise ExporterError(
            f"Anchor non valida: {raw!r}. Formato atteso 'Nome carta:QUANTITA'."
        )
    try:
        return name.strip(), int(qty.strip())
    except ValueError:
        raise ExporterError(f"Quantita' non numerica nell'anchor: {raw!r}")


def _collect_anchor_pairs(args):
    """Raccoglie le coppie (nome, qta) da --anchor e --anchors-file."""
    pairs = [_parse_anchor_arg(a) for a in args.anchor]
    if args.anchors_file:
        if not os.path.isfile(args.anchors_file):
            raise ExporterError(f"File anchor non trovato: {args.anchors_file}")
        try:
            with open(args.anchors_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise ExporterError(f"File anchor illeggibile: {exc}")
        for item in data:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                raise ExporterError(f"Voce anchor malformata: {item!r}")
            pairs.append((str(item[0]).strip(), int(item[1])))
    return pairs


def _prompt_anchors(name_index):
    """Chiede interattivamente almeno 3 carte possedute con quantita' esatta."""
    print(
        "\nInserisci almeno 3 carte che possiedi, con quantita' ESATTA "
        "(meglio rare/mythic).\nNome vuoto per terminare (min 3)."
    )
    anchors = []
    while len(anchors) < 10:
        name = input(f"Carta #{len(anchors) + 1} nome: ").strip()
        if not name:
            if len(anchors) >= 3:
                break
            print("  Servono almeno 3 anchor.")
            continue
        try:
            qty = int(input(f"  Quantita' di '{name}': ").strip())
        except ValueError:
            print("  Quantita' non valida.")
            continue
        try:
            anchors.append(mtga_memory.resolve_anchor(name, qty, name_index))
        except mtga_memory.MemoryScanError as exc:
            print(f"  {exc}")
    return anchors


def collect_collection_from_memory(args, index):
    """Costruisce le anchor e ricava la collezione dalla memoria di Arena."""
    name_index = mtga_memory.build_name_index(index)
    pairs = _collect_anchor_pairs(args)
    anchors = [mtga_memory.resolve_anchor(n, q, name_index) for n, q in pairs]
    if len(anchors) < 3:
        if sys.stdin.isatty():
            anchors = _prompt_anchors(name_index)
        else:
            raise ExporterError(
                "Servono almeno 3 anchor per il memory scan. Passale con "
                "--anchor 'Nome:QTA' (ripetibile) o --anchors-file."
            )
    cfg = mtga_memory.ScanConfig(
        scan_range_mb=max(1, args.scan_range),
        max_gap=max(1, args.max_gap),
    )
    try:
        collection = mtga_memory.scan_collection(
            anchors, set(index.keys()), cfg, log=lambda m: print(f"  {m}")
        )
    except mtga_memory.MemoryScanError as exc:
        raise ExporterError(str(exc))
    return collection


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)

    formats = {f.strip().lower() for f in args.formats.split(",") if f.strip()}
    unknown = formats - {"csv", "json", "arena"}
    if unknown:
        print(f"Formati sconosciuti: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2

    try:
        db_path = find_card_database(args.db)
        print("Sorgenti:")
        print(f"  DB carte : {db_path}")

        index = load_card_index(db_path, args.lang)

        if args.source == "log":
            log_paths = resolve_log_paths(args.log)
            print(f"  Log      : {', '.join(log_paths)}")
            collection, source_used = parse_collection(log_paths)
            print(f"Collezione letta da: {source_used}")
        else:
            print("  Collezione: memoria del processo MTGA (memory scan)")
            collection = collect_collection_from_memory(args, index)
            source_used = "memory"
            if not args.keep_impossible:
                collection, dropped = clean_memory_collection(collection, index)
                if dropped:
                    print(
                        f"  Scartate {len(dropped)} carte con quantita' impossibile "
                        f"(non-base, >{_MAX_NONBASIC_QTY} copie): probabile rumore. "
                        "Usa --keep-impossible per mantenerle."
                    )

        rows = build_rows(collection, index)
    except ExporterError as exc:
        print("\n" + str(exc), file=sys.stderr)
        return 1

    os.makedirs(args.out_dir, exist_ok=True)

    unique_cards = len(rows)
    total_copies = sum(r["quantity"] for r in rows)
    unknown_cards = sum(1 for r in rows if r["name"].startswith("Unknown ("))

    meta = {
        "exported_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "source": source_used,
        "source_db": db_path,
        "language": args.lang,
        "unique_cards": unique_cards,
        "total_copies": total_copies,
        "unknown_cards": unknown_cards,
    }

    written = []
    if "csv" in formats:
        path = os.path.join(args.out_dir, "collection.csv")
        write_csv(rows, path)
        written.append(path)
    if "json" in formats:
        path = os.path.join(args.out_dir, "collection.json")
        write_json(rows, path, meta)
        written.append(path)
    if "arena" in formats:
        path = os.path.join(args.out_dir, "collection_arena.txt")
        write_arena(rows, path)
        written.append(path)

    print("\nRiepilogo:")
    print(f"  Carte uniche : {unique_cards}")
    print(f"  Copie totali : {total_copies}")
    if unknown_cards:
        print(f"  Non risolte  : {unknown_cards} (grpId assente nel DB)")
    print("File scritti:")
    for path in written:
        print(f"  {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
