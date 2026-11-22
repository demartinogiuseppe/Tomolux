"""Source of the translation catalogues; run to regenerate src/medconv/locales/*.json.

Each entry: English source string -> (it, fr, de, es). Keep {placeholders} unchanged.
"""

from __future__ import annotations

import json
from pathlib import Path

T: dict[str, tuple[str, str, str, str]] = {
    # ------------------------------------------------------------------ names (presets, planes, kinds)
    "dicom": ("DICOM (dal file)", "DICOM (du fichier)", "DICOM (aus Datei)", "DICOM (del archivo)"),
    "auto": ("automatica", "automatique", "automatisch", "automática"),
    "full": ("intervallo completo", "plage complète", "voller Bereich", "rango completo"),
    "brain": ("encefalo", "cerveau", "Gehirn", "cerebro"),
    "subdural": ("subdurale", "sous-dural", "subdural", "subdural"),
    "stroke": ("ictus", "AVC", "Schlaganfall", "ictus"),
    "soft": ("tessuti molli", "tissus mous", "Weichteile", "tejidos blandos"),
    "mediastinum": ("mediastino", "médiastin", "Mediastinum", "mediastino"),
    "liver": ("fegato", "foie", "Leber", "hígado"),
    "lung": ("polmone", "poumon", "Lunge", "pulmón"),
    "bone": ("osso", "os", "Knochen", "hueso"),
    "acquired": ("acquisito", "acquis", "aufgenommen", "adquirido"),
    "axial": ("assiale", "axial", "axial", "axial"),
    "coronal": ("coronale", "coronal", "koronal", "coronal"),
    "sagittal": ("sagittale", "sagittal", "sagittal", "sagital"),
    "image": ("immagine", "image", "Bild", "imagen"),
    "volume": ("volume", "volume", "Volumen", "volumen"),
    "cine": ("cine", "ciné", "Cine", "cine"),
    "video": ("video", "vidéo", "Video", "vídeo"),
    # ------------------------------------------------------------------ info table keys
    "Modality": ("Modalità", "Modalité", "Modalität", "Modalidad"),
    "Sop class": ("Classe SOP", "Classe SOP", "SOP-Klasse", "Clase SOP"),
    "Transfer syntax": ("Sintassi di trasferimento", "Syntaxe de transfert", "Transfersyntax", "Sintaxis de transferencia"),
    "Photometric": ("Fotometria", "Photométrie", "Photometrie", "Fotometría"),
    "Bits stored": ("Bit memorizzati", "Bits stockés", "Gespeicherte Bits", "Bits almacenados"),
    "Pixel spacing": ("Spaziatura pixel", "Espacement des pixels", "Pixelabstand", "Espaciado de píxel"),
    "Manufacturer": ("Produttore", "Fabricant", "Hersteller", "Fabricante"),
    "Study description": ("Descrizione studio", "Description de l'étude", "Studienbeschreibung", "Descripción del estudio"),
    "Series description": ("Descrizione serie", "Description de la série", "Serienbeschreibung", "Descripción de la serie"),
    "Format": ("Formato", "Format", "Format", "Formato"),
    "Dims": ("Dimensioni", "Dimensions", "Dimensionen", "Dimensiones"),
    "Voxel mm": ("Voxel mm", "Voxel mm", "Voxel mm", "Vóxel mm"),
    "Note": ("Nota", "Remarque", "Hinweis", "Nota"),
    "Type of data": ("Tipo di dati", "Type de données", "Datentyp", "Tipo de datos"),
    "Number format": ("Formato numerico", "Format numérique", "Zahlenformat", "Formato numérico"),
    "Duration s": ("Durata s", "Durée s", "Dauer s", "Duración s"),
    "Codec": ("Codec", "Codec", "Codec", "Códec"),
    "Kind": ("Tipo", "Type", "Art", "Tipo"),
    "Plane": ("Piano", "Plan", "Ebene", "Plano"),
    "Frames": ("Frame", "Images", "Bilder", "Fotogramas"),
    "Size": ("Dimensione", "Taille", "Größe", "Tamaño"),
    "Spacing (mm)": ("Spaziatura (mm)", "Espacement (mm)", "Abstand (mm)", "Espaciado (mm)"),
    "Frame rate": ("Frequenza fotogrammi", "Fréquence d'images", "Bildrate", "Velocidad de fotogramas"),
    "Stored window": ("Finestra memorizzata", "Fenêtre enregistrée", "Gespeichertes Fenster", "Ventana almacenada"),
    "Burned-in text": ("Testo impresso", "Texte incrusté", "Eingebrannter Text", "Texto incrustado"),
    "hidden": ("nascosto", "masqué", "ausgeblendet", "oculto"),
    "shown (can be hidden)": ("visibile (si può nascondere)", "affiché (peut être masqué)",
                              "sichtbar (kann ausgeblendet werden)", "visible (se puede ocultar)"),
    "possible, cannot be hidden automatically: {reason}": (
        "possibile, non nascondibile automaticamente: {reason}",
        "possible, impossible à masquer automatiquement : {reason}",
        "möglich, kann nicht automatisch ausgeblendet werden: {reason}",
        "posible, no se puede ocultar automáticamente: {reason}"),
    "Property": ("Proprietà", "Propriété", "Eigenschaft", "Propiedad"),
    "Value": ("Valore", "Valeur", "Wert", "Valor"),
    # ------------------------------------------------------------------ mask reasons
    "no Ultrasound Regions in the file": (
        "nessuna Ultrasound Region nel file", "aucune Ultrasound Region dans le fichier",
        "keine Ultrasound Regions in der Datei", "no hay Ultrasound Regions en el archivo"),
    "incomplete Ultrasound Regions": (
        "Ultrasound Regions incomplete", "Ultrasound Regions incomplètes",
        "unvollständige Ultrasound Regions", "Ultrasound Regions incompletas"),
    "malformed Ultrasound Regions": (
        "Ultrasound Regions non valide", "Ultrasound Regions mal formées",
        "fehlerhafte Ultrasound Regions", "Ultrasound Regions mal formadas"),
    "Ultrasound Regions do not match the image size (image resized after acquisition?)": (
        "le Ultrasound Regions non corrispondono alle dimensioni dell'immagine (immagine ridimensionata dopo l'acquisizione?)",
        "les Ultrasound Regions ne correspondent pas à la taille de l'image (image redimensionnée après l'acquisition ?)",
        "die Ultrasound Regions passen nicht zur Bildgröße (Bild nach der Aufnahme skaliert?)",
        "las Ultrasound Regions no coinciden con el tamaño de la imagen (¿imagen redimensionada tras la adquisición?)"),
    "plain video files carry no Ultrasound Regions": (
        "i file video comuni non contengono Ultrasound Regions",
        "les fichiers vidéo ordinaires ne contiennent pas d'Ultrasound Regions",
        "normale Videodateien enthalten keine Ultrasound Regions",
        "los archivos de vídeo normales no contienen Ultrasound Regions"),
    "regions apply to the acquired plane only": (
        "le regioni valgono solo per il piano acquisito", "les régions ne valent que pour le plan acquis",
        "die Regionen gelten nur für die aufgenommene Ebene", "las regiones solo valen para el plano adquirido"),
    # ------------------------------------------------------------------ main window
    "Not a medical device — not for diagnostic use": (
        "Non è un dispositivo medico — non per uso diagnostico",
        "Pas un dispositif médical — pas pour un usage diagnostique",
        "Kein Medizinprodukt — nicht für diagnostische Zwecke",
        "No es un producto sanitario — no apto para uso diagnóstico"),
    "Main": ("Principale", "Principal", "Haupt", "Principal"),
    "Open files": ("Apri file", "Ouvrir des fichiers", "Dateien öffnen", "Abrir archivos"),
    "Open folder": ("Apri cartella", "Ouvrir un dossier", "Ordner öffnen", "Abrir carpeta"),
    "Export…": ("Esporta…", "Exporter…", "Exportieren…", "Exportar…"),
    "Save frame": ("Salva fotogramma", "Enregistrer l'image", "Bild speichern", "Guardar fotograma"),
    "Fit": ("Adatta", "Ajuster", "Einpassen", "Ajustar"),
    "Settings": ("Impostazioni", "Paramètres", "Einstellungen", "Ajustes"),
    "About": ("Informazioni", "À propos", "Über", "Acerca de"),
    "Series": ("Serie", "Séries", "Serien", "Series"),
    "Window": ("Finestra", "Fenêtre", "Fenster", "Ventana"),
    "Center": ("Centro", "Centre", "Zentrum", "Centro"),
    "Width": ("Ampiezza", "Largeur", "Breite", "Anchura"),
    "Invert": ("Inverti", "Inverser", "Invertieren", "Invertir"),
    "Wheel / ← →: frames · Shift+← → or PgUp/PgDn: ±10\nSpace: play/pause · J / K / L: back / pause / forward\nHome / End: first / last · Ctrl+wheel: zoom\nLeft drag: pan · Right drag: window · F: fit": (
        "Rotella / ← →: fotogrammi · Maiusc+← → o PagSu/PagGiù: ±10\nSpazio: play/pausa · J / K / L: indietro / pausa / avanti\nHome / Fine: primo / ultimo · Ctrl+rotella: zoom\nTrascina sinistro: sposta · Trascina destro: finestra · F: adatta",
        "Molette / ← → : images · Maj+← → ou PgPréc/PgSuiv : ±10\nEspace : lecture/pause · J / K / L : arrière / pause / avant\nDébut / Fin : première / dernière · Ctrl+molette : zoom\nGlisser gauche : déplacer · Glisser droit : fenêtre · F : ajuster",
        "Mausrad / ← →: Bilder · Umschalt+← → oder Bild↑/Bild↓: ±10\nLeertaste: Wiedergabe/Pause · J / K / L: zurück / Pause / vorwärts\nPos1 / Ende: erstes / letztes · Strg+Mausrad: Zoom\nLinks ziehen: verschieben · Rechts ziehen: Fenster · F: einpassen",
        "Rueda / ← →: fotogramas · Mayús+← → o RePág/AvPág: ±10\nEspacio: reproducir/pausa · J / K / L: atrás / pausa / adelante\nInicio / Fin: primero / último · Ctrl+rueda: zoom\nArrastrar izquierdo: mover · Arrastrar derecho: ventana · F: ajustar"),
    "Technical metadata (no patient data shown)": (
        "Metadati tecnici (nessun dato del paziente)", "Métadonnées techniques (aucune donnée patient)",
        "Technische Metadaten (keine Patientendaten)", "Metadatos técnicos (sin datos del paciente)"),
    "Display": ("Visualizzazione", "Affichage", "Anzeige", "Visualización"),
    "Reading files…": ("Lettura dei file…", "Lecture des fichiers…", "Dateien werden gelesen…", "Leyendo archivos…"),
    "Decoding video…": ("Decodifica del video…", "Décodage de la vidéo…", "Video wird dekodiert…", "Decodificando vídeo…"),
    "No supported images found.": (
        "Nessuna immagine supportata trovata.", "Aucune image prise en charge trouvée.",
        "Keine unterstützten Bilder gefunden.", "No se encontraron imágenes compatibles."),
    "{n} series loaded": ("{n} serie caricate", "{n} séries chargées", "{n} Serien geladen", "{n} series cargadas"),
    ", {n} unsupported file(s) ignored": (
        ", {n} file non supportati ignorati", ", {n} fichier(s) non pris en charge ignoré(s)",
        ", {n} nicht unterstützte Datei(en) ignoriert", ", {n} archivo(s) no compatible(s) ignorado(s)"),
    "{n} series may contain burned-in text that cannot be hidden automatically": (
        "{n} serie potrebbero contenere testo impresso non nascondibile automaticamente",
        "{n} série(s) peuvent contenir du texte incrusté impossible à masquer automatiquement",
        "{n} Serie(n) können eingebrannten Text enthalten, der nicht automatisch ausgeblendet werden kann",
        "{n} serie(s) pueden contener texto incrustado que no se puede ocultar automáticamente"),
    "{label}\n{kind} · {n} fr · {modality}": (
        "{label}\n{kind} · {n} fot. · {modality}", "{label}\n{kind} · {n} im. · {modality}",
        "{label}\n{kind} · {n} B. · {modality}", "{label}\n{kind} · {n} fot. · {modality}"),
    "hidden area": ("area nascosta", "zone masquée", "ausgeblendeter Bereich", "zona oculta"),
    "value {v}": ("valore {v}", "valeur {v}", "Wert {v}", "valor {v}"),
    "Saved {name}": ("Salvato {name}", "{name} enregistré", "{name} gespeichert", "{name} guardado"),
    "Choose at least one format.": (
        "Scegli almeno un formato.", "Choisissez au moins un format.",
        "Wählen Sie mindestens ein Format.", "Elija al menos un formato."),
    "Exported {n} file(s) to {path}": (
        "Esportati {n} file in {path}", "{n} fichier(s) exporté(s) vers {path}",
        "{n} Datei(en) nach {path} exportiert", "{n} archivo(s) exportado(s) a {path}"),
    "Exporting…": ("Esportazione…", "Exportation…", "Export läuft…", "Exportando…"),
    "About medconv": ("Informazioni su medconv", "À propos de medconv", "Über medconv", "Acerca de medconv"),
    "Viewer and converter for medical imaging files.": (
        "Visualizzatore e convertitore di immagini mediche.", "Visionneuse et convertisseur d'images médicales.",
        "Betrachter und Konverter für medizinische Bilddateien.", "Visor y conversor de imágenes médicas."),
    "Images may be resampled, windowed and compressed; they are for viewing, teaching and sharing only.": (
        "Le immagini possono essere ricampionate, finestrate e compresse: servono solo per visualizzare, insegnare e condividere.",
        "Les images peuvent être rééchantillonnées, fenêtrées et compressées ; elles servent uniquement à la visualisation, l'enseignement et le partage.",
        "Bilder können neu abgetastet, gefenstert und komprimiert werden; sie dienen nur zum Ansehen, Lehren und Teilen.",
        "Las imágenes pueden remuestrearse, ventanearse y comprimirse; sirven solo para ver, enseñar y compartir."),
    "Everything runs locally: no data leaves this computer.": (
        "Tutto avviene in locale: nessun dato lascia questo computer.",
        "Tout s'exécute localement : aucune donnée ne quitte cet ordinateur.",
        "Alles läuft lokal: Keine Daten verlassen diesen Computer.",
        "Todo se ejecuta localmente: ningún dato sale de este equipo."),
    "Exported files contain no DICOM metadata. With anonymization on (Settings), text burned into ultrasound images is blacked out when the file records its image regions.": (
        "I file esportati non contengono metadati DICOM. Con l'anonimizzazione attiva (Impostazioni), il testo impresso nelle ecografie viene oscurato quando il file registra le sue regioni d'immagine.",
        "Les fichiers exportés ne contiennent aucune métadonnée DICOM. Avec l'anonymisation activée (Paramètres), le texte incrusté dans les échographies est masqué lorsque le fichier enregistre ses régions d'image.",
        "Exportierte Dateien enthalten keine DICOM-Metadaten. Bei aktivierter Anonymisierung (Einstellungen) wird in Ultraschallbildern eingebrannter Text geschwärzt, wenn die Datei ihre Bildregionen angibt.",
        "Los archivos exportados no contienen metadatos DICOM. Con la anonimización activada (Ajustes), el texto incrustado en las ecografías se oculta cuando el archivo registra sus regiones de imagen."),
    "Open-source components and their licenses: see THIRD_PARTY_NOTICES.md.": (
        "Componenti open source e relative licenze: vedi THIRD_PARTY_NOTICES.md.",
        "Composants open source et leurs licences : voir THIRD_PARTY_NOTICES.md.",
        "Open-Source-Komponenten und ihre Lizenzen: siehe THIRD_PARTY_NOTICES.md.",
        "Componentes de código abierto y sus licencias: ver THIRD_PARTY_NOTICES.md."),
    # ------------------------------------------------------------------ settings dialog
    "Language": ("Lingua", "Langue", "Sprache", "Idioma"),
    "Anonymize exports (recommended)": (
        "Anonimizza gli export (consigliato)", "Anonymiser les exportations (recommandé)",
        "Exporte anonymisieren (empfohlen)", "Anonimizar las exportaciones (recomendado)"),
    "Exported images and videos never contain DICOM metadata. With this option, text burned into ultrasound images (name, date, hospital) is also blacked out, using the image regions recorded by the scanner. Files without usable regions are reported.": (
        "Immagini e video esportati non contengono mai metadati DICOM. Con questa opzione viene oscurato anche il testo impresso nelle ecografie (nome, data, ospedale), usando le regioni d'immagine registrate dall'ecografo. I file senza regioni utilizzabili vengono segnalati.",
        "Les images et vidéos exportées ne contiennent jamais de métadonnées DICOM. Avec cette option, le texte incrusté dans les échographies (nom, date, hôpital) est aussi masqué, grâce aux régions d'image enregistrées par l'échographe. Les fichiers sans régions utilisables sont signalés.",
        "Exportierte Bilder und Videos enthalten nie DICOM-Metadaten. Mit dieser Option wird auch der in Ultraschallbilder eingebrannte Text (Name, Datum, Klinik) geschwärzt, anhand der vom Gerät gespeicherten Bildregionen. Dateien ohne verwendbare Regionen werden gemeldet.",
        "Las imágenes y vídeos exportados nunca contienen metadatos DICOM. Con esta opción también se oculta el texto incrustado en las ecografías (nombre, fecha, hospital), usando las regiones de imagen registradas por el ecógrafo. Se avisa de los archivos sin regiones utilizables."),
    "Show burned-in text in the viewer": (
        "Mostra il testo impresso nel visualizzatore", "Afficher le texte incrusté dans la visionneuse",
        "Eingebrannten Text im Betrachter anzeigen", "Mostrar el texto incrustado en el visor"),
    "Only affects what you see on screen; exports follow the option above.": (
        "Riguarda solo ciò che vedi a schermo; gli export seguono l'opzione sopra.",
        "Ne concerne que l'affichage à l'écran ; les exportations suivent l'option ci-dessus.",
        "Betrifft nur die Bildschirmanzeige; Exporte folgen der Option oben.",
        "Solo afecta a lo que ve en pantalla; las exportaciones siguen la opción de arriba."),
    # ------------------------------------------------------------------ export dialog
    "Export": ("Esporta", "Exporter", "Exportieren", "Exportar"),
    "Current series (current plane, window and inversion)": (
        "Serie corrente (piano, finestra e inversione attuali)", "Série actuelle (plan, fenêtre et inversion actuels)",
        "Aktuelle Serie (aktuelle Ebene, Fenster und Invertierung)", "Serie actual (plano, ventana e inversión actuales)"),
    "All {n} loaded series (each with its stored window)": (
        "Tutte le {n} serie caricate (ognuna con la sua finestra memorizzata)",
        "Les {n} séries chargées (chacune avec sa fenêtre enregistrée)",
        "Alle {n} geladenen Serien (jeweils mit gespeichertem Fenster)",
        "Las {n} series cargadas (cada una con su ventana almacenada)"),
    "What": ("Cosa", "Quoi", "Was", "Qué"),
    "Auto": ("Auto", "Auto", "Auto", "Auto"),
    "PNG for single images, MP4 for cine/video, both for volumes": (
        "PNG per le immagini singole, MP4 per cine/video, entrambi per i volumi",
        "PNG pour les images seules, MP4 pour ciné/vidéo, les deux pour les volumes",
        "PNG für Einzelbilder, MP4 für Cine/Video, beides für Volumen",
        "PNG para imágenes sueltas, MP4 para cine/vídeo, ambos para volúmenes"),
    "Formats": ("Formati", "Formats", "Formate", "Formatos"),
    "Output folder": ("Cartella di destinazione", "Dossier de sortie", "Zielordner", "Carpeta de destino"),
    "Scale": ("Scala", "Échelle", "Skalierung", "Escala"),
    "from file": ("dal file", "du fichier", "aus Datei", "del archivo"),
    "Video FPS": ("FPS video", "IPS vidéo", "Video-FPS", "FPS de vídeo"),
    "Correct non-square pixels": (
        "Correggi i pixel non quadrati", "Corriger les pixels non carrés",
        "Nicht quadratische Pixel korrigieren", "Corregir píxeles no cuadrados"),
    "8-bit — windowed, for viewing and sharing": (
        "8 bit — con finestra, per visualizzare e condividere", "8 bits — fenêtré, pour visualiser et partager",
        "8 Bit — gefenstert, zum Ansehen und Teilen", "8 bits — con ventana, para ver y compartir"),
    "16-bit — windowed, smooth gradients (PNG/TIFF, 10-bit MP4)": (
        "16 bit — con finestra, sfumature continue (PNG/TIFF, MP4 a 10 bit)",
        "16 bits — fenêtré, dégradés lisses (PNG/TIFF, MP4 10 bits)",
        "16 Bit — gefenstert, glatte Verläufe (PNG/TIFF, 10-Bit-MP4)",
        "16 bits — con ventana, degradados suaves (PNG/TIFF, MP4 de 10 bits)"),
    "16-bit full range — original values, lossless (PNG/TIFF/MKV)": (
        "16 bit intervallo completo — valori originali, senza perdita (PNG/TIFF/MKV)",
        "16 bits plage complète — valeurs d'origine, sans perte (PNG/TIFF/MKV)",
        "16 Bit voller Bereich — Originalwerte, verlustfrei (PNG/TIFF/MKV)",
        "16 bits rango completo — valores originales, sin pérdida (PNG/TIFF/MKV)"),
    "32-bit float TIFF — exact original values": (
        "TIFF float a 32 bit — valori originali esatti", "TIFF flottant 32 bits — valeurs d'origine exactes",
        "32-Bit-Float-TIFF — exakte Originalwerte", "TIFF float de 32 bits — valores originales exactos"),
    "CT/MR store 12–16 bits per pixel; 8-bit output keeps only the window you see.\nAbove 8 bits a .json file next to the images explains how to get the original values (e.g. HU) back.": (
        "TC/RM memorizzano 12–16 bit per pixel; l'export a 8 bit conserva solo la finestra che vedi.\nSopra gli 8 bit, un file .json accanto alle immagini spiega come risalire ai valori originali (es. HU).",
        "Le scanner et l'IRM stockent 12 à 16 bits par pixel ; la sortie 8 bits ne garde que la fenêtre affichée.\nAu-delà de 8 bits, un fichier .json à côté des images explique comment retrouver les valeurs d'origine (ex. UH).",
        "CT/MRT speichern 12–16 Bit pro Pixel; 8-Bit-Ausgabe behält nur das sichtbare Fenster.\nÜber 8 Bit erklärt eine .json-Datei neben den Bildern, wie man die Originalwerte (z. B. HU) zurückerhält.",
        "TC/RM almacenan 12–16 bits por píxel; la salida de 8 bits solo conserva la ventana visible.\nPor encima de 8 bits, un archivo .json junto a las imágenes explica cómo recuperar los valores originales (p. ej. UH)."),
    "Bit depth": ("Profondità di bit", "Profondeur de bits", "Bittiefe", "Profundidad de bits"),
    "Automatic": ("Automatico", "Automatique", "Automatisch", "Automático"),
    "H.264 8-bit MP4 — plays everywhere": (
        "MP4 H.264 a 8 bit — si apre ovunque", "MP4 H.264 8 bits — lisible partout",
        "H.264-8-Bit-MP4 — läuft überall", "MP4 H.264 de 8 bits — se reproduce en todas partes"),
    "H.265 10-bit MP4 — 1024 grey levels": (
        "MP4 H.265 a 10 bit — 1024 livelli di grigio", "MP4 H.265 10 bits — 1024 niveaux de gris",
        "H.265-10-Bit-MP4 — 1024 Graustufen", "MP4 H.265 de 10 bits — 1024 niveles de gris"),
    "FFV1 lossless MKV — 16-bit, exact": (
        "MKV FFV1 senza perdita — 16 bit, esatto", "MKV FFV1 sans perte — 16 bits, exact",
        "FFV1 verlustfrei MKV — 16 Bit, exakt", "MKV FFV1 sin pérdida — 16 bits, exacto"),
    "Video codec": ("Codec video", "Codec vidéo", "Video-Codec", "Códec de vídeo"),
    "Anonymize: hide burned-in text in ultrasound images": (
        "Anonimizza: nascondi il testo impresso nelle ecografie",
        "Anonymiser : masquer le texte incrusté dans les échographies",
        "Anonymisieren: eingebrannten Text in Ultraschallbildern ausblenden",
        "Anonimizar: ocultar el texto incrustado en las ecografías"),
    "Exported files carry no DICOM metadata. Burned-in text can only be removed from ultrasound images that record their image regions; check other images by eye.": (
        "I file esportati non contengono metadati DICOM. Il testo impresso si può rimuovere solo dalle ecografie che registrano le loro regioni d'immagine; controlla a occhio le altre immagini.",
        "Les fichiers exportés ne contiennent aucune métadonnée DICOM. Le texte incrusté ne peut être retiré que des échographies qui enregistrent leurs régions d'image ; vérifiez les autres images à l'œil.",
        "Exportierte Dateien enthalten keine DICOM-Metadaten. Eingebrannter Text lässt sich nur aus Ultraschallbildern entfernen, die ihre Bildregionen angeben; andere Bilder bitte selbst prüfen.",
        "Los archivos exportados no contienen metadatos DICOM. El texto incrustado solo se puede quitar de las ecografías que registran sus regiones de imagen; revise las demás imágenes a simple vista."),
    # ------------------------------------------------------------------ transport bar
    "First frame (Home)": ("Primo fotogramma (Home)", "Première image (Début)", "Erstes Bild (Pos1)", "Primer fotograma (Inicio)"),
    "Previous frame (←), hold to repeat": (
        "Fotogramma precedente (←), tieni premuto per ripetere", "Image précédente (←), maintenir pour répéter",
        "Vorheriges Bild (←), gedrückt halten zum Wiederholen", "Fotograma anterior (←), mantener para repetir"),
    "Play backwards (J)": ("Riproduci all'indietro (J)", "Lecture arrière (J)", "Rückwärts abspielen (J)", "Reproducir hacia atrás (J)"),
    "Play / pause (Space, L / K)": (
        "Riproduci / pausa (Spazio, L / K)", "Lecture / pause (Espace, L / K)",
        "Wiedergabe / Pause (Leertaste, L / K)", "Reproducir / pausa (Espacio, L / K)"),
    "Stop and rewind to the first frame": (
        "Ferma e riavvolgi al primo fotogramma", "Arrêter et revenir à la première image",
        "Stoppen und zum ersten Bild zurückspulen", "Detener y volver al primer fotograma"),
    "Next frame (→), hold to repeat": (
        "Fotogramma successivo (→), tieni premuto per ripetere", "Image suivante (→), maintenir pour répéter",
        "Nächstes Bild (→), gedrückt halten zum Wiederholen", "Fotograma siguiente (→), mantener para repetir"),
    "Last frame (End)": ("Ultimo fotogramma (Fine)", "Dernière image (Fin)", "Letztes Bild (Ende)", "Último fotograma (Fin)"),
    "Loop": ("Ripeti", "Boucle", "Schleife", "Bucle"),
    "Playback speed": ("Velocità di riproduzione", "Vitesse de lecture", "Wiedergabegeschwindigkeit", "Velocidad de reproducción"),
    "Frame rate (from the file when known)": (
        "Fotogrammi al secondo (dal file, se noti)", "Images par seconde (du fichier si connue)",
        "Bildrate (aus der Datei, falls bekannt)", "Fotogramas por segundo (del archivo si se conoce)"),
    # ------------------------------------------------------------------ CLI
    "Medical imaging viewer and converter.": (
        "Visualizzatore e convertitore di immagini mediche.", "Visionneuse et convertisseur d'images médicales.",
        "Betrachter und Konverter für medizinische Bilder.", "Visor y conversor de imágenes médicas."),
    "interface language (default: English, or MEDCONV_LANG)": (
        "lingua dell'interfaccia (predefinita: inglese, o MEDCONV_LANG)",
        "langue de l'interface (par défaut : anglais, ou MEDCONV_LANG)",
        "Sprache der Oberfläche (Standard: Englisch, oder MEDCONV_LANG)",
        "idioma de la interfaz (predeterminado: inglés, o MEDCONV_LANG)"),
    "files or folders": ("file o cartelle", "fichiers ou dossiers", "Dateien oder Ordner", "archivos o carpetas"),
    "do not descend into subfolders": (
        "non entrare nelle sottocartelle", "ne pas parcourir les sous-dossiers",
        "Unterordner nicht durchsuchen", "no recorrer las subcarpetas"),
    "list series found in the inputs": (
        "elenca le serie trovate", "lister les séries trouvées", "gefundene Serien auflisten", "listar las series encontradas"),
    "convert to PNG/JPEG/TIFF/MP4/MKV/GIF": (
        "converti in PNG/JPEG/TIFF/MP4/MKV/GIF", "convertir en PNG/JPEG/TIFF/MP4/MKV/GIF",
        "in PNG/JPEG/TIFF/MP4/MKV/GIF umwandeln", "convertir a PNG/JPEG/TIFF/MP4/MKV/GIF"),
    "output folder": ("cartella di destinazione", "dossier de sortie", "Zielordner", "carpeta de destino"),
    "output format, repeatable (default: auto)": (
        "formato di uscita, ripetibile (predefinito: auto)", "format de sortie, répétable (par défaut : auto)",
        "Ausgabeformat, wiederholbar (Standard: auto)", "formato de salida, repetible (predeterminado: auto)"),
    "dicom (default), auto, full, a CT preset ({presets}) or C,W": (
        "dicom (predefinito), auto, full, un preset TC ({presets}) o C,W",
        "dicom (par défaut), auto, full, un préréglage scanner ({presets}) ou C,W",
        "dicom (Standard), auto, full, eine CT-Voreinstellung ({presets}) oder C,W",
        "dicom (predeterminado), auto, full, un preajuste de TC ({presets}) o C,W"),
    "force inverted grayscale": (
        "forza la scala di grigi invertita", "forcer les niveaux de gris inversés",
        "invertierte Graustufen erzwingen", "forzar la escala de grises invertida"),
    "ignore MONOCHROME1 inversion": (
        "ignora l'inversione MONOCHROME1", "ignorer l'inversion MONOCHROME1",
        "MONOCHROME1-Invertierung ignorieren", "ignorar la inversión MONOCHROME1"),
    "resize factor (e.g. 4 for small NM images)": (
        "fattore di ridimensionamento (es. 4 per piccole immagini di medicina nucleare)",
        "facteur de redimensionnement (ex. 4 pour les petites images de médecine nucléaire)",
        "Skalierungsfaktor (z. B. 4 für kleine nuklearmedizinische Bilder)",
        "factor de escala (p. ej. 4 para imágenes pequeñas de medicina nuclear)"),
    "override frame rate for video output": (
        "imposta la frequenza dei fotogrammi del video", "forcer la fréquence d'images de la vidéo",
        "Bildrate der Videoausgabe überschreiben", "forzar la velocidad de fotogramas del vídeo"),
    "8: windowed 8-bit (default) · 16: windowed, 65536 levels · full: original values, lossless 16-bit + JSON mapping · float: 32-bit float TIFF": (
        "8: 8 bit con finestra (predefinito) · 16: con finestra, 65536 livelli · full: valori originali, 16 bit senza perdita + mappa JSON · float: TIFF float a 32 bit",
        "8 : 8 bits fenêtré (par défaut) · 16 : fenêtré, 65536 niveaux · full : valeurs d'origine, 16 bits sans perte + correspondance JSON · float : TIFF flottant 32 bits",
        "8: 8 Bit gefenstert (Standard) · 16: gefenstert, 65536 Stufen · full: Originalwerte, 16 Bit verlustfrei + JSON-Zuordnung · float: 32-Bit-Float-TIFF",
        "8: 8 bits con ventana (predeterminado) · 16: con ventana, 65536 niveles · full: valores originales, 16 bits sin pérdida + mapa JSON · float: TIFF float de 32 bits"),
    "auto (default: h264 for 8-bit, h265 10-bit for depth 16, ffv1 for full) · h264 · h265 (10-bit MP4) · ffv1 (lossless MKV)": (
        "auto (predefinito: h264 per 8 bit, h265 a 10 bit per profondità 16, ffv1 per full) · h264 · h265 (MP4 a 10 bit) · ffv1 (MKV senza perdita)",
        "auto (par défaut : h264 en 8 bits, h265 10 bits en profondeur 16, ffv1 en full) · h264 · h265 (MP4 10 bits) · ffv1 (MKV sans perte)",
        "auto (Standard: h264 für 8 Bit, h265 10 Bit für Tiefe 16, ffv1 für full) · h264 · h265 (10-Bit-MP4) · ffv1 (verlustfreies MKV)",
        "auto (predeterminado: h264 para 8 bits, h265 de 10 bits para profundidad 16, ffv1 para full) · h264 · h265 (MP4 de 10 bits) · ffv1 (MKV sin pérdida)"),
    "do not correct non-square pixels": (
        "non correggere i pixel non quadrati", "ne pas corriger les pixels non carrés",
        "nicht quadratische Pixel nicht korrigieren", "no corregir los píxeles no cuadrados"),
    "reformat volumes (repeatable): acquired (default), axial, coronal, sagittal": (
        "ricostruisci i volumi (ripetibile): acquired (predefinito), axial, coronal, sagittal",
        "reformater les volumes (répétable) : acquired (par défaut), axial, coronal, sagittal",
        "Volumen umformatieren (wiederholbar): acquired (Standard), axial, coronal, sagittal",
        "reformatear volúmenes (repetible): acquired (predeterminado), axial, coronal, sagittal"),
    "keep burned-in text in ultrasound images (default: masked)": (
        "mantieni il testo impresso nelle ecografie (predefinito: oscurato)",
        "conserver le texte incrusté dans les échographies (par défaut : masqué)",
        "eingebrannten Text in Ultraschallbildern behalten (Standard: geschwärzt)",
        "conservar el texto incrustado en las ecografías (predeterminado: oculto)"),
    "list skipped files": ("elenca i file saltati", "lister les fichiers ignorés", "übersprungene Dateien auflisten", "listar los archivos omitidos"),
    "open the desktop player (needs: pip install medconv[gui])": (
        "apri il player desktop (richiede: pip install medconv[gui])",
        "ouvrir le lecteur de bureau (nécessite : pip install medconv[gui])",
        "Desktop-Player öffnen (benötigt: pip install medconv[gui])",
        "abrir el reproductor de escritorio (requiere: pip install medconv[gui])"),
    "files or folders to open": ("file o cartelle da aprire", "fichiers ou dossiers à ouvrir", "zu öffnende Dateien oder Ordner", "archivos o carpetas que abrir"),
    "write de-identified DICOM copies": (
        "scrivi copie DICOM anonimizzate", "écrire des copies DICOM anonymisées",
        "anonymisierte DICOM-Kopien schreiben", "escribir copias DICOM anonimizadas"),
    "secret used to remap UIDs; reuse it to keep UIDs consistent across runs (default: random per run, or MEDCONV_SALT)": (
        "segreto per rimappare gli UID; riusalo per mantenere gli UID coerenti tra esecuzioni (predefinito: casuale a ogni esecuzione, o MEDCONV_SALT)",
        "secret utilisé pour remapper les UID ; réutilisez-le pour garder des UID cohérents entre exécutions (par défaut : aléatoire à chaque exécution, ou MEDCONV_SALT)",
        "Geheimnis zum Umschlüsseln der UIDs; wiederverwenden, um UIDs über Läufe hinweg konsistent zu halten (Standard: zufällig pro Lauf, oder MEDCONV_SALT)",
        "secreto para reasignar los UID; reutilícelo para mantener los UID coherentes entre ejecuciones (predeterminado: aleatorio en cada ejecución, o MEDCONV_SALT)"),
    "do not remove burned-in text from ultrasound pixel data": (
        "non rimuovere il testo impresso dai pixel delle ecografie",
        "ne pas retirer le texte incrusté des pixels des échographies",
        "eingebrannten Text nicht aus den Ultraschall-Pixeldaten entfernen",
        "no quitar el texto incrustado de los píxeles de las ecografías"),
    "warning: {message}": ("avviso: {message}", "avertissement : {message}", "Warnung: {message}", "aviso: {message}"),
    "note: {message}": ("nota: {message}", "remarque : {message}", "Hinweis: {message}", "nota: {message}"),
    "error: {label}: {message}": ("errore: {label}: {message}", "erreur : {label} : {message}", "Fehler: {label}: {message}", "error: {label}: {message}"),
    "modality": ("modalità", "modalité", "Modalität", "modalidad"),
    "syntax": ("sintassi", "syntaxe", "Syntax", "sintaxis"),
    "size": ("dimensione", "taille", "Größe", "tamaño"),
    "spacing mm": ("spaziatura mm", "espacement mm", "Abstand mm", "espaciado mm"),
    "fps": ("fps", "ips", "fps", "fps"),
    "window": ("finestra", "fenêtre", "Fenster", "ventana"),
    "pixel aspect": ("proporzione pixel", "rapport pixel", "Pixelverhältnis", "proporción píxel"),
    "description": ("descrizione", "description", "Beschreibung", "descripción"),
    "files": ("file", "fichiers", "Dateien", "archivos"),
    "burned-in": ("testo impresso", "texte incrusté", "eingebrannt", "texto incrustado"),
    "{w}x{h}, {n} frame(s)": ("{w}x{h}, {n} fotogrammi", "{w}x{h}, {n} image(s)", "{w}x{h}, {n} Bild(er)", "{w}x{h}, {n} fotograma(s)"),
    "slice {s:g}, row {r:g}, col {c:g}": (
        "fetta {s:g}, riga {r:g}, colonna {c:g}", "coupe {s:g}, ligne {r:g}, colonne {c:g}",
        "Schicht {s:g}, Zeile {r:g}, Spalte {c:g}", "corte {s:g}, fila {r:g}, columna {c:g}"),
    "removable (ultrasound regions found)": (
        "rimovibile (regioni ecografiche trovate)", "amovible (régions échographiques trouvées)",
        "entfernbar (Ultraschallregionen gefunden)", "eliminable (regiones ecográficas encontradas)"),
    "may be present, cannot be removed automatically ({reason})": (
        "potrebbe essere presente, non rimovibile automaticamente ({reason})",
        "peut être présent, impossible à retirer automatiquement ({reason})",
        "möglicherweise vorhanden, nicht automatisch entfernbar ({reason})",
        "puede estar presente, no se puede quitar automáticamente ({reason})"),
    "{n} file(s) not recognised as supported medical images": (
        "{n} file non riconosciuti come immagini mediche supportate",
        "{n} fichier(s) non reconnu(s) comme images médicales prises en charge",
        "{n} Datei(en) nicht als unterstützte medizinische Bilder erkannt",
        "{n} archivo(s) no reconocido(s) como imágenes médicas compatibles"),
    "no image series found": (
        "nessuna serie di immagini trovata", "aucune série d'images trouvée",
        "keine Bildserien gefunden", "no se encontraron series de imágenes"),
    "unknown window '{name}'": ("finestra sconosciuta '{name}'", "fenêtre inconnue « {name} »", "unbekanntes Fenster '{name}'", "ventana desconocida '{name}'"),
    "warning: {label}: preset '{preset}' is meant for CT (HU), modality is {modality}": (
        "avviso: {label}: il preset '{preset}' è pensato per la TC (HU), la modalità è {modality}",
        "avertissement : {label} : le préréglage « {preset} » est prévu pour le scanner (UH), la modalité est {modality}",
        "Warnung: {label}: die Voreinstellung '{preset}' ist für CT (HU) gedacht, die Modalität ist {modality}",
        "aviso: {label}: el preajuste '{preset}' es para TC (UH), la modalidad es {modality}"),
    ", burned-in text masked": (", testo impresso oscurato", ", texte incrusté masqué", ", eingebrannter Text geschwärzt", ", texto incrustado ocultado"),
    "{label} [{kind}, {n} frame(s)] -> {files} file(s) ({summary})": (
        "{label} [{kind}, {n} fotogrammi] -> {files} file ({summary})",
        "{label} [{kind}, {n} image(s)] -> {files} fichier(s) ({summary})",
        "{label} [{kind}, {n} Bild(er)] -> {files} Datei(en) ({summary})",
        "{label} [{kind}, {n} fotograma(s)] -> {files} archivo(s) ({summary})"),
    "note: {n} series may contain burned-in text (patient data in the pixels); check before sharing": (
        "nota: {n} serie potrebbero contenere testo impresso (dati del paziente nei pixel); controlla prima di condividere",
        "remarque : {n} série(s) peuvent contenir du texte incrusté (données patient dans les pixels) ; vérifiez avant de partager",
        "Hinweis: {n} Serie(n) können eingebrannten Text enthalten (Patientendaten in den Pixeln); vor dem Teilen prüfen",
        "nota: {n} serie(s) pueden contener texto incrustado (datos del paciente en los píxeles); revise antes de compartir"),
    "skipped (unsupported): {path}": ("saltato (non supportato): {path}", "ignoré (non pris en charge) : {path}", "übersprungen (nicht unterstützt): {path}", "omitido (no compatible): {path}"),
    "the player needs PySide6: pip install 'medconv[gui]' ({error})": (
        "il player richiede PySide6: pip install 'medconv[gui]' ({error})",
        "le lecteur nécessite PySide6 : pip install 'medconv[gui]' ({error})",
        "der Player benötigt PySide6: pip install 'medconv[gui]' ({error})",
        "el reproductor necesita PySide6: pip install 'medconv[gui]' ({error})"),
    "no DICOM files found": ("nessun file DICOM trovato", "aucun fichier DICOM trouvé", "keine DICOM-Dateien gefunden", "no se encontraron archivos DICOM"),
    "{n} file(s) written to {path}": ("{n} file scritti in {path}", "{n} fichier(s) écrit(s) dans {path}", "{n} Datei(en) nach {path} geschrieben", "{n} archivo(s) escrito(s) en {path}"),
    "{n} ultrasound file(s): burned-in text removed from the pixels": (
        "{n} file ecografici: testo impresso rimosso dai pixel",
        "{n} fichier(s) d'échographie : texte incrusté retiré des pixels",
        "{n} Ultraschalldatei(en): eingebrannter Text aus den Pixeln entfernt",
        "{n} archivo(s) de ecografía: texto incrustado eliminado de los píxeles"),
    "note: {n} file(s) may still contain burned-in text (no usable ultrasound regions); check them before sharing": (
        "nota: {n} file potrebbero contenere ancora testo impresso (nessuna regione ecografica utilizzabile); controllali prima di condividere",
        "remarque : {n} fichier(s) peuvent encore contenir du texte incrusté (pas de régions échographiques utilisables) ; vérifiez-les avant de partager",
        "Hinweis: {n} Datei(en) können noch eingebrannten Text enthalten (keine verwendbaren Ultraschallregionen); vor dem Teilen prüfen",
        "nota: {n} archivo(s) pueden contener aún texto incrustado (sin regiones ecográficas utilizables); revíselos antes de compartir"),
    # ------------------------------------------------------------------ loading / series tree
    "Looking for files": ("Ricerca dei file", "Recherche des fichiers", "Dateien werden gesucht", "Buscando archivos"),
    "Identifying files": ("Riconoscimento dei file", "Identification des fichiers", "Dateien werden erkannt", "Identificando archivos"),
    "Reading headers": ("Lettura delle intestazioni", "Lecture des en-têtes", "Header werden gelesen", "Leyendo cabeceras"),
    "Loading images": ("Caricamento delle immagini", "Chargement des images", "Bilder werden geladen", "Cargando imágenes"),
    "Preparing previews": ("Preparazione delle anteprime", "Préparation des aperçus", "Vorschauen werden erstellt", "Preparando vistas previas"),
    "Study {n}": ("Studio {n}", "Étude {n}", "Studie {n}", "Estudio {n}"),
    "Other files": ("Altri file", "Autres fichiers", "Andere Dateien", "Otros archivos"),
    "({n} series)": ("({n} serie)", "({n} séries)", "({n} Serien)", "({n} series)"),
    "check that every component of this installation works": (
        "verifica che ogni componente di questa installazione funzioni",
        "vérifier que chaque composant de cette installation fonctionne",
        "prüfen, ob jede Komponente dieser Installation funktioniert",
        "comprobar que cada componente de esta instalación funciona"),
    "also test the desktop player": (
        "verifica anche il player desktop", "tester aussi le lecteur de bureau",
        "auch den Desktop-Player testen", "probar también el reproductor de escritorio"),
    # ------------------------------------------------------------------ export messages
    "{label}: colour/video data is 8-bit; exported at depth 8": (
        "{label}: i dati a colori/video sono a 8 bit; esportati a profondità 8",
        "{label} : les données couleur/vidéo sont en 8 bits ; exportées en profondeur 8",
        "{label}: Farb-/Videodaten sind 8 Bit; mit Tiefe 8 exportiert",
        "{label}: los datos de color/vídeo son de 8 bits; exportados con profundidad 8"),
    "{formats} can only hold 8 bits; use PNG/TIFF (images) or MP4 with h265 / MKV (video) for depth {depth}": (
        "{formats} supporta solo 8 bit; usa PNG/TIFF (immagini) o MP4 con h265 / MKV (video) per la profondità {depth}",
        "{formats} ne gère que 8 bits ; utilisez PNG/TIFF (images) ou MP4 avec h265 / MKV (vidéo) pour la profondeur {depth}",
        "{formats} kann nur 8 Bit speichern; für Tiefe {depth} PNG/TIFF (Bilder) oder MP4 mit h265 / MKV (Video) verwenden",
        "{formats} solo admite 8 bits; use PNG/TIFF (imágenes) o MP4 con h265 / MKV (vídeo) para la profundidad {depth}"),
    "depth 'float' is only available as TIFF": (
        "la profondità 'float' è disponibile solo in TIFF", "la profondeur « float » n'existe qu'en TIFF",
        "die Tiefe 'float' gibt es nur als TIFF", "la profundidad 'float' solo está disponible en TIFF"),
    "MKV output uses the lossless ffv1 codec; choose --video-codec ffv1 or auto": (
        "l'uscita MKV usa il codec senza perdita ffv1; scegli --video-codec ffv1 o auto",
        "la sortie MKV utilise le codec sans perte ffv1 ; choisissez --video-codec ffv1 ou auto",
        "MKV-Ausgabe nutzt den verlustfreien Codec ffv1; --video-codec ffv1 oder auto wählen",
        "la salida MKV usa el códec sin pérdida ffv1; elija --video-codec ffv1 o auto"),
    "ffv1 is stored in MKV; use format 'mkv' instead of 'mp4'": (
        "ffv1 si salva in MKV; usa il formato 'mkv' invece di 'mp4'",
        "ffv1 est stocké en MKV ; utilisez le format « mkv » au lieu de « mp4 »",
        "ffv1 wird in MKV gespeichert; Format 'mkv' statt 'mp4' verwenden",
        "ffv1 se guarda en MKV; use el formato 'mkv' en lugar de 'mp4'"),
    "H.264 is 8-bit; use --video-codec h265 (10-bit) or ffv1/mkv (lossless 16-bit)": (
        "H.264 è a 8 bit; usa --video-codec h265 (10 bit) o ffv1/mkv (16 bit senza perdita)",
        "H.264 est en 8 bits ; utilisez --video-codec h265 (10 bits) ou ffv1/mkv (16 bits sans perte)",
        "H.264 hat 8 Bit; --video-codec h265 (10 Bit) oder ffv1/mkv (16 Bit verlustfrei) verwenden",
        "H.264 es de 8 bits; use --video-codec h265 (10 bits) o ffv1/mkv (16 bits sin pérdida)"),
    "{label}: MP4 (HEVC 10-bit) is lossy; use MKV for lossless video": (
        "{label}: MP4 (HEVC 10 bit) è con perdita; usa MKV per un video senza perdita",
        "{label} : MP4 (HEVC 10 bits) est avec perte ; utilisez MKV pour une vidéo sans perte",
        "{label}: MP4 (HEVC 10 Bit) ist verlustbehaftet; für verlustfreies Video MKV verwenden",
        "{label}: MP4 (HEVC 10 bits) tiene pérdida; use MKV para vídeo sin pérdida"),
    "{label}: burned-in text could not be removed automatically ({reason}); check the images before sharing": (
        "{label}: impossibile rimuovere automaticamente il testo impresso ({reason}); controlla le immagini prima di condividerle",
        "{label} : le texte incrusté n'a pas pu être retiré automatiquement ({reason}) ; vérifiez les images avant de les partager",
        "{label}: eingebrannter Text konnte nicht automatisch entfernt werden ({reason}); Bilder vor dem Teilen prüfen",
        "{label}: no se pudo quitar automáticamente el texto incrustado ({reason}); revise las imágenes antes de compartirlas"),
    "{label}: depth {depth} keeps original pixels (no resize); spacing is in the JSON sidecar": (
        "{label}: la profondità {depth} mantiene i pixel originali (nessun ridimensionamento); la spaziatura è nel file JSON",
        "{label} : la profondeur {depth} conserve les pixels d'origine (sans redimensionnement) ; l'espacement est dans le fichier JSON",
        "{label}: Tiefe {depth} behält die Originalpixel (keine Skalierung); der Abstand steht in der JSON-Datei",
        "{label}: la profundidad {depth} conserva los píxeles originales (sin redimensionar); el espaciado está en el archivo JSON"),
}

CODES = ("it", "fr", "de", "es")

if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "src" / "medconv" / "locales"
    out.mkdir(parents=True, exist_ok=True)
    for i, code in enumerate(CODES):
        data = {k: v[i] for k, v in sorted(T.items())}
        (out / f"{code}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(T)} strings x {len(CODES)} languages to {out}")
