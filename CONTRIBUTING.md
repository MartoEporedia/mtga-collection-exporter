# Contribuire a MTGA Collection Exporter

Grazie per l'interesse! Questo è un piccolo progetto della community e ogni contributo è
benvenuto: segnalazioni di bug, idee, miglioramenti alla documentazione o codice.

Il progetto ha una sola regola di fondo: **zero dipendenze esterne** (solo la libreria
standard di Python 3) e **accesso in sola lettura** ai file di gioco. Mantieni queste due
proprietà in ogni contributo.

---

## Indice

- [Segnalare un bug](#segnalare-un-bug)
- [Proporre una funzionalità](#proporre-una-funzionalità)
- [Preparare l'ambiente](#preparare-lambiente)
- [Workflow per una Pull Request](#workflow-per-una-pull-request)
- [Stile del codice](#stile-del-codice)
- [Messaggi di commit](#messaggi-di-commit)
- [Testare le modifiche](#testare-le-modifiche)
- [Codice di condotta](#codice-di-condotta)

---

## Segnalare un bug

Apri una **[Issue](https://github.com/MartoEporedia/mtga-collection-exporter/issues)** e includi:

- **Sistema operativo** e versione (es. macOS 15, Windows 11).
- **Versione di Python** (`python3 --version`).
- **Comando eseguito** e output completo (allega l'errore).
- Cosa ti aspettavi e cosa è successo invece.

> ⚠️ **Non allegare mai il tuo `Player.log` per intero**: può contenere informazioni personali.
> Se serve mostrare il formato, incolla **solo** una riga `PlayerInventory.GetPlayerCardsV3`
> anonimizzata (puoi sostituire le quantità con valori fittizi).

Prima di aprire una nuova issue, controlla se ne esiste già una simile.

## Proporre una funzionalità

Apri una Issue con l'etichetta *enhancement* descrivendo il caso d'uso: **cosa** vuoi ottenere
e **perché** è utile. Per cambiamenti grossi, discutiamone nell'issue **prima** di scrivere
codice, così eviti lavoro sprecato.

Idee già in roadmap: integrazione opt-in con le API di `deckassistant`, nuovi formati di
export, filtri (per set/rarità).

## Preparare l'ambiente

Non serve installare nulla oltre a **Python 3.8+**.

```bash
# 1. Fai il fork del repo su GitHub, poi clona il TUO fork
git clone https://github.com/<tuo-utente>/mtga-collection-exporter.git
cd mtga-collection-exporter

# 2. Collega il repo originale come "upstream" (per restare aggiornato)
git remote add upstream https://github.com/MartoEporedia/mtga-collection-exporter.git

# 3. Crea un branch per la tua modifica
git checkout -b fix/descrizione-breve
```

Per lavorare ti basta avere MTG Arena installato con i **Detailed Logs** attivi (vedi il
[README](README.md#prerequisito-abilitare-i-detailed-logs)), oppure un `Player.log` e un
`Raw_CardDatabase_*.mtga` di esempio da passare con `--log` / `--db`.

## Workflow per una Pull Request

1. **Forka** il repository e clona il tuo fork.
2. Crea un **branch dedicato** con un nome descrittivo:
   - `fix/...` per correzioni di bug
   - `feat/...` per nuove funzionalità
   - `docs/...` per la documentazione
3. Fai le tue modifiche, **una PR = un'intenzione** (evita PR che mescolano cose scorrelate).
4. Verifica che lo script compili e funzioni (vedi [Testare le modifiche](#testare-le-modifiche)).
5. Aggiorna il **README** se cambi comportamento, opzioni o output.
6. **Commit** con un messaggio chiaro e **push** sul tuo fork.
7. Apri la **Pull Request** verso il branch `main` di questo repo. Nella descrizione spiega
   *cosa* cambia e *perché*, e collega l'eventuale issue (`Closes #123`).
8. Rispondi ai commenti della review; per aggiornare la PR basta pushare altri commit sullo
   stesso branch.

Tieni il tuo branch aggiornato con `main`:

```bash
git fetch upstream
git rebase upstream/main
```

## Stile del codice

- **Python standard library soltanto** — nessuna dipendenza esterna, niente `pip install`.
- Segui **[PEP 8](https://peps.python.org/pep-0008/)**. Se hai `black`/`flake8` installati,
  usali pure, ma non sono obbligatori né inclusi nel progetto.
- Nomi di funzioni e variabili **descrittivi**; mantieni lo stile del codice esistente.
- Aggiungi un breve **commento** dove la logica non è ovvia (come già fatto per il parsing del
  JSON o la gestione delle localizzazioni).
- Gli errori attesi si segnalano sollevando `ExporterError`, così l'utente vede un messaggio
  pulito senza traceback.
- Preserva il comportamento **sola lettura** sul database (`mode=ro`): non scrivere mai sui
  file di gioco.

## Messaggi di commit

Usa messaggi brevi e in imperativo, preferibilmente in stile
[Conventional Commits](https://www.conventionalcommits.org/):

```
feat: aggiungi export in formato .dek per MTGO
fix: gestisci payload GetPlayerCardsV3 su una sola riga
docs: chiarisci i percorsi su Windows con Steam
```

## Testare le modifiche

Non c'è (ancora) una suite di test automatici. Come minimo, prima di aprire una PR:

```bash
# 1. Lo script deve compilare senza errori
python3 -m py_compile mtga_export.py

# 2. Deve funzionare con un log di esempio e il database reale
printf '[UnityCrossThreadLogger]<== PlayerInventory.GetPlayerCardsV3(1) {"77124": 4}\n' > /tmp/sample.log
python3 mtga_export.py --log /tmp/sample.log --db "<percorso Raw_CardDatabase>" --out-dir /tmp/out

# 3. Controlla i file generati in /tmp/out
```

Se aggiungi una funzionalità, includi nella descrizione della PR un esempio di come l'hai
verificata. Contributi che introducono **test automatici** sono particolarmente graditi.

## Codice di condotta

Sii rispettoso e costruttivo. Critichiamo il codice, non le persone. Comportamenti offensivi o
molesti non sono tollerati. In assenza di un file dedicato, si applicano i principi del
[Contributor Covenant](https://www.contributor-covenant.org/).

---

Grazie di nuovo per contribuire! 🎉
