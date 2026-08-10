<!--
Grazie per il contributo! Compila i punti qui sotto.
Vedi CONTRIBUTING.md per i dettagli sul workflow.
-->

## Descrizione

<!-- Cosa cambia questa PR e perché? -->

## Issue collegata

<!-- Es.: Closes #123 -->

## Tipo di modifica

- [ ] 🐛 Bug fix (correzione che non rompe comportamenti esistenti)
- [ ] ✨ Nuova funzionalità
- [ ] 📝 Documentazione
- [ ] ♻️ Refactoring / manutenzione

## Come è stata testata

<!-- Comandi eseguiti, log/DB di esempio usati, output verificato. -->

```bash
python3 -m py_compile mtga_export.py mtga_memory.py
python3 -m unittest discover -s tests
```

## Checklist

- [ ] Il codice usa **solo la libreria standard** su macOS (unica eccezione ammessa: `pymem`, solo per il memory scan su Windows).
- [ ] L'accesso a memoria e file di gioco resta in **sola lettura**.
- [ ] `python3 -m py_compile mtga_export.py mtga_memory.py` passa senza errori.
- [ ] I test (`python3 -m unittest discover -s tests`) passano.
- [ ] Ho aggiornato il **README** se ho cambiato opzioni, comportamento o output.
