# Contribuire a MTGA Collection Exporter

Grazie per l'interesse! Questo è un piccolo progetto della community e ogni contributo è
benvenuto: segnalazioni di bug, idee, miglioramenti alla documentazione o codice.

Il progetto ha una regola di fondo: **niente dipendenze su macOS** (solo la libreria standard
di Python 3; l'unica eccezione è `pymem`, richiesto solo per il memory scan su Windows) e
**accesso in sola lettura** a memoria e file di gioco. Mantieni queste proprietà in ogni
contributo.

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

> ⚠️ **Non allegare dati personali**: né il `Player.log` completo né i file `collection.*` o
> `anchors.json` integrali (contengono la tua collezione). Per mostrare un formato, incolla solo
> poche righe di esempio, con id/quantità fittizi.

Prima di aprire una nuova issue, controlla se ne esiste già una simile.

## Proporre una funzionalità

Apri una Issue con l'etichetta *enhancement* descrivendo il caso d'uso: **cosa** vuoi ottenere
e **perché** è utile. Per cambiamenti grossi, discutiamone nell'issue **prima** di scrivere
codice, così eviti lavoro sprecato.

Idee già in roadmap: integrazione opt-in con le API di `deckassistant`, nuovi formati di
export, filtri (per set/rarità).

## Preparare l'ambiente

Per eseguire i **test** non serve installare nulla oltre a **Python 3.8+** (e non serve Arena:
i test sono autosufficienti). Per provare il **memory scan** dal vivo serve Arena in esecuzione
e i permessi di lettura memoria (`sudo` su macOS; `pip install -r requirements.txt` e terminale
admin su Windows).

```bash
# 1. Fai il fork del repo su GitHub, poi clona il TUO fork
git clone https://github.com/<tuo-utente>/mtga-collection-exporter.git
cd mtga-collection-exporter

# 2. Collega il repo originale come "upstream" (per restare aggiornato)
git remote add upstream https://github.com/MartoEporedia/mtga-collection-exporter.git

# 3. Crea un branch per la tua modifica
git checkout -b fix/descrizione-breve
```

Prerequisiti d'uso completi (sudo, anchor card) nel
[README](README.md#prerequisiti-sudo-e-anchor-card). Per lavorare sul parser legacy basta un
`Player.log` e un `Raw_CardDatabase_*.mtga` di esempio da passare con `--source log --log` /
`--db`.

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

- **Python standard library** — nessuna dipendenza su macOS. L'unica eccezione ammessa è
  `pymem`, e solo per il memory scan su Windows (import ritardato, così il resto gira senza).
- Segui **[PEP 8](https://peps.python.org/pep-0008/)**. Se hai `black`/`flake8` installati,
  usali pure, ma non sono obbligatori né inclusi nel progetto.
- Nomi di funzioni e variabili **descrittivi**; mantieni lo stile del codice esistente.
- Aggiungi un breve **commento** dove la logica non è ovvia (come già fatto per il parsing del
  JSON o la gestione delle localizzazioni).
- Gli errori attesi si segnalano sollevando `ExporterError`, così l'utente vede un messaggio
  pulito senza traceback.
- Preserva il comportamento **sola lettura**: database aperto con `mode=ro` e memoria letta
  senza mai scrivere sul processo o sui file di gioco.

## Messaggi di commit

Usa messaggi brevi e in imperativo, preferibilmente in stile
[Conventional Commits](https://www.conventionalcommits.org/):

```
feat: aggiungi export in formato .dek per MTGO
fix: scarta le quantità impossibili dal memory scan
docs: chiarisci i prerequisiti sudo e anchor
```

## Testare le modifiche

Il progetto ha una suite di test basata su `unittest` (solo libreria standard). Prima di aprire
una PR:

```bash
# 1. Lo script deve compilare senza errori
python3 -m py_compile mtga_export.py

# 2. Esegui i test automatici
python3 -m unittest discover -s tests -v
```

I test in `tests/test_export.py` costruiscono un database SQLite minimo e un `Player.log`
sintetico, e verificano la logica del memory scan (estrazione blocchi, scoring, validazione,
pulizia) con buffer di byte simulati — quindi **non serve Arena** né `sudo` per eseguirli. La
stessa suite gira in automatico su ogni push e PR tramite GitHub Actions
(vedi `.github/workflows/ci.yml`).

Se aggiungi una funzionalità, **aggiungi anche un test** che la copra e includi nella
descrizione della PR come l'hai verificata.

## Codice di condotta

Partecipando al progetto accetti di rispettare il nostro
[**Codice di Condotta**](CODE_OF_CONDUCT.md): sii rispettoso e costruttivo, critichiamo il
codice, non le persone.

---

Grazie di nuovo per contribuire! 🎉
