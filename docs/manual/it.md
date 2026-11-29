# Manuale di Tomolux

Tomolux apre immagini e video medici (DICOM, NIfTI, NRRD, Interfile, file video) e li
converte in immagini, video, schede PDF o copie DICOM comuni. È pensato soprattutto per la
**didattica**: lezioni, presentazioni, corsi e divulgazione. Serve anche per la ricerca e
per gli archivi personali. **Non è un dispositivo medico e non va usato per la diagnosi.**

**Un caso didattico in tre passi:** apri l'esame (sezione 2), scegli le immagini e la
finestra da mostrare (sezione 3), poi *Esporta…* con il profilo **slides** o **teaching**
(sezione 5). Prima di mostrare le immagini, controlla a occhio che non sia rimasto nessun
dato del paziente (sezione 4).

Il manuale è organizzato per attività. Il riferimento completo delle opzioni è nel
[README](../../README.md) (in inglese); ogni comando ha anche `--help`.

Indice:
1. [Primi passi](#1-primi-passi)
2. [Aprire un esame](#2-aprire-un-esame)
3. [Guardare le immagini](#3-guardare-le-immagini)
4. [Condividere immagini in sicurezza](#4-condividere-immagini-in-sicurezza)
5. [Esportare per slide, didattica e articoli](#5-esportare-per-slide-didattica-e-articoli)
6. [Esportare per analisi e archiviazione](#6-esportare-per-analisi-e-archiviazione)
7. [Copie DICOM anonimizzate](#7-copie-dicom-anonimizzate)
8. [Automatizzare: profili e cartella sorvegliata](#8-automatizzare-profili-e-cartella-sorvegliata)
9. [Risoluzione dei problemi](#9-risoluzione-dei-problemi)

---

## 1. Primi passi

**App autonoma.** Scarica dalla pagina Releases l'archivio per il tuo sistema,
estrailo e avvia `tomolux-view` (il player), oppure usa `tomolux` (riga di comando) dalla
stessa cartella. Non serve installare altro. Al primo avvio:

- il player mostra le **condizioni d'uso** ([DISCLAIMER.it.md](../DISCLAIMER.it.md)): Tomolux non è
  un dispositivo medico, è fornito "così com'è" senza garanzie, e sei responsabile di come lo usi
  e di controllare ciò che condividi. Si avvia solo se le accetti;

- **Windows**: SmartScreen può segnalare un editore sconosciuto: *Ulteriori informazioni → Esegui comunque*.
- **macOS**: clic destro sull'app → *Apri*, solo la prima volta.

**Verifica dell'installazione** in qualsiasi momento con `tomolux selftest`: prova ogni
decoder, l'encoder video, le traduzioni e il player, e stampa `all checks passed`.

**Lingua.** L'inglese è la lingua predefinita. *Impostazioni → Lingua* nel player, oppure
`--lang it` da riga di comando (anche `TOMOLUX_LANG`). Disponibili italiano, francese,
tedesco e spagnolo.

## 2. Aprire un esame

- **Player**: *Apri file* / *Apri cartella* nella barra degli strumenti, oppure trascina
  file e cartelle sulla finestra.
- **Riga di comando**: `tomolux info /percorso/esame` elenca il contenuto senza convertire.

Cosa riconosce Tomolux:

| Hai | Cosa succede |
|---|---|
| Un **CD/DVD** d'esame con `DICOMDIR` | vengono lette solo le immagini elencate; i programmi di visualizzazione sul disco sono ignorati |
| Una cartella di **slice DICOM** (TC, RM) | le slice sono raggruppate in serie e ordinate per posizione |
| Una clip di **ecografia** o **angiografia** | mostrata come filmato riproducibile, con la sua frequenza |
| Un DICOM con **video incorporato** (MPEG-2, H.264, HEVC) | riprodotto e convertito senza rileggere tutto il file |
| **NIfTI / Analyze / MGH / NRRD / MetaImage** | mostrati in orientamento radiologico |
| **Interfile** (medicina nucleare) | intestazione e file dati devono stare nella stessa cartella |
| Un **video** comune (endoscopia, MP4, AVI, …) | letto in streaming |
| **Immagini separate** di una serie (foto ecografiche, proiezioni radiografiche) | raggruppate come *serie di immagini*: si sfogliano con lo slider; esportate in PNG |

Più esami nella stessa cartella compaiono nell'albero come *Studio 1*, *Studio 2*, …;
nessun nome di paziente viene mostrato.

Le serie grandi (oltre 256 MB) si aprono subito e le slice vengono decodificate solo quando servono.

## 3. Guardare le immagini

![Il player con una serie TC](img/player.png)

| Azione | Mouse / tasto |
|---|---|
| Frame successivo / precedente | rotellina, ← → |
| Dieci frame | Shift+← →, PagSu / PagGiù |
| Play / pausa | Spazio (J / K / L: indietro / pausa / avanti) |
| Zoom / sposta / adatta | Ctrl+rotellina / trascina col tasto sinistro / doppio clic o F |
| Finestra / livello | trascina col tasto destro; preset nel pannello laterale |
| Inverti / ripristina | I / R |
| Valore del pixel (HU per la TC) | barra di stato, sotto il cursore |

La **barra di riproduzione** ha primo/ultimo, passo singolo, riproduzione all'indietro,
ripetizione, velocità (0,25×–4×) e uno slider di scorrimento: passandoci sopra si vede
l'anteprima del frame.

**Volumi** (TC, RM): scegli *assiale*, *coronale* o *sagittale* in *Piano*.
**Layout** (Ctrl+1/2/3):
- *singolo*;
- *confronto*: affianca un esame precedente a quello attuale; lo scorrimento è sincronizzato;
- *MPR*: tre piani con mirino collegato; un clic in una vista sposta le altre.

![Vista a tre piani](img/mpr.png)

**Opzioni di visualizzazione** nel pannello laterale: mappa colore (PET e medicina nucleare si aprono in *hot iron*), proiezione
a spessore (MIP per i vasi, MinIP per le vie aeree, media) e overlay DICOM (spenti di
default perché possono contenere testo).

**Tag**: *Tag DICOM* (Ctrl+T) elenca ogni attributo. Nomi, date, ID e tag privati restano
nascosti finché non scegli *Mostra dati del paziente*.

## 4. Condividere immagini in sicurezza

Le immagini mediche contengono dati personali in due posti: nei **metadati del file**
(nome, data di nascita, ID, ospedale) e a volte **nei pixel** (testo stampato
dall'apparecchio, tipico di ecografia, endoscopia e screenshot). Tomolux gestisce entrambi,
ma **la verifica del risultato prima della condivisione spetta a te.**

Cosa fa Tomolux di default:
- le esportazioni PNG, JPEG, TIFF, MP4, GIF e PDF **non contengono metadati DICOM**; i nomi
  dei file sono `<Modalità>_S<serie>_<hash>`;
- *Anonimizza* è **attivo** di default (*Impostazioni*);
- **ecografia**: se il file registra le regioni dell'immagine (la maggior parte degli
  ecografi moderni), il testo fuori dall'immagine viene oscurato, a schermo e in ogni esportazione.

![Ecografia con l'intestazione impressa nascosta](img/ultrasound_masked.png)

Cosa devi controllare:
1. Dopo l'apertura, la barra di stato indica quante serie potrebbero contenere testo
   impresso che non si può nascondere automaticamente (senza regioni, screenshot, video
   comuni); per la serie corrente lo trovi nel pannello informazioni alla voce *Testo impresso*.
2. Per queste, premi **M** (*Maschera area*) e trascina un rettangolo sopra il testo. La
   maschera vale per tutti i frame. *Applica queste maschere a tutte le serie della stessa dimensione*
   (menu del pulsante) le riusa per l'intero esame. Da riga di comando: `--mask x0,y0,x1,y1`.
3. Il testo **dentro** l'immagine (misure, etichette scritte dall'operatore) viene mantenuto:
   mascheralo se identifica qualcuno.
4. Apri e guarda i file esportati prima di inviarli.

Dal punto di vista legale, le esportazioni anonimizzate sono di solito dati
**pseudonimizzati** (GDPR): trattali come dati personali a meno di essere certo che nessuno
possa risalire al paziente. Vedi [LEGAL.md](../LEGAL.md).

## 5. Esportare per slide, didattica e articoli

**Player**: *Esporta…* esporta la serie corrente così come la vedi (finestra, piano,
proiezione, mappa colori, maschere) oppure tutte le serie. **Salva fotogramma** salva solo
l'immagine visibile.

![La finestra di esportazione](img/export_dialog.png)

Scelte consigliate:

| Obiettivo | Scelta |
|---|---|
| Una slide | profilo **slides** (PNG, dimensione 2×, barra di scala e lettere di orientamento) |
| Un caso didattico | profilo **teaching** (PNG, più MP4 per clip e volumi; annotati) |
| Una panoramica di tutta la serie | profilo **contact-sheet** (una pagina PNG + un PDF) |
| Una clip per PowerPoint/Keynote | MP4, codec `h264` |
| Una figura con sfumature morbide | PNG, profondità `16` |

Esempi da riga di comando:

```bash
tomolux convert esame/ -o out/ --profile slides
tomolux convert tc/ -o out/ -f mp4 -w lung -p coronal
tomolux convert eco.dcm -o out/ -f mp4 -f gif
tomolux convert tc/ -o out/ -f png --slab mip:15 --annotate
```

**Barra di scala e lettere di orientamento** (`--annotate`) sono calcolate dalla geometria
DICOM: R/L, A/P, S/I (convenzione internazionale, dall'inglese), piani obliqui compresi; per l'ecografia
dalla calibrazione della sonda. Se la geometria manca vengono omesse, non indovinate.

## 6. Esportare per analisi e archiviazione

Le immagini a 8 bit conservano solo la finestra che vedi. Per conservare i valori originali:

| Profondità | Conserva | Formati |
|---|---|---|
| `full` | ogni valore originale, senza perdita (es. tutte le HU) | PNG/TIFF 16 bit, MKV (FFV1) |
| `float` | valori frazionari (SUV della PET, mappe di dose) | TIFF 32 bit |

I profili **archive** (`full`) e **analysis** (`float`, senza ricampionamento) impostano
già tutto. Un file `<serie>.json` accanto alle immagini indica come ricavare il valore reale
(`valore = pixel × slope + intercept`), le unità, la spaziatura dei pixel e la frequenza dei
frame. ImageJ/Fiji, Python e MATLAB leggono questi file direttamente.

Per un PACS o un altro visualizzatore DICOM, il profilo **pacs** scrive file **DICOM
Secondary Capture** (formato `dcm`), anonimi di default.

### File di volume per software di ricerca

Per 3D Slicer, ITK-SNAP, FSL, SPM, AMIDE e programmi simili, spunta **File di volume** in
*Esporta…* (oppure usa `-f nii`, `-f nrrd`, `-f mha`, `-f analyze`, `-f interfile`). Ogni
volume di TC, RM, PET o medicina nucleare diventa un unico file con tutti i valori originali
e la sua posizione nel corpo:

| Formato | File | Posizione e orientamento |
|---|---|---|
| NIfTI | `.nii.gz` | sì (consigliato) |
| NRRD, MetaImage | `.nrrd`, `.mha` | sì |
| Analyze 7.5 | `.hdr` + `.img` | no, solo la spaziatura (formato vecchio) |
| Interfile 3.3 | `.hv` + `.v` | no, solo la spaziatura (medicina nucleare) |

I file NIfTI conservano anche la finestra che vedi (es. TC 40/400), così si aprono con lo
stesso contrasto. Questi file non contengono dati del paziente. Immagini a colori, video e piani ricostruiti
non vengono scritti come volumi, e nemmeno le serie che non sono un'unica pila regolare di
fette (es. RM di diffusione con più volumi nelle stesse posizioni): un messaggio lo segnala.
Tomolux inoltre *apre* i file PET ECAT 7 (`.v`). Questi file servono per ricerca e didattica,
**non per uso diagnostico**.

## 7. Copie DICOM anonimizzate

Per dare file DICOM a qualcun altro (un collega, un progetto di ricerca):

- **Player**: *Anonimizza…*; **riga di comando**: `tomolux anonymize esame/ -o anon/`.
- Gli originali non vengono mai modificati.
- Vengono rimossi nomi, ID, dati di struttura e apparecchio, descrizioni e tag privati; gli
  UID sono sostituiti; il testo impresso delle ecografie e le tue maschere manuali vengono
  oscurati nei dati dei pixel.
- Ogni paziente riceve uno pseudonimo come `ANON-3F9A2C1B`.
- **Date**: rimosse di default. `--dates shift` sposta tutte le date di un paziente dello
  stesso scarto segreto (1–10 anni), così l'intervallo tra gli esami resta invariato: utile
  per gli studi di follow-up.
- **Stessi codici tra esecuzioni diverse**: passa ogni volta lo stesso segreto, con `--salt`
  o meglio con la variabile d'ambiente `TOMOLUX_SALT`. Tieni il segreto riservato: chi lo
  possiede può ricollegare gli pseudonimi agli ID originali dei pazienti.
- `anonymization_log.csv` documenta cosa è stato fatto su ogni file (senza nomi né percorsi).
- **TC/RM della testa**: una ricostruzione 3D può mostrare il volto. `--deface`
  (sperimentale) rimuove la regione del volto dai volumi assiali della testa. Controlla
  sempre il risultato, per esempio con una scheda riassuntiva (contact sheet).

## 8. Automatizzare: profili e cartella sorvegliata

I **profili** salvano un insieme di opzioni di esportazione con un nome:

```bash
tomolux profiles list
tomolux profiles save lezione -f png -f mp4 --annotate -w soft
tomolux convert esame/ -o out/ --profile lezione
```

Nel player: *Esporta… → Salva come profilo…*. I profili sono piccoli file JSON e non
contengono mai percorsi o dati dei pazienti.

**Cartella sorvegliata**: converte ogni esame che arriva in una cartella.

```bash
tomolux watch /percorso/arrivi -o /percorso/out --profile teaching
tomolux watch /percorso/arrivi -o /percorso/out --profile teaching --once   # da un'attività pianificata
```

I file vengono convertiti quando non cambiano più da 10 secondi (`--settle`), così una copia
in corso non viene mai elaborata a metà. I file già convertiti sono ricordati (come hash) in
`.tomolux_watch.json` nella cartella di destinazione.

## 9. Risoluzione dei problemi

| Problema | Soluzione |
|---|---|
| Un file viene saltato con "Unable to decode the pixel data" | l'immagine compressa è danneggiata; Tomolux la rifiuta senza chiudersi. Prova un'altra copia dell'esame |
| "… above the … MB limit" | l'intestazione richiede un'immagine enorme. Se il file è autentico, aumenta `TOMOLUX_MAX_MEMORY_MB` |
| Una TC appare slavata | scegli una finestra TC (`-w soft`, `lung`, `bone`, …) oppure `-w auto` |
| Il video non parte in PowerPoint | esporta con `--video-codec h264` (`h265` e `ffv1` richiedono player recenti o VLC) |
| Un file Interfile o MHD non si apre | il file dati deve stare nella stessa cartella dell'intestazione |
| Interfaccia nella lingua sbagliata | *Impostazioni → Lingua*, oppure `--lang it` |
| Altro | esegui `tomolux selftest` e allega l'output quando segnali il problema |
