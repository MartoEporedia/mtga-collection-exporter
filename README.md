# MTGA Collection Exporter

[![CI](https://github.com/MartoEporedia/mtga-collection-exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/MartoEporedia/mtga-collection-exporter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)

Esporta la tua collezione di **Magic: The Gathering Arena** in **CSV**, **JSON** e **testo
importabile** (Moxfield / MTGGoldfish / Arena), leggendo direttamente i file locali del gioco.

- **Zero dipendenze**: solo la libreria standard di Python 3.
- **Multipiattaforma**: **macOS** e **Windows** (percorsi rilevati automaticamente). Su
  Linux/Wine si passano i percorsi a mano.
- **Sicuro**: il database di gioco viene aperto in **sola lettura**, nessun file di Arena
  viene mai modificato.

---

## Indice

1. [Come funziona (in breve)](#come-funziona-in-breve)
2. [Prerequisito: abilitare i Detailed Logs](#prerequisito-abilitare-i-detailed-logs)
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
file che il gioco tiene già sul disco:

1. **Quante copie possiedi di ogni carta** → stanno nel **`Player.log`**, dove Arena scrive
   periodicamente un payload `PlayerInventory.GetPlayerCardsV3`, cioè una mappa
   `grpId → quantità`. (`grpId` è l'ID numerico interno con cui Arena identifica ogni carta.)
2. **Nome, set, numero e rarità di ogni carta** → stanno nel **database SQLite**
   `Raw_CardDatabase_*.mtga`, che Arena scarica insieme agli asset di gioco.

Lo script legge le quantità dal log, risolve ogni `grpId` in dati leggibili tramite il
database, e scrive i file di output.

```
Player.log ─┐
            ├─► [ join su grpId ] ─► collection.csv / .json / _arena.txt
CardDB.mtga ┘
```

---

## Prerequisito: abilitare i Detailed Logs

La collezione compare nel `Player.log` **solo se** i log dettagliati di Arena sono attivi.
È un'impostazione da mettere **una volta sola**:

1. Apri **MTG Arena**
2. **Settings** (icona ingranaggio) → scheda **Account**
3. Spunta **"Detailed Logs (Plugin Support)"**
4. **Riavvia** Arena
5. Apri la schermata **Collection** (o **Decks**): così il client riscrive la collezione
   aggiornata nel log
6. Esegui lo script

> Se questo passo manca, lo script **non trova la collezione** nel log e te lo dice
> esplicitamente, ristampando queste istruzioni. Non è un errore dello script: è Arena che
> senza i Detailed Logs non scrive i dati.

---

## Installazione ed esecuzione

Serve solo **Python 3** (già presente su macOS; su Windows si scarica da
[python.org](https://www.python.org/) — durante l'installazione spunta *"Add Python to PATH"*).

```bash
# macOS / Linux
cd mtga_mac_exporter
python3 mtga_export.py
```

```powershell
# Windows (PowerShell o Prompt dei comandi)
cd mtga_mac_exporter
python mtga_export.py
```

Senza argomenti, lo script rileva da solo log e database e scrive i tre file nella cartella
corrente.

---

## Opzioni da riga di comando

| Flag         | Default             | Descrizione                                                             |
|--------------|---------------------|-------------------------------------------------------------------------|
| `--out-dir`  | cartella corrente   | Cartella dove scrivere i file di output.                                |
| `--lang`     | `enUS`              | Lingua dei nomi carta. Es.: `itIT`, `deDE`, `esES`, `frFR`, `ptBR`, `jaJP`, `koKR`. |
| `--formats`  | `csv,json,arena`    | Quali file generare, separati da virgola. Sottoinsieme di `csv,json,arena`. |
| `--log`      | auto                | Percorso esplicito del `Player.log` (bypassa l'auto-detection).         |
| `--db`       | auto                | Percorso esplicito del `Raw_CardDatabase_*.mtga` (bypassa l'auto-detection). |

**Esempi**

```bash
# Solo CSV, nomi in italiano, output sul Desktop
python3 mtga_export.py --lang itIT --formats csv --out-dir ~/Desktop

# Percorsi manuali (utile su Linux/Wine o installazioni non standard)
python3 mtga_export.py \
  --log "/percorso/Player.log" \
  --db  "/percorso/Raw_CardDatabase_xxx.mtga"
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
    "source_log": "/…/Player.log",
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

**1. Le quantità — `Player.log`**

Con i Detailed Logs attivi, Arena scrive nel log righe come:

```
[UnityCrossThreadLogger]<== PlayerInventory.GetPlayerCardsV3(...) {"77124": 4, "77127": 2, …}
```

Il payload JSON è una mappa `grpId → quantità posseduta`. Il gioco lo riscrive ogni volta che
apri la collezione o i mazzi, quindi nel log possono esistere **più dump**: quello valido è
**l'ultimo** (il più recente).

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

Tutto in un unico file, `mtga_export.py`:

| Funzione                 | Ruolo                                                                                  |
|--------------------------|----------------------------------------------------------------------------------------|
| `find_card_database()`   | Individua il `.mtga` (glob multipli per OS; il più recente vince) o usa `--db`.         |
| `resolve_log_paths()`    | Restituisce i `Player.log` candidati, in ordine di priorità, o usa `--log`.            |
| `parse_collection()`     | Scorre i log candidati e ritorna la mappa `grpId → quantità` del dump più recente.      |
| `_parse_from_text()`     | Trova l'**ultima** occorrenza del marker `GetPlayerCardsV3` che produce un JSON valido. |
| `_extract_balanced_json()` | Estrae l'oggetto JSON contando le graffe (regge sia JSON inline sia multi-riga).      |
| `load_card_index()`      | Legge il DB (sola lettura) e costruisce `grpId → {name, set, number, rarity}`.          |
| `build_rows()`           | Unisce quantità e metadati, ordina per set → numero → nome.                            |
| `write_csv/json/arena()` | Scrivono i tre formati.                                                                 |
| `main()`                 | Orchestrazione, riepilogo a schermo, gestione errori.                                   |

Flusso: `main` → localizza le sorgenti → `parse_collection` (quantità) → `load_card_index`
(metadati) → `build_rows` (join) → `write_*` (output) → stampa il riepilogo.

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
| *"Nessun dump della collezione trovato nel Player.log"*         | Detailed Logs disattivi. Segui il [prerequisito](#prerequisito-abilitare-i-detailed-logs).         |
| *"Player.log non trovato"*                                      | Arena mai avviato su questo utente, o percorso non standard: usa `--log`.                           |
| *"Database carte … non trovato"*                                | Installazione non standard: passa il file con `--db` (cercalo in `…\MTGA_Data\Downloads\Raw\`).     |
| *"Lingua 'xx' non presente nel database"*                       | Codice lingua errato. Usa uno tra `enUS, itIT, deDE, esES, frFR, ptBR, jaJP, koKR`.                 |
| Molte righe `Unknown (…)`                                       | Il database è più vecchio della collezione: apri Arena così scarica gli asset aggiornati, poi riprova. |
| Conteggi che sembrano vecchi                                    | Apri la schermata Collection in Arena per forzare un nuovo dump, poi riesegui lo script.           |

---

## Domande frequenti

**Modifica o rischia il mio account?**
No. Legge soltanto file locali (il database in sola lettura) e non comunica con i server di
Wizards. Non tocca nulla del gioco.

**Devo tenere Arena aperto?**
No. I dati restano sul disco anche a gioco chiuso. Serve solo che, almeno una volta con i
Detailed Logs attivi, tu abbia aperto la collezione per generare il dump.

**Come aggiorno l'export dopo aver aperto nuove buste?**
Apri la schermata Collection in Arena (aggiorna il log), poi riesegui lo script.

**Posso avere i nomi in italiano?**
Sì: `--lang itIT`.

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
3. **Due regole d'oro:** solo libreria standard di Python (nessuna dipendenza) e accesso in
   **sola lettura** ai file di gioco.

> 🔒 Quando segnali un problema, **non allegare il tuo `Player.log` completo**: può contenere
> dati personali. Incolla al massimo una riga `GetPlayerCardsV3` anonimizzata.

I dettagli completi (setup, stile del codice, workflow PR, come testare) sono in
**[CONTRIBUTING.md](CONTRIBUTING.md)**. Partecipando accetti il
**[Codice di Condotta](CODE_OF_CONDUCT.md)**.

---

## Licenza

Distribuito con licenza **MIT**. Vedi il file [`LICENSE`](LICENSE).

Questo è un progetto della community, **non affiliato né supportato da Wizards of the Coast**.
Magic: The Gathering e MTG Arena sono marchi di Wizards of the Coast LLC. Lo strumento legge
solo file locali generati dal gioco e non interagisce con i server di Wizards.
