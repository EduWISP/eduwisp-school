# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Michele Salerno e i contributori di EduWISP
"""Planimetria di esempio per la demo: piano terra inventato di un liceo.

Il DXF si crea qui (in metri, come lo darebbe un ente locale) e passa dalla stessa
importazione dei file veri. Zone e beacon seguono le indicazioni dell'ADR-0043:
beacon soprattutto dove gli adulti passano poco (bagni, scale di servizio, spogliatoi).
"""

from __future__ import annotations

import io
from datetime import date

LARGHEZZA, ALTEZZA = 64.0, 22.0

# (nome, tipo, poco sorvegliata, x0, y0, x1, y1) in metri, y verso il basso.
STANZE = [
    ("Aula 1ª A", "aula", False, 0, 0, 8, 9),
    ("Aula 1ª B", "aula", False, 8, 0, 16, 9),
    ("Aula 2ª A", "aula", False, 16, 0, 24, 9),
    ("Aula 2ª B", "aula", False, 24, 0, 32, 9),
    ("Laboratorio di scienze", "aula", False, 32, 0, 44, 9),
    ("Bagni ragazzi", "bagno", True, 44, 0, 50, 9),
    ("Bagni ragazze", "bagno", True, 50, 0, 56, 9),
    ("Scala di servizio", "scale", True, 56, 0, 64, 9),
    ("Corridoio", "corridoio", False, 0, 9, 52, 13),
    ("Fondo del corridoio", "corridoio", True, 52, 9, 64, 13),
    ("Atrio e ingresso", "atrio", False, 0, 13, 14, 22),
    ("Segreteria", "altro", False, 14, 13, 22, 22),
    ("Aula 3ª A", "aula", False, 22, 13, 30, 22),
    ("Aula 3ª B", "aula", False, 30, 13, 38, 22),
    ("Palestra", "palestra", False, 38, 13, 58, 22),
    ("Spogliatoi", "spogliatoio", True, 58, 13, 64, 22),
]

# (etichetta, x, y, zona): uno per zona poco sorvegliata, poi corridoio e atrio ogni 10-12 m.
BEACON = [
    ("PT-01", 47.0, 4.5, "Bagni ragazzi"),
    ("PT-02", 53.0, 4.5, "Bagni ragazze"),
    ("PT-03", 60.0, 4.5, "Scala di servizio"),
    ("PT-04", 61.0, 17.5, "Spogliatoi"),
    ("PT-05", 58.0, 11.0, "Fondo del corridoio"),
    ("PT-06", 8.0, 11.0, "Corridoio"),
    ("PT-07", 20.0, 11.0, "Corridoio"),
    ("PT-08", 32.0, 11.0, "Corridoio"),
    ("PT-09", 44.0, 11.0, "Corridoio"),
    ("PT-10", 7.0, 17.5, "Atrio e ingresso"),
    ("PT-11", 48.0, 17.5, "Palestra"),
]

# UUID inventato per la demo: ogni istituto ne sceglie uno suo.
UUID_DEMO = "e0b7a2c4-6d1f-4c3a-9e85-2f40d1a6b9c3"


def dxf_esempio() -> bytes:
    """Il DXF del piano terra, in metri ($INSUNITS = 6)."""
    import ezdxf

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()

    def p(x, y):
        return (x, ALTEZZA - y)  # nel CAD l'asse y sale

    for nome, _, _, x0, y0, x1, y1 in STANZE:
        msp.add_lwpolyline([p(x0, y0), p(x1, y0), p(x1, y1), p(x0, y1)], close=True)
        msp.add_text(nome, height=0.6).set_placement(p(x0 + 0.4, y0 + 1.2))
    flusso = io.StringIO()
    doc.write(flusso)
    return flusso.getvalue().encode()


def crea(site) -> object:
    """Planimetria, zone e beacon di esempio per il plesso ``site``."""
    from . import planimetrie
    from .models import FloorPlan, PlanBeacon, PlanZone

    pianta = planimetrie.importa(dxf_esempio(), "piano-terra-esempio.dxf")
    plan, _ = FloorPlan.objects.update_or_create(
        organization=site.organization,
        site=site,
        floor=0,
        name="Piano terra",
        defaults={
            "source_name": "piano-terra-esempio.dxf",
            "source_format": pianta.formato,
            "svg": pianta.svg,
            "width_m": pianta.larghezza_m,
            "height_m": pianta.altezza_m,
        },
    )
    zone = {}
    for nome, tipo, isolata, x0, y0, x1, y1 in STANZE:
        zone[nome], _ = PlanZone.objects.update_or_create(
            organization=site.organization,
            plan=plan,
            name=nome,
            defaults={
                "kind": tipo,
                "isolated": isolata,
                "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            },
        )
    for n, (etichetta, x, y, zona) in enumerate(BEACON, start=1):
        PlanBeacon.objects.update_or_create(
            uuid=UUID_DEMO,
            major=1,
            minor=n,
            defaults={
                "organization": site.organization,
                "plan": plan,
                "zone": zone[zona],
                "label": etichetta,
                "x": x,
                "y": y,
                "model": "Holyiot nRF52810 (CR2032)",
                "installed_on": date(2026, 9, 1),
                "battery_due": date(2028, 9, 1),
            },
        )
    return plan
