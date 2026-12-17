"""Konkordanz Transkribus-Seite <-> lokale Bilddatei.

Die Transkribus-Exporte (exports/<docId>/page/*.xml) nennen die Bilder meist
nur <docId>_<Seite>.jpeg. Zugeordnet wird daher über
  - Dokumenttitel == lokaler Ordnername (Umlaute vereinheitlicht) und
  - die Reihenfolge der Seiten bzw. der sortierten Dateinamen.
Jede Zuordnung wird über Breite/Höhe aus der PAGE-XML geprüft. Weicht die
Reihenfolge ab, wird über die Abfolge der Bildmaße ausgerichtet.

Aufruf: python make_image_concordance.py [Bildordner] [Ausgabe.csv]
Bricht ab, wenn eine Seite nicht eindeutig zugeordnet werden kann.
"""

import csv
import difflib
import glob
import os
import re
import sys
import unicodedata

from lxml import etree
from PIL import Image

SRC = sys.argv[1] if len(sys.argv) > 1 else "Zeitungsausschnittsammlung"
OUT = sys.argv[2] if len(sys.argv) > 2 else "image_concordance.csv"

# Bilder, die in Transkribus in einem Dokument stecken, lokal aber in einem
# anderen Ordner liegen (der Mikrofilm wurde später aufgeteilt).
EXTRA_FOLDERS = {
    "223979": ["B_15_Sylvesternacht"],  # B_14_Der-Schleier-der-Beatrice
}


def nfc(s):
    return unicodedata.normalize("NFC", s)


def norm(s):
    s = nfc(s)
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s.lower()


def image_size(path, cache={}):
    if path not in cache:
        with Image.open(path) as im:
            cache[path] = im.size
    return cache[path]


def align(expected, files):
    """Ordnet jeder erwarteten Größe (Transkribus-Seite) eine Datei zu."""
    sizes = [image_size(f) for f in files]
    result = [None] * len(expected)
    used = set()
    sm = difflib.SequenceMatcher(None, expected, sizes, autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            result[blk.a + k] = files[blk.b + k]
            used.add(blk.b + k)
    # Rest: übrig gebliebene Seiten und Dateien in Reihenfolge, Maße müssen passen
    rest = [j for j in range(len(files)) if j not in used]
    for i in range(len(expected)):
        if result[i] is None:
            for j in rest:
                if sizes[j] == expected[i]:
                    result[i] = files[j]
                    rest.remove(j)
                    break
    return result


folders = {}
for d in glob.glob(os.path.join(SRC, "*", "*", "")):
    folders[norm(os.path.basename(d.rstrip("/")))] = d

rows = []
errors = []
for meta in sorted(glob.glob("exports/*/metadata.xml")):
    tree = etree.parse(meta)
    doc_id = tree.findtext(".//docId")
    title = tree.findtext(".//title")
    folder = folders.get(norm(title))
    if not folder:
        errors.append(f"{doc_id} {title}: kein lokaler Ordner")
        continue
    pages = sorted(glob.glob(os.path.join(os.path.dirname(meta), "page", "*.xml")))
    expected = []
    for p in pages:
        pg = etree.parse(p).find(".//{*}Page")
        expected.append((int(pg.get("imageWidth")), int(pg.get("imageHeight"))))
    files = sorted(glob.glob(os.path.join(folder, "**", "*.jpeg"), recursive=True), key=lambda p: nfc(os.path.basename(p)))
    if doc_id in EXTRA_FOLDERS:
        for extra in EXTRA_FOLDERS[doc_id]:
            files += glob.glob(os.path.join(folders[norm(extra)], "*.jpeg"))
        # nach der laufenden Filmnummer am Ende des Dateinamens zusammenführen
        files.sort(key=lambda p: int(re.search(r"(\d+)\.jpeg$", p).group(1)))

    straight = len(files) >= len(expected) and all(image_size(f) == e for f, e in zip(files, expected))
    matched = files[: len(expected)] if straight else align(expected, files)
    for p, e, f in zip(pages, expected, matched):
        page_id = os.path.basename(p)[:-4]
        if f is None or image_size(f) != e:
            errors.append(f"{doc_id} {title} {page_id}: keine passende Datei")
            continue
        rows.append([doc_id, title, page_id, nfc(os.path.relpath(f, SRC)), e[0], e[1], "order" if straight else "size-alignment"])

if errors:
    print("\n".join(errors))
    sys.exit(f"{len(errors)} Fehler, keine Konkordanz geschrieben")

with open(OUT, "w", newline="", encoding="utf-8") as fp:
    w = csv.writer(fp)
    w.writerow(["doc_id", "title", "page_id", "local_path", "width", "height", "method"])
    w.writerows(rows)
print(f"{len(rows)} Seiten geschrieben nach {OUT}")
print("ausgerichtet über Bildmaße:", sorted({r[1] for r in rows if r[6] != "order"}))
