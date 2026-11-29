# MTGA Collection Exporter

[![CI](https://github.com/MartoEporedia/mtga-collection-exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/MartoEporedia/mtga-collection-exporter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)

Esporta la tua collezione di **Magic: The Gathering Arena** in **CSV**, **JSON** e **testo
importabile** (Moxfield / MTGGoldfish / Arena), leggendo le quantità possedute **dalla memoria
del processo di Arena in esecuzione** e i metadati carta dal database locale del gioco.

- **Zero dipendenze su macOS**: solo la libreria standard di Python 3 (Mach VM via `ctypes`).
  Su Windows serve `pymem` (`pip install pymem`).
- **Multipiattaforma**: **macOS** (testato) e **Windows** (implementato via `pymem`, non ancora
  verificato su hardware Windows — feedback benvenuto).
- **Sicuro**: memoria e database vengono letti in **sola lettura**, nessun file o processo di
  Arena viene mai modificato.

> ⚠️ **Perché la memoria e non il log?** Le build recenti di Arena **non scrivono più** la
> collezione nel `Player.log` (l'endpoint `PlayerInventory.GetPlayerCardsV3` non viene più
> emesso, nemmeno con i *Detailed Logs* attivi). L'unico modo affidabile oggi è leggerla dalla
> RAM del gioco. Il vecchio metodo basato sul log resta disponibile con `--source log` per le
> installazioni che lo supportano ancora.

---

## Indice

1. [Come funziona (in breve)](#come-funziona-in-breve)
2. [Prerequisiti: sudo e anchor card](#prerequisiti-sudo-e-anchor-card)
3. [Installazione ed esecuzione](#installazione-ed-esecuzione)
4. [Opzioni da riga di comando](#opzioni-da-riga-di-comando)
5. [File prodotti](#file-prodotti)
6. [Come funziona (in dettaglio)](#come-funziona-in-dettaglio)
   - [Le due sorgenti dati di Arena](#le-due-sorgenti-dati-di-arena)
   - [Percorsi per sistema operativo](#percorsi-per-sistema-operativo)
   - [Pipeline interna e funzioni chiave](#pipeline-interna-e-funzioni-chiave)
   - [Dettagli tecnici importanti](#dettagli-tecnici-importanti)
7. [Risoluzione dei problemi](#risoluzione-dei-problemi)
8. [Domande frequenti](#domande-frequenti)
9. [Roadmap](#roadmap)
10. [Contribuire](#contribuire)
11. [Licenza](#licenza)

---

## Come funziona (in breve)

Arena non offre un export nativo della collezione. Lo script la **ricostruisce** unendo due
sorgenti:

1. **Quante copie possiedi di ogni carta** → lette **dalla memoria del processo `MTGA`**
   mentre il gioco è in esecuzione. In RAM la collezione è un array di coppie
   `(grpId, quantità)`; non conoscendone l'indirizzo, si usano delle **anchor** (carte che
   possiedi con quantità esatta) per localizzarlo. (`grpId` è l'ID numerico interno con cui
   Arena identifica ogni carta.)
2. **Nome, set, numero e rarità di ogni carta** → dal **database SQLite**
   `Raw_CardDatabase_*.mtga`, che Arena scarica insieme agli asset di gioco.

```
Memoria MTGA ─┐
              ├─► [ join su grpId ] ─► collection.csv / .json / _arena.txt
CardDB.mtga  ─┘
```

Le quantità impossibili (carte non-base con più di 4 copie, tipico rumore del memory scan)
vengono scartate automaticamente e segnalate a schermo (`--keep-impossible` per tenerle).

---

## Prerequisiti: sudo e anchor card

**1. Arena in esecuzione.** Apri il gioco e vai sulla schermata **Decks/Collezione**, così la
collezione è caricata in memoria.

**2. Permessi di lettura memoria (`sudo` su macOS).** Leggere la memoria di un altro processo
richiede privilegi: su macOS `task_for_pid` funziona solo via `sudo`. Su Windows di norma basta
eseguire il terminale come amministratore.

**3. Almeno 3 anchor card.** Carte che possiedi con **quantità esatta**, per localizzare il
blocco in memoria. Consigli:
- Meglio **rare/mythic** possedute in numero preciso (es. `x1`) o common/uncommon a `x4`.
- Evita le terre base (quantità enormi e ambigue).
- Il nome dev'essere quello **esatto** nella lingua del database (default `enUS`).

Le anchor si passano con `--anchor "Nome:QTA"` (ripetibile), con `--anchors-file` (JSON), o in
modo interattivo se lanci lo script in un terminale senza passarle.

---

## Installazione ed esecuzione

Serve **Python 3** (già presente su macOS; su Windows da
[python.org](https://www.python.org/) — spunta *"Add Python to PATH"*, poi
`pip install -r requirements.txt`).

```bash
# macOS — memory scan (default), anchor da file
sudo python3 mtga_export.py --anchors-file anchors.json --out-dir out
```

```bash
# macOS — anchor inline
sudo python3 mtga_export.py --out-dir out \
  --anchor "Ragavan, Nimble Pilferer:4" \
  --anchor "Allosaurus Shepherd:4" \
  --anchor "Necroduality:1"
```

```powershell
# Windows (terminale come amministratore)
python mtga_export.py --anchors-file anchors.json --out-dir out
```

Esempio di `anchors.json`:

```json
[
  ["Ragavan, Nimble Pilferer", 4],
  ["Allosaurus Shepherd", 4],
  ["Necroduality", 1]
]
```

---

## Opzioni da riga di comando

| Flag                | Default           | Descrizione                                                             |
|---------------------|-------------------|-------------------------------------------------------------------------|
| `--source`          | `memory`          | Sorgente quantità: `memory` (RAM di Arena) o `log` (Player.log, legacy). |
| `--anchor`          | –                 | Carta posseduta con quantità esatta, formato `Nome:QTA`. Ripetibile (min 3). |
| `--anchors-file`    | –                 | File JSON con lista di `[nome, quantità]` per le anchor.                 |
| `--scan-range`      | `8` (MB)          | Finestra di memoria letta attorno a ogni hit.                           |
| `--max-gap`         | `16`              | Slot non validi tollerati dentro il blocco collezione.                  |
| `--keep-impossible` | off               | Non scartare le carte non-base con quantità >4 (di norma rumore).       |
| `--out-dir`         | cartella corrente | Cartella dove scrivere i file di output.                                |
| `--lang`            | `enUS`            | Lingua dei nomi carta. Es.: `itIT`, `deDE`, `esES`, `frFR`, `ptBR`, `jaJP`, `koKR`. |
| `--formats`         | `csv,json,arena`  | Quali file generare, separati da virgola. Sottoinsieme di `csv,json,arena`. |
| `--log`             | auto              | (solo `--source log`) Percorso esplicito del `Player.log`.              |
| `--db`              | auto              | Percorso esplicito del `Raw_CardDatabase_*.mtga` (bypassa l'auto-detection). |

**Altri esempi**

```bash
# Solo CSV, nomi in italiano (anche le anchor vanno in italiano!)
sudo python3 mtga_export.py --lang itIT --formats csv --anchors-file anchors_it.json

# Vecchio metodo basato sul log (solo build che lo supportano)
python3 mtga_export.py --source log --log "/percorso/Player.log"
```

---

## File prodotti

Tutti nella cartella `--out-dir` (default: quella corrente).

### `collection.csv`
Foglio apribile in Excel / Numbers / Google Sheets. Una riga per carta.

```csv
Name,Set,CollectorNumber,Rarity,Quantity
"Nicol Bolas, God-Pharaoh",AKR,247,Mythic,1
Half-Elf Monk,AFR,19,Common,4
```

I nomi con virgole vengono quotati automaticamente secondo lo standard CSV.

### `collection.json`
Dump strutturato, pensato per essere riusato da altri programmi. Contiene un blocco `meta`
(metadati dell'export) e la lista `cards`.

```json
{
  "meta": {
    "exported_at": "2026-08-09T09:46:18",
    "source": "memory",
    "source_db": "/…/Raw_CardDatabase_xxx.mtga",
    "language": "enUS",
    "unique_cards": 1234,
    "total_copies": 5678,
    "unknown_cards": 0
  },
  "cards": [
    { "name": "Half-Elf Monk", "set": "AFR", "collector_number": "19",
      "rarity": "Common", "quantity": 4 }
  ]
}
```

### `collection_arena.txt`
Formato testo importabile in **Moxfield**, **MTGGoldfish** e nel deck builder di **Arena**.

```
4 Half-Elf Monk (AFR) 19
1 Nicol Bolas, God-Pharaoh (AKR) 247
```

Formato di ogni riga: `<quantità> <Nome> (<SET>) <NumeroCollezione>`.

---

## Come funziona (in dettaglio)

### Le due sorgenti dati di Arena

**1. Le quantità — memoria del processo `MTGA`**

In RAM la collezione è un array compatto di coppie `(grpId: uint32, quantità: uint32)`
little-endian. Lo scanner (`mtga_memory.py`):

1. impacchetta ogni **anchor** come `struct.pack("<II", grpId, quantità)` e cerca quel pattern
   di byte in tutte le regioni di memoria leggibili del processo;
2. attorno a ogni hit legge una finestra (`--scan-range`, default 8 MB) ed estrae blocchi di
   coppie plausibili (`grpId` in 1000–900000, quantità in 1–400), provando stride di 8/12/16
   byte per assorbire eventuale padding del record;
3. **assegna un punteggio** a ogni blocco candidato (quanti `grpId` sono noti nel database,
   quante anchor combaciano esattamente, dimensione) e sceglie il migliore;
4. **valida** il blocco (≥30% di id noti, totale copie ragionevole).

Su macOS l'accesso avviene con le **Mach VM API** (`task_for_pid`, `mach_vm_read`,
`mach_vm_region`) via `ctypes` — da cui il requisito `sudo`. Su Windows tramite `pymem`.

> **Metodo legacy (`--source log`).** Le vecchie build scrivevano la collezione nel
> `Player.log` come `[UnityCrossThreadLogger]<== PlayerInventory.GetPlayerCardsV3(...) {"77124":
> 4, …}` (mappa `grpId → quantità`, vinceva l'ultimo dump). Le build recenti non lo fanno più,
> ma il parser resta disponibile per chi ne ha bisogno.

**2. I metadati — `Raw_CardDatabase_*.mtga`**

È un normale **database SQLite**. Le tabelle che servono:

- `Cards` — una riga per carta, con: `GrpId` (l'ID usato nel log), `TitleId` (rimando al nome
  localizzato), `ExpansionCode` (set, es. `AFR`), `CollectorNumber`, `Rarity` (intero).
- `Localizations_<lang>` — i testi tradotti; qui vive il nome della carta. Colonne: `LocId`,
  `Formatted`, `Loc` (il testo).

Il collegamento è: `Cards.GrpId` → (via `Cards.TitleId` = `Localizations.LocId`) → nome carta.

La rarità è un intero mappato così:

| Valore | Rarità   |
|--------|----------|
| 0      | Token    |
| 1      | Basic    |
| 2      | Common   |
| 3      | Uncommon |
| 4      | Rare     |
| 5      | Mythic   |

### Percorsi per sistema operativo

Rilevati automaticamente (override con `--log` / `--db`).

| OS      | Player.log                                                             | Database carte                                                      |
|---------|------------------------------------------------------------------------|--------------------------------------------------------------------|
| macOS   | `~/Library/Logs/Wizards Of The Coast/MTGA/Player.log`                  | `~/Library/Application Support/com.wizards.mtga/Downloads/Raw/`     |
| Windows | `%USERPROFILE%\AppData\LocalLow\Wizards Of The Coast\MTGA\Player.log`  | `…\MTGA\MTGA_Data\Downloads\Raw\` (Program Files / Steam / Epic)    |

Su Windows lo script prova più installazioni comuni: installer standalone
(`Program Files\Wizards of the Coast\MTGA`), **Steam** (`steamapps\common\MTGA`) ed
**Epic Games**. Se il log principale non contiene un dump, prova anche `Player-prev.log`. Se
ci sono più database, sceglie **il più recente** per data di modifica.

### Pipeline interna e funzioni chiave

Due file: `mtga_export.py` (orchestrazione, DB, output) e `mtga_memory.py` (memory scan).

| Funzione                                | Ruolo                                                                                  |
|-----------------------------------------|----------------------------------------------------------------------------------------|
| `find_card_database()`                  | Individua il `.mtga` (glob multipli per OS; il più recente vince) o usa `--db`.         |
| `collect_collection_from_memory()`      | Costruisce le anchor e ricava `grpId → quantità` dalla memoria di Arena.                |
| `mtga_memory.scan_collection()`         | Aggancia il processo, cerca le anchor, estrae e valida il blocco collezione.            |
| `clean_memory_collection()`             | Scarta le quantità impossibili (non-base con >4 copie), tipico rumore dello scan.       |
| `parse_collection()` *(`--source log`)* | Metodo legacy: scorre i `Player.log` e ritorna il dump più recente.                     |
| `load_card_index()`                     | Legge il DB (sola lettura) e costruisce `grpId → {name, set, number, rarity}`.          |
| `build_rows()`                          | Unisce quantità e metadati, ordina per set → numero → nome.                            |
| `write_csv/json/arena()`                | Scrivono i tre formati.                                                                 |
| `main()`                                | Orchestrazione, riepilogo a schermo, gestione errori.                                   |

Flusso: `main` → localizza il DB → `load_card_index` (metadati) → sorgente quantità
(`collect_collection_from_memory` di default, oppure `parse_collection` con `--source log`) →
`clean_memory_collection` → `build_rows` (join) → `write_*` (output) → riepilogo.

### Dettagli tecnici importanti

- **JSON inline *e* multi-riga.** A seconda della versione del client, il payload può stare
  sulla stessa riga del marker oppure sulle righe successive. `_extract_balanced_json` conta le
  parentesi graffe (ignorando quelle dentro le stringhe), quindi gestisce entrambi i casi.
- **Vince l'ultimo dump.** La ricerca parte dal fondo del log: se il dump più recente non è un
  JSON valido, lo script risale a quello precedente finché ne trova uno buono.
- **Nomi localizzati non inglesi.** In inglese il nome "pulito" ha `Formatted = 0`, ma in molte
  lingue (es. italiano) esiste **solo** `Formatted = 1`. Per ogni titolo lo script prende quindi
  la riga con `Formatted` **minimo disponibile**, e ripulisce eventuali tag HTML (es. `<nobr>`)
  dal testo. Così tutte le lingue funzionano correttamente.
- **Carte non risolte.** Un `grpId` presente nel log ma assente dal database (tipico dei set
  nuovissimi non ancora scaricati dal client) finisce comunque nell'export come
  `Unknown (<grpId>)`, senza interrompere l'esecuzione; il conteggio è riportato nel riepilogo
  e nel campo `meta.unknown_cards`.
- **Sola lettura.** Il database viene aperto con URI `file:…?mode=ro`: nessuna scrittura sui
  file di gioco.

---

## Risoluzione dei problemi

| Messaggio / sintomo                                              | Causa e soluzione                                                                                  |
|-----------------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| *"task_for_pid fallito … Serve eseguire con 'sudo'"*            | Rilancia con `sudo` (macOS) o come amministratore (Windows). Se persiste, SIP/hardened runtime può bloccare la lettura. |
| *"Processo 'MTGA' non trovato"*                                 | Arena non è in esecuzione: avvialo e apri la schermata **Decks/Collezione**.                        |
| *"Nessun blocco collezione valido trovato in memoria"*          | Anchor con quantità non esatte o poche: usa 3–5 rare/mythic con quantità precise; assicurati di essere sulla Collezione; prova `--scan-range 16`. |
| *"Carta non trovata nel database"* (anchor)                     | Nome anchor errato o lingua sbagliata: usa il nome esatto nella lingua del DB (default `enUS`).     |
| Molte carte `Scartate` per quantità impossibile                 | Rumore normale del memory scan: vengono già rimosse. Con `--keep-impossible` le vedi tutte.         |
| *"Database carte … non trovato"*                                | Installazione non standard: passa il file con `--db` (cercalo in `…\MTGA_Data\Downloads\Raw\`).     |
| *"Lingua 'xx' non presente nel database"*                       | Codice lingua errato. Usa uno tra `enUS, itIT, deDE, esES, frFR, ptBR, jaJP, koKR`.                 |
| Molte righe `Unknown (…)`                                       | Il database è più vecchio della collezione: apri Arena così scarica gli asset aggiornati, poi riprova. |

---

## Domande frequenti

**Modifica o rischia il mio account?**
No. Legge soltanto la memoria del processo (in sola lettura) e il database locale; non scrive
nulla e non comunica con i server di Wizards. Non è un tool di cheating: legge dati che sono già
tuoi, senza interferire col gioco.

**Devo tenere Arena aperto?**
Sì, con `--source memory` Arena deve essere in esecuzione (schermata Decks/Collezione), perché
la collezione viene letta dalla RAM del gioco.

**Perché serve `sudo`?**
Leggere la memoria di un altro processo è un'operazione privilegiata: su macOS `task_for_pid`
richiede `sudo`; su Windows serve un terminale come amministratore.

**Come aggiorno l'export dopo aver aperto nuove buste?**
Rilancia lo script con Arena aperto: rilegge la collezione aggiornata dalla memoria.

**Posso avere i nomi in italiano?**
Sì: `--lang itIT`. Ricorda che anche le **anchor** vanno scritte in italiano.

---

## Roadmap

- **Integrazione opzionale con le API di `deckassistant`** (opt-in, non ancora implementata):
  inviare/sincronizzare la collezione esportata verso quelle API. La struttura di
  `collection.json` (`meta` + `cards`) è già adatta a essere spedita a un endpoint.

---

## Contribuire

Contributi benvenuti: bug, idee, documentazione o codice. In breve:

1. **Segnala un bug o proponi un'idea** aprendo una
   [Issue](https://github.com/MartoEporedia/mtga-collection-exporter/issues).
2. **Vuoi scrivere codice?** Forka il repo, crea un branch (`fix/...` o `feat/...`), fai le tue
   modifiche e apri una **Pull Request** verso `main`.
3. **Due regole d'oro:** solo libreria standard di Python su macOS (unica eccezione: `pymem` su
   Windows) e accesso in **sola lettura** a memoria e file di gioco.

> 🔒 Quando segnali un problema, **non allegare log completi né output `collection.*` integrali**:
> possono contenere dati personali. Bastano il messaggio d'errore e poche righe di esempio.

I dettagli completi (setup, stile del codice, workflow PR, come testare) sono in
**[CONTRIBUTING.md](CONTRIBUTING.md)**. Partecipando accetti il
**[Codice di Condotta](CODE_OF_CONDUCT.md)**.

---

## Licenza

Distribuito con licenza **MIT**. Vedi il file [`LICENSE`](LICENSE).

Questo è un progetto della community, **non affiliato né supportato da Wizards of the Coast**.
Magic: The Gathering e MTG Arena sono marchi di Wizards of the Coast LLC. Lo strumento legge
solo file locali generati dal gioco e non interagisce con i server di Wizards.
