#!/usr/bin/env python3
"""
Lettura della collezione MTGA dalla memoria del processo di gioco.

Perche' questo modulo esiste
----------------------------
Le build recenti di MTG Arena NON scrivono piu' la collezione posseduta nel
Player.log (nemmeno con i 'Detailed Logs' attivi): l'endpoint storico
`PlayerInventory.GetPlayerCardsV3` non viene emesso. L'unico modo affidabile,
oggi, per ottenere le quantita' possedute su macOS/Windows e' leggerle dalla
memoria del processo mentre Arena e' in esecuzione.

In memoria la collezione e' un blocco di coppie contigue
(arena_id: uint32, quantita': uint32) little-endian. Non conoscendo l'indirizzo
del blocco, si usano delle "anchor": carte che l'utente possiede con quantita'
ESATTA. Si cerca il pattern di byte di ogni anchor, si legge una finestra di
memoria attorno agli hit e si estraggono blocchi di coppie plausibili; il blocco
migliore (piu' id noti nel database + piu' anchor che combaciano) e' la
collezione.

Dipendenze
----------
- macOS: solo libreria standard (Mach VM API via ctypes). Richiede `sudo`
  perche' `task_for_pid` su un processo di terze parti e' privilegiato.
- Windows: richiede il pacchetto opzionale `pymem` (import ritardato).
"""

from __future__ import annotations

import ctypes
import re
import struct
import subprocess
import sys
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple


class MemoryScanError(Exception):
    """Errore gestito del memory scanner, mostrato all'utente senza traceback."""


# ---------------------------------------------------------------------------
# Parametri di scansione (euristici, tarati sul layout osservato)
# ---------------------------------------------------------------------------
@dataclass
class ScanConfig:
    min_arena_id: int = 1000
    max_arena_id: int = 900_000
    min_qty: int = 1
    max_qty: int = 400
    min_block_size: int = 50      # coppie minime perche' un blocco sia collezione
    max_gap: int = 64             # slot non validi tollerati dentro un blocco
    scan_range_mb: int = 8        # finestra letta attorno a ogni hit
    max_region_mb: int = 256      # regioni piu' grandi vengono saltate
    # Stride in "parole" da 4 byte: il record puo' essere 8/12/16 byte
    # (id, qty[, padding]).
    strides_words: Tuple[int, ...] = (2, 3, 4)


@dataclass
class Anchor:
    """Una carta posseduta con quantita' esatta, usata come ancora di ricerca.

    `arena_ids` sono i possibili GrpId per quel nome (piu' stampe della stessa
    carta): si prova a cercarli tutti finche' uno produce un hit.
    """
    name: str
    quantity: int
    arena_ids: List[int]


# ---------------------------------------------------------------------------
# Lettori di memoria per piattaforma
# ---------------------------------------------------------------------------
class _ProcessMemory:
    """Interfaccia comune: espone process_id, read_bytes e pattern_scan_all."""

    process_id: int

    def read_bytes(self, address: int, length: int) -> bytes:
        raise NotImplementedError

    def pattern_scan_all(self, pattern: bytes) -> List[int]:
        raise NotImplementedError


def _find_pid_macos(process_name: str) -> Optional[int]:
    """PID del processo per nome, senza dipendere da psutil (usa pgrep/ps)."""
    try:
        out = subprocess.run(
            ["pgrep", "-x", process_name],
            capture_output=True, text=True, check=False,
        ).stdout.strip()
        if out:
            return int(out.splitlines()[0])
    except (OSError, ValueError):
        pass
    # Fallback: match sul comando completo.
    try:
        out = subprocess.run(
            ["ps", "-Axo", "pid=,comm="],
            capture_output=True, text=True, check=False,
        ).stdout
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            pid_str, _, comm = line.partition(" ")
            if comm.strip().endswith(process_name) and pid_str.isdigit():
                return int(pid_str)
    except OSError:
        pass
    return None


class MacOSMem(_ProcessMemory):
    """Lettore di memoria per macOS basato sulle Mach VM API."""

    _KERN_SUCCESS = 0
    _VM_REGION_BASIC_INFO_64 = 9
    _VM_REGION_BASIC_INFO_COUNT_64 = 9
    _VM_PROT_READ = 0x01

    class _RegionInfo(ctypes.Structure):
        _pack_ = 4
        _fields_ = [
            ("protection", ctypes.c_int32),
            ("max_protection", ctypes.c_int32),
            ("inheritance", ctypes.c_uint32),
            ("shared", ctypes.c_uint32),
            ("reserved", ctypes.c_uint32),
            ("offset", ctypes.c_uint64),
            ("behavior", ctypes.c_int32),
            ("user_wired_count", ctypes.c_uint16),
            ("_pad", ctypes.c_uint16),
        ]

    def __init__(self, process_name: str, cfg: ScanConfig):
        self.cfg = cfg
        self._lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        self._setup_funcs()

        pid = _find_pid_macos(process_name)
        if not pid:
            raise MemoryScanError(
                f"Processo '{process_name}' non trovato: Arena e' in esecuzione?"
            )
        self.process_id = pid

        self_task = ctypes.c_uint.in_dll(self._lib, "mach_task_self_").value
        self._task = ctypes.c_uint(0)
        kr = self._lib.task_for_pid(self_task, pid, ctypes.byref(self._task))
        if kr != self._KERN_SUCCESS:
            raise MemoryScanError(
                f"task_for_pid fallito (err={kr}). Serve eseguire con 'sudo'.\n"
                "Se anche con sudo fallisce, potrebbe essere SIP/hardened runtime a "
                "bloccare la lettura della memoria di Arena su questo Mac."
            )

    def _setup_funcs(self) -> None:
        lib = self._lib
        lib.task_for_pid.restype = ctypes.c_int
        lib.task_for_pid.argtypes = [
            ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_uint),
        ]
        lib.mach_vm_read.restype = ctypes.c_int
        lib.mach_vm_read.argtypes = [
            ctypes.c_uint, ctypes.c_uint64, ctypes.c_uint64,
            ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint),
        ]
        lib.mach_vm_region.restype = ctypes.c_int
        lib.mach_vm_region.argtypes = [
            ctypes.c_uint, ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64), ctypes.c_int, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
        ]

    def read_bytes(self, address: int, length: int) -> bytes:
        if address < 0 or length <= 0:
            return b""
        data_ptr = ctypes.c_uint64(0)
        data_cnt = ctypes.c_uint(0)
        kr = self._lib.mach_vm_read(
            self._task.value, address, length,
            ctypes.byref(data_ptr), ctypes.byref(data_cnt),
        )
        if kr != self._KERN_SUCCESS:
            raise OSError(f"mach_vm_read fallito: {kr}")
        return ctypes.string_at(data_ptr.value, data_cnt.value)

    def _readable_regions(self) -> Iterable[Tuple[int, int]]:
        addr = ctypes.c_uint64(0)
        while True:
            size = ctypes.c_uint64(0)
            info = self._RegionInfo()
            cnt = ctypes.c_uint(self._VM_REGION_BASIC_INFO_COUNT_64)
            obj = ctypes.c_uint(0)
            kr = self._lib.mach_vm_region(
                self._task.value, ctypes.byref(addr), ctypes.byref(size),
                self._VM_REGION_BASIC_INFO_64, ctypes.byref(info),
                ctypes.byref(cnt), ctypes.byref(obj),
            )
            if kr != self._KERN_SUCCESS:
                break
            if info.protection & self._VM_PROT_READ:
                yield addr.value, size.value
            addr.value += size.value

    def pattern_scan_all(self, pattern: bytes) -> List[int]:
        limit = self.cfg.max_region_mb * 1024 * 1024
        results: List[int] = []
        for addr, size in self._readable_regions():
            if size > limit:
                continue
            try:
                data = self.read_bytes(addr, size)
            except OSError:
                continue
            offset = 0
            while True:
                idx = data.find(pattern, offset)
                if idx == -1:
                    break
                results.append(addr + idx)
                offset = idx + 1
        return results


class _WindowsMem(_ProcessMemory):
    """Lettore di memoria per Windows basato su pymem (dipendenza opzionale)."""

    def __init__(self, process_name: str, cfg: ScanConfig):
        try:
            import pymem  # type: ignore
        except ImportError as exc:  # pragma: no cover - dipende dalla piattaforma
            raise MemoryScanError(
                "Su Windows il memory scanning richiede il pacchetto 'pymem'.\n"
                "Installa con:  pip install pymem"
            ) from exc
        self._pymem = pymem
        try:
            self._pm = pymem.Pymem(process_name)
        except Exception as exc:  # pragma: no cover
            raise MemoryScanError(
                f"Impossibile agganciare '{process_name}': Arena e' in esecuzione? "
                f"({exc})"
            ) from exc
        self.process_id = self._pm.process_id

    def read_bytes(self, address: int, length: int) -> bytes:
        return self._pm.read_bytes(address, length)

    def pattern_scan_all(self, pattern: bytes) -> List[int]:
        # pymem tratta il pattern come regex di byte.
        return self._pm.pattern_scan_all(re.escape(pattern), return_multiple=True)


def open_process_memory(cfg: ScanConfig) -> _ProcessMemory:
    """Aggancia il processo di Arena, scegliendo il lettore per piattaforma."""
    if sys.platform == "darwin":
        return MacOSMem("MTGA", cfg)
    if sys.platform == "win32":
        return _WindowsMem("MTGA.exe", cfg)
    raise MemoryScanError(
        "Memory scanning non supportato su questa piattaforma "
        f"({sys.platform}). Solo macOS e Windows."
    )


# ---------------------------------------------------------------------------
# Estrazione e scoring dei blocchi
# ---------------------------------------------------------------------------
def _extract_blocks(data: bytes, cfg: ScanConfig, stride_w: int, off_w: int) -> List[Dict[int, int]]:
    """Estrae blocchi di coppie (id, qty) leggendo `data` a passo `stride_w`."""
    n_ints = len(data) // 4
    if n_ints < 2:
        return []
    try:
        ints = struct.unpack_from(f"<{n_ints}I", data)
    except struct.error:
        return []
    blocks: List[Dict[int, int]] = []
    current: Dict[int, int] = {}
    misses = 0
    i = off_w
    while i + 1 < n_ints:
        k, v = ints[i], ints[i + 1]
        if cfg.min_arena_id <= k < cfg.max_arena_id and cfg.min_qty <= v <= cfg.max_qty:
            current[k] = current.get(k, 0) + v
            misses = 0
        else:
            misses += 1
            if misses > cfg.max_gap:
                if len(current) >= cfg.min_block_size:
                    blocks.append(current)
                current = {}
                misses = 0
        i += stride_w
    if len(current) >= cfg.min_block_size:
        blocks.append(current)
    return blocks


def _scan_region(mem: _ProcessMemory, addr: int, cfg: ScanConfig) -> List[Dict[int, int]]:
    size = cfg.scan_range_mb * 1024 * 1024
    start = max(0, addr - size // 2)
    try:
        data = mem.read_bytes(start, size)
    except Exception:
        # Pagine non mappate/parziali: OSError su macOS, MemoryReadError (pymem)
        # su Windows. In entrambi i casi si salta la finestra.
        return []
    blocks: List[Dict[int, int]] = []
    for stride_w in cfg.strides_words:
        for off_w in range(stride_w):
            blocks.extend(_extract_blocks(data, cfg, stride_w, off_w))
    return blocks


def _find_blocks(mem: _ProcessMemory, addresses: Sequence[int], cfg: ScanConfig) -> List[Dict[int, int]]:
    addresses = sorted(set(addresses))
    # Deduplica hit ravvicinati: una sola finestra per zona.
    filtered: List[int] = []
    for a in addresses:
        if not filtered or a - filtered[-1] > 1024 * 1024:
            filtered.append(a)
    blocks: List[Dict[int, int]] = []
    for addr in filtered:
        blocks.extend(_scan_region(mem, addr, cfg))
    return blocks


def _select_best(
    candidates: List[Dict[int, int]],
    anchors: Sequence[Anchor],
    known_ids: Set[int],
) -> Optional[Dict[int, int]]:
    if not candidates:
        return None
    anchor_pairs = {(aid, a.quantity) for a in anchors for aid in a.arena_ids}
    anchor_ids = {aid for a in anchors for aid in a.arena_ids}
    n_anchors = max(len(anchors), 1)
    scored: List[Tuple[Dict[int, int], float, int, int]] = []
    for blk in candidates:
        if not blk:
            continue
        known = sum(1 for k in blk if k in known_ids)
        known_ratio = known / len(blk)
        anchors_exact = sum(1 for k, v in blk.items() if (k, v) in anchor_pairs)
        anchors_id = sum(1 for k in blk if k in anchor_ids)
        size_score = min(len(blk) / 5000, 1.0)
        score = (
            known_ratio * 0.40
            + (anchors_exact / n_anchors) * 0.30
            + (anchors_id / n_anchors) * 0.15
            + size_score * 0.15
        )
        scored.append((blk, score, anchors_exact, known))
    if not scored:
        return None
    scored.sort(key=lambda x: (x[1], x[2], x[3]), reverse=True)
    return scored[0][0]


def _validate(block: Dict[int, int], known_ids: Set[int]) -> bool:
    if not block or not (10 <= len(block) <= 100_000):
        return False
    known = sum(1 for k in block if k in known_ids)
    if known / len(block) < 0.30:
        return False
    if sum(block.values()) > 500_000:
        return False
    return True


# ---------------------------------------------------------------------------
# API pubblica
# ---------------------------------------------------------------------------
def scan_collection(
    anchors: Sequence[Anchor],
    known_ids: Set[int],
    cfg: Optional[ScanConfig] = None,
    log=None,
) -> Dict[int, int]:
    """Aggancia Arena e ricerca il blocco collezione a partire dalle anchor.

    Ritorna la mappa {arena_id: quantita'}. Solleva MemoryScanError se Arena
    non e' agganciabile o se nessun blocco valido viene trovato.
    """
    if len(anchors) < 3:
        raise MemoryScanError(
            "Servono almeno 3 anchor (carte possedute con quantita' esatta)."
        )
    cfg = cfg or ScanConfig()

    def _say(msg: str) -> None:
        if log:
            log(msg)

    mem = open_process_memory(cfg)
    _say(f"Agganciato a MTGA (PID {mem.process_id}).")

    # Anchor con quantita' piu' alta = pattern piu' raro = meno falsi positivi.
    ordered = sorted(anchors, key=lambda a: -a.quantity)
    for idx, primary in enumerate(ordered, 1):
        _say(f"Anchor {idx}/{len(ordered)}: {primary.name} (x{primary.quantity})")
        addrs: List[int] = []
        for aid in primary.arena_ids:
            pattern = struct.pack("<II", aid, primary.quantity)
            try:
                hits = mem.pattern_scan_all(pattern)
            except Exception as exc:  # noqa: BLE001 - robustezza scansione
                _say(f"  errore scansione: {exc}")
                continue
            if hits:
                _say(f"  {len(hits)} hit per grpId {aid}")
                addrs.extend(hits)
        if not addrs:
            _say("  nessun hit, provo la prossima anchor.")
            continue
        candidates = _find_blocks(mem, addrs, cfg)
        best = _select_best(candidates, anchors, known_ids)
        if best and _validate(best, known_ids):
            known = sum(1 for k in best if k in known_ids)
            pct = 100 * known / len(best)
            _say(
                f"Collezione trovata: {len(best)} voci "
                f"({known} note nel DB, {pct:.0f}%)."
            )
            return best
        _say("  blocco migliore non valido, provo la prossima anchor.")

    raise MemoryScanError(
        "Nessun blocco collezione valido trovato in memoria.\n"
        "Suggerimenti:\n"
        "  - Assicurati di essere sulla schermata Decks/Collezione in Arena\n"
        "  - Verifica che le quantita' delle anchor siano ESATTE\n"
        "  - Usa rare/mythic possedute in numero preciso (es. x1)\n"
        "  - Aumenta la finestra con --scan-range (default 8 MB)"
    )


def build_name_index(index: Dict[int, dict]) -> Dict[str, List[int]]:
    """Da {grpId: meta} costruisce {nome_lower: [grpId, ...]} per le anchor."""
    name_index: Dict[str, List[int]] = {}
    for grp, meta in index.items():
        name = (meta.get("name") or "").strip().lower()
        if name:
            name_index.setdefault(name, []).append(grp)
    return name_index


def resolve_anchor(name: str, quantity: int, name_index: Dict[str, List[int]]) -> Anchor:
    """Crea un'Anchor risolvendo il nome carta in tutti i suoi GrpId."""
    key = name.strip().lower()
    ids = name_index.get(key)
    if not ids:
        raise MemoryScanError(f"Carta non trovata nel database: {name!r}")
    if not 1 <= quantity <= 400:
        raise MemoryScanError(f"Quantita' non valida per {name!r}: {quantity}")
    return Anchor(name=name.strip(), quantity=quantity, arena_ids=list(ids))
