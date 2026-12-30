# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Michele Salerno e i contributori di EduWISP
"""Importazione delle planimetrie e posizione dai beacon Bluetooth (ADR-0043, SOS a scuola).

In Italia le planimetrie degli edifici scolastici stanno nell'Anagrafe regionale
dell'edilizia scolastica (ARES), caricate dall'ente proprietario (Comune o Provincia):
di norma in **DWG** (AutoCAD) e in **PDF** con le destinazioni d'uso dei locali. Le
planimetrie del piano di emergenza sono quasi sempre PDF o immagini.

Formati accettati:

- **DXF**: il migliore, perché porta la scala vera (unità del disegno, $INSUNITS).
  Si trasforma in SVG prodotto qui, con sole linee, archi e testi resi sicuri.
- **DWG**: si converte in DXF con ``dwg2dxf`` di LibreDWG (software libero), se c'è;
  altrimenti va esportato in DXF dal programma CAD dell'ente.
- **PDF** (prima pagina), **PNG**, **JPEG**: immagini, con la larghezza reale in metri
  indicata da chi importa (si misura sulla planimetria, per esempio un'aula).

Mai SVG caricati da fuori: potrebbero contenere script. Le planimetrie non sono
pubbliche: si servono solo al personale dell'istituto (vedi ``views.py``).
"""

from __future__ import annotations

import io
import math
import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils.translation import gettext

MAX_BYTES = 20 * 1024 * 1024
FORMATI = ("dxf", "dwg", "pdf", "png", "jpg")

# $INSUNITS del DXF → metri. 0 = senza unità: va indicata da chi importa.
UNITA_DXF = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 14: 0.1}


class ErroreImportazione(ValueError):
    """Messaggio da mostrare così com'è a chi importa."""


@dataclass
class Planimetria:
    formato: str
    larghezza_m: float
    altezza_m: float
    svg: str = ""
    immagine: bytes = b""
    tipo_immagine: str = ""


def formato_da_nome(nome: str) -> str:
    est = Path(nome).suffix.lower().lstrip(".")
    est = {"jpeg": "jpg"}.get(est, est)
    if est not in FORMATI:
        raise ErroreImportazione(
            gettext(
                "Formato non accettato: usa DXF, DWG, PDF, PNG o JPEG "
                "(per l'SVG esporta in DXF o PDF)."
            )
        )
    return est


def importa(
    dati: bytes, nome: str, larghezza_m: float | None = None, unita_m: float | None = None
) -> Planimetria:
    """Legge il file e restituisce la planimetria in metri, pronta da salvare."""
    if len(dati) > MAX_BYTES:
        raise ErroreImportazione(gettext("File troppo grande: al massimo 20 MB."))
    formato = formato_da_nome(nome)
    if formato == "dwg":
        dati, formato = _dwg_in_dxf(dati), "dxf"
    if formato == "dxf":
        return _da_dxf(dati, unita_m)
    if formato == "pdf":
        dati = _pdf_in_png(dati)
        tipo = "image/png"
    else:
        tipo = "image/png" if formato == "png" else "image/jpeg"
    larghezza_px, altezza_px = dimensioni_immagine(dati)
    if not larghezza_m or larghezza_m <= 0:
        raise ErroreImportazione(gettext("Indica la larghezza reale della planimetria in metri."))
    altezza_m = larghezza_m * altezza_px / larghezza_px
    return Planimetria(
        formato, float(larghezza_m), round(altezza_m, 2), immagine=dati, tipo_immagine=tipo
    )


def dimensioni_immagine(dati: bytes) -> tuple[int, int]:
    """Larghezza e altezza in pixel di un PNG o di un JPEG, senza librerie esterne."""
    if dati[:8] == b"\x89PNG\r\n\x1a\n" and dati[12:16] == b"IHDR":
        return struct.unpack(">II", dati[16:24])
    if dati[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(dati):
            if dati[i] != 0xFF:
                i += 1
                continue
            marker = dati[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            lunghezza = struct.unpack(">H", dati[i + 2 : i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                altezza, larghezza = struct.unpack(">HH", dati[i + 5 : i + 9])
                return larghezza, altezza
            i += 2 + lunghezza
    raise ErroreImportazione(gettext("Immagine non leggibile: serve un PNG o un JPEG valido."))


def _dwg_in_dxf(dati: bytes) -> bytes:
    programma = shutil.which("dwg2dxf")
    if not programma:
        raise ErroreImportazione(
            gettext(
                "Per i DWG serve LibreDWG (dwg2dxf) sul server: "
                "in alternativa esporta la planimetria in DXF."
            )
        )
    with tempfile.TemporaryDirectory() as d:
        sorgente, uscita = Path(d) / "pianta.dwg", Path(d) / "pianta.dxf"
        sorgente.write_bytes(dati)
        subprocess.run(
            [programma, "-y", "-o", str(uscita), str(sorgente)], capture_output=True, timeout=120
        )
        if not uscita.exists():
            raise ErroreImportazione(
                gettext("DWG non convertibile: esportalo in DXF dal programma CAD.")
            )
        return uscita.read_bytes()


def _pdf_in_png(dati: bytes) -> bytes:
    programma = shutil.which("pdftoppm")
    if not programma:
        raise ErroreImportazione(gettext("Per i PDF serve poppler-utils (pdftoppm) sul server."))
    with tempfile.TemporaryDirectory() as d:
        sorgente = Path(d) / "pianta.pdf"
        sorgente.write_bytes(dati)
        r = subprocess.run(
            [
                programma,
                "-png",
                "-r",
                "150",
                "-f",
                "1",
                "-l",
                "1",
                "-singlefile",
                str(sorgente),
                str(Path(d) / "p"),
            ],
            capture_output=True,
            timeout=120,
        )
        uscita = Path(d) / "p.png"
        if r.returncode or not uscita.exists():
            raise ErroreImportazione(gettext("PDF non leggibile."))
        return uscita.read_bytes()


def _da_dxf(dati: bytes, unita_m: float | None) -> Planimetria:
    import ezdxf
    from ezdxf import bbox

    try:
        doc = ezdxf.read(io.StringIO(dati.decode("utf-8", errors="replace")))
    except Exception as e:  # ezdxf solleva tipi diversi a seconda del danno
        raise ErroreImportazione(gettext("DXF non leggibile.")) from e
    scala = unita_m or UNITA_DXF.get(doc.header.get("$INSUNITS", 0))
    if not scala:
        raise ErroreImportazione(
            gettext("Il DXF non dice l'unità di misura: indicala (metri, centimetri o millimetri).")
        )
    msp = doc.modelspace()
    ext = bbox.extents(msp)
    if not ext.has_data:
        raise ErroreImportazione(gettext("Il DXF è vuoto."))
    x0, y0 = ext.extmin.x, ext.extmin.y
    larghezza, altezza = (ext.extmax.x - x0) * scala, (ext.extmax.y - y0) * scala

    def p(x, y):
        # In SVG l'asse y scende: si ribalta, così la pianta resta com'è nel CAD.
        return f"{(x - x0) * scala:.3f},{altezza - (y - y0) * scala:.3f}"

    pezzi = []
    for e in msp:
        t = e.dxftype()
        if t == "LINE":
            pezzi.append(
                f'<path d="M{p(e.dxf.start.x, e.dxf.start.y)} L{p(e.dxf.end.x, e.dxf.end.y)}"/>'
            )
        elif t in ("LWPOLYLINE", "POLYLINE"):
            punti = [
                (v[0], v[1]) for v in (e.get_points("xy") if t == "LWPOLYLINE" else e.points())
            ]
            if len(punti) > 1:
                chiusa = " Z" if e.is_closed else ""
                pezzi.append('<path d="M' + " L".join(p(x, y) for x, y in punti) + chiusa + '"/>')
        elif t == "CIRCLE":
            c = e.dxf.center
            pezzi.append(
                f'<circle cx="{(c.x - x0) * scala:.3f}" cy="{altezza - (c.y - y0) * scala:.3f}" '
                f'r="{e.dxf.radius * scala:.3f}"/>'
            )
        elif t == "ARC":
            c, r = e.dxf.center, e.dxf.radius
            a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
            sx, sy = c.x + r * math.cos(a0), c.y + r * math.sin(a0)
            ex, ey = c.x + r * math.cos(a1), c.y + r * math.sin(a1)
            grande = 1 if (e.dxf.end_angle - e.dxf.start_angle) % 360 > 180 else 0
            pezzi.append(
                f'<path d="M{p(sx, sy)} A{r * scala:.3f},{r * scala:.3f} '
                f'0 {grande} 0 {p(ex, ey)}"/>'
            )
        elif t in ("TEXT", "MTEXT"):
            testo = e.plain_text() if t == "MTEXT" else e.dxf.text
            ins = e.dxf.insert
            h = max((e.dxf.char_height if t == "MTEXT" else e.dxf.height) * scala, 0.2)
            pezzi.append(
                f'<text x="{(ins.x - x0) * scala:.3f}" y="{altezza - (ins.y - y0) * scala:.3f}" '
                f'font-size="{h:.2f}" fill="#1e293b" stroke="none">'
                f"{escape(str(testo))[:200]}</text>"
            )
    svg = (
        '<g class="pianta" fill="none" stroke="#334155" stroke-width="0.08">'
        + "".join(pezzi)
        + "</g>"
    )
    return Planimetria("dxf", round(larghezza, 2), round(altezza, 2), svg=svg)


# --- Posizione dai beacon ------------------------------------------------------


def distanza_stimata(rssi: int, potenza_1m: int = -59, ambiente: float = 2.5) -> float:
    """Distanza in metri dal segnale ricevuto (modello log-distanza; dentro gli edifici n≈2-3)."""
    return 10 ** ((potenza_1m - rssi) / (10 * ambiente))


def dentro(x: float, y: float, poligono: list[list[float]]) -> bool:
    """Il punto sta nel poligono? (ray casting)"""
    esito = False
    n = len(poligono)
    for i in range(n):
        x1, y1 = poligono[i]
        x2, y2 = poligono[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            esito = not esito
    return esito


def stima_posizione(letture: list[tuple[object, int]]) -> tuple[float, float, float] | None:
    """Posizione da letture (beacon, rssi): media pesata dei 3 beacon più vicini.

    ``beacon`` ha ``x``, ``y`` e ``tx_power_1m``. Restituisce (x, y, incertezza in metri).
    Con un solo beacon la posizione è il beacon stesso, con l'incertezza della distanza.
    """
    if not letture:
        return None
    vicini = sorted(
        ((b, distanza_stimata(rssi, b.tx_power_1m)) for b, rssi in letture), key=lambda bd: bd[1]
    )[:3]
    pesi = [1 / max(d, 0.5) ** 2 for _, d in vicini]
    tot = sum(pesi)
    x = sum(float(b.x) * w for (b, _), w in zip(vicini, pesi, strict=True)) / tot
    y = sum(float(b.y) * w for (b, _), w in zip(vicini, pesi, strict=True)) / tot
    incertezza = max(vicini[0][1], 1.0) if len(vicini) == 1 else max(2.0, min(d for _, d in vicini))
    return round(x, 2), round(y, 2), round(incertezza, 1)
