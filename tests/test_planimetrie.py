# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Michele Salerno e i contributori di EduWISP
import struct
import zlib
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError

from eduwisp_school import esempio_planimetria, planimetrie
from eduwisp_school.models import FloorPlan, PlanBeacon, PlanZone, SchoolLevel, Site


def png(larghezza, altezza):
    riga = b"\x00" + b"\xff" * larghezza
    dati = zlib.compress(riga * altezza)

    def pezzo(tipo, corpo):
        return (
            struct.pack(">I", len(corpo))
            + tipo
            + corpo
            + struct.pack(">I", zlib.crc32(tipo + corpo))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + pezzo(b"IHDR", struct.pack(">IIBBBBB", larghezza, altezza, 8, 0, 0, 0, 0))
        + pezzo(b"IDAT", dati)
        + pezzo(b"IEND", b"")
    )


def test_dxf_esempio_in_metri():
    p = planimetrie.importa(esempio_planimetria.dxf_esempio(), "pianta.dxf")
    assert p.formato == "dxf"
    assert (p.larghezza_m, p.altezza_m) == (64.0, 22.0)
    assert "<path" in p.svg and "Bagni ragazzi" in p.svg
    assert "<script" not in p.svg


def test_testi_del_dxf_resi_sicuri():
    import io

    import ezdxf

    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 6
    doc.modelspace().add_lwpolyline([(0, 0), (10, 0), (10, 5)])
    doc.modelspace().add_text("<script>alert(1)</script>", height=1).set_placement((1, 1))
    f = io.StringIO()
    doc.write(f)
    p = planimetrie.importa(f.getvalue().encode(), "x.dxf")
    assert "<script" not in p.svg and "&lt;script&gt;" in p.svg


def test_dxf_senza_unita_chiede_unita():
    import io

    import ezdxf

    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_line((0, 0), (1000, 500))
    f = io.StringIO()
    doc.write(f)
    with pytest.raises(planimetrie.ErroreImportazione):
        planimetrie.importa(f.getvalue().encode(), "x.dxf")
    p = planimetrie.importa(f.getvalue().encode(), "x.dxf", unita_m=0.01)
    assert (p.larghezza_m, p.altezza_m) == (10.0, 5.0)


def test_png_con_larghezza_reale():
    p = planimetrie.importa(png(200, 100), "pianta.png", larghezza_m=40)
    assert (p.larghezza_m, p.altezza_m, p.tipo_immagine) == (40.0, 20.0, "image/png")
    with pytest.raises(planimetrie.ErroreImportazione):
        planimetrie.importa(png(200, 100), "pianta.png")


def test_formati_rifiutati():
    for nome in ("pianta.svg", "pianta.exe", "pianta"):
        with pytest.raises(planimetrie.ErroreImportazione):
            planimetrie.importa(b"x", nome)
    with pytest.raises(planimetrie.ErroreImportazione):
        planimetrie.importa(b"0" * (planimetrie.MAX_BYTES + 1), "a.png", larghezza_m=1)
    with pytest.raises(planimetrie.ErroreImportazione):
        planimetrie.importa(b"non un png", "a.png", larghezza_m=1)


def test_posizione_dai_beacon():
    a = SimpleNamespace(x=0, y=0, tx_power_1m=-59)
    b = SimpleNamespace(x=10, y=0, tx_power_1m=-59)
    x, y, _ = planimetrie.stima_posizione([(a, -50), (b, -80)])
    assert x < 2 and y == 0
    assert planimetrie.stima_posizione([]) is None
    assert planimetrie.dentro(1, 1, [[0, 0], [2, 0], [2, 2], [0, 2]])
    assert not planimetrie.dentro(3, 1, [[0, 0], [2, 0], [2, 2], [0, 2]])


@pytest.mark.django_db
def test_esempio_crea_zone_e_beacon(scuola):
    site = Site.objects.create(organization=scuola, name="Sede", level=SchoolLevel.SECONDARIA_2)
    plan = esempio_planimetria.crea(site)
    esempio_planimetria.crea(site)  # si può rilanciare
    assert FloorPlan.objects.count() == 1
    assert PlanZone.objects.filter(plan=plan, isolated=True).count() == 5
    assert PlanBeacon.objects.filter(plan=plan).count() == 11
    bagno = PlanBeacon.objects.get(label="PT-01")
    assert planimetrie.dentro(float(bagno.x), float(bagno.y), bagno.zone.polygon)


@pytest.mark.django_db
def test_zona_con_poligono_sbagliato(scuola):
    site = Site.objects.create(organization=scuola, name="Sede", level=SchoolLevel.SECONDARIA_2)
    plan = FloorPlan.objects.create(
        organization=scuola, site=site, name="PT", width_m=10, height_m=5
    )
    z = PlanZone(organization=scuola, plan=plan, name="x", polygon=[[0, 0], [1, 1]])
    with pytest.raises(ValidationError):
        z.full_clean()
