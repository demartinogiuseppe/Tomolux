# Checklist di prova prima di una release

Da seguire a mano su un computer vero (con schermo), con la build dell'app per quel
sistema. Tempo indicativo: 45 minuti. Annota per ogni punto **OK / problema** e, per i
problemi, il messaggio esatto e l'output di `tomolux selftest`.

Usa esami **tuoi** o di persone che hanno acconsentito, e lasciali fuori dalla repo.
Se qualcosa va storto non mandare il file: manda la descrizione (`tomolux info CARTELLA`
non mostra dati del paziente).

## Prima della build: test su GitHub (manuali)
I test su GitHub partono solo a mano, per scelta. Lanciali dopo ogni modifica al codice e
sempre prima di una release:
- [ ] *Actions → tests → Run workflow* (su `main`): lint, tipi e tutti i test su Windows, macOS e Linux. Deve finire in verde.
- [ ] *Actions → fuzz → Run workflow* (40 minuti predefiniti): nessun *finding*.
- [ ] Solo dopo: *Actions → build apps → Run workflow* con la versione (es. `v0.3.1`).

## 0. Preparazione
- [ ] Scarica l'archivio per il tuo sistema dalla pagina della release (o da *Actions → build apps*) e scompattalo.
- [ ] `tomolux selftest` stampa `all checks passed`.
- [ ] Avvia `tomolux-view`: compaiono le **condizioni d'uso** (non è un dispositivo medico, così com'è, nessuna responsabilità).
- [ ] Premi *Quit*: l'app si chiude. Riavvia e premi *I accept*: si apre la finestra, in inglese.
- [ ] Riavvia ancora: le condizioni non vengono richieste una seconda volta.
- [ ] *Settings → Language → Italiano*: l'interfaccia passa in italiano; riavvia e resta in italiano.

## 0bis. Avvisi legali dentro l'app
- [ ] *About* / *Informazioni*: compaiono "non è un dispositivo medico", "così com'è" e l'esclusione di responsabilità.
- [ ] `tomolux terms` stampa le condizioni; `tomolux --version` riporta l'avviso.
- [ ] Nella cartella dell'app ci sono `DISCLAIMER.md`, `BUNDLE_LICENSE.txt`, `THIRD_PARTY_NOTICES.md` e la cartella `licenses` (con `qt`, `ffmpeg`, `Python`, `VERSIONS.txt`).
- [ ] Sulla pagina della release ci sono `ffmpeg-sources.tar.gz` e i sorgenti di Qt e PySide6.

## 1. Un CD o DVD di un ospedale
- [ ] *Apri cartella* sulla radice del disco (dove c'è `DICOMDIR`): compaiono gli studi, non i file del viewer del CD.
- [ ] Il caricamento mostra l'avanzamento e non blocca la finestra.
- [ ] Nell'albero non compaiono nomi del paziente; i metadati tecnici non mostrano nome, data di nascita, ID.
- [ ] *Tag DICOM* (Ctrl+T): i dati identificativi sono nascosti finché non scegli *Mostra dati del paziente*.

## 2. Guardare le immagini
- [ ] TC o RM: rotella, frecce, PgSu/PgGiù scorrono le fette; lo slider e l'anteprima al passaggio del mouse funzionano.
- [ ] Finestra/livello con il tasto destro; i preset TC (polmone, osso, …) cambiano l'immagine.
- [ ] *Piano*: coronale e sagittale hanno proporzioni corrette (non schiacciate).
- [ ] Layout MPR (Ctrl+3): un clic in una vista sposta il mirino nelle altre.
- [ ] Confronto (Ctrl+2) con un altro esame: lo scorrimento è sincronizzato.
- [ ] Zoom con Ctrl+rotella, spostamento con trascinamento, doppio clic per adattare.
- [ ] Su uno schermo ad alta risoluzione (Retina/4K) testi e icone sono nitidi.
- [ ] Con il tema scuro del sistema l'interfaccia resta leggibile.
- [ ] Trascina una cartella sulla finestra: si apre.

## 3. Ecografia (il punto più importante per la privacy)
- [ ] Un'ecografia con nome/data stampati in alto: nel player l'intestazione è **nera** e il pannello dice *Testo impresso: nascosto*.
- [ ] *Impostazioni → Mostra il testo impresso nel visualizzatore*: il testo ricompare; rimetti l'opzione com'era.
- [ ] Un'ecocardio o una clip: Play/Pausa/indietro, velocità, loop.
- [ ] Un'ecografia **senza** regioni (la barra di stato lo segnala): *Maschera area* (M), disegna un rettangolo sul testo; *Applica queste maschere a tutte le serie della stessa dimensione* (menu del pulsante).
- [ ] Esporta in PNG e MP4: apri i file e **controlla a occhio** che il testo non ci sia.

## 4. Esportazione
- [ ] *Esporta…* con le impostazioni predefinite: PNG/MP4 nella cartella scelta, nomi senza dati del paziente.
- [ ] Profilo **teaching** su un esame misto: video solo per clip e volumi.
- [ ] MP4 si apre in PowerPoint/Keynote e nel lettore di sistema.
- [ ] Una PET o scintigrafia: si apre in *hot iron*; l'esportazione PNG è ingrandita (non 128 px).
- [ ] *Salva fotogramma* salva esattamente ciò che vedi (finestra, mappa colori, maschere).
- [ ] Profilo **archive** su una TC: PNG a 16 bit + `.json`; ImageJ/Fiji li apre.
- [ ] *File di volume → NIfTI* e *NRRD* su una TC: si aprono in 3D Slicer o ITK-SNAP con l'anatomia al posto giusto (lettere di orientamento coerenti con Tomolux) e i valori in HU.
- [ ] Una RM di diffusione (se ne hai una): il messaggio dice che non è una pila regolare e non scrive il volume.

## 5. Anonimizzazione DICOM
- [ ] *Anonimizza…* su un esame: i file prodotti si aprono in un altro viewer (es. Horos, RadiAnt, Weasis).
- [ ] Nel viewer esterno: nome = `ANON-…`, date assenti, ecografie senza testo impresso.
- [ ] Gli originali non sono stati modificati (data di modifica invariata).
- [ ] `anonymization_log.csv` non contiene nomi né percorsi.

## 6. Riga di comando
- [ ] `tomolux info CARTELLA` elenca le serie.
- [ ] `tomolux convert CARTELLA -o out --profile slides` produce PNG ingranditi con barra di scala.
- [ ] `tomolux watch ARRIVI -o out --once` converte un esame copiato nella cartella.

## 7. Robustezza
- [ ] Apri una cartella con file non medici (foto, PDF, ZIP): vengono ignorati senza errori.
- [ ] Apri un esame molto grande (oltre 1000 fette): la finestra resta reattiva; MPR entro pochi secondi.
- [ ] Chiudi l'app durante un'esportazione lunga: nessun processo resta attivo.

Se tutti i punti sono OK su Windows, macOS e (se ti serve) Linux, la build è pronta
per la fase di distribuzione.
