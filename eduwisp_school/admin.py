# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Michele Salerno e i contributori di EduWISP
import base64

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from eduwisp_users.admin_sites import school_admin
from eduwisp_users.models import Role
from eduwisp_users.tenancy import OrganizationScopedAdminMixin

from . import models, planimetrie

MANAGERS = [Role.SCHOOL_ADMIN, Role.IT_ADMIN]


class ScopedAdmin(OrganizationScopedAdminMixin, admin.ModelAdmin):
    organization_roles = MANAGERS


class TeachingAssignmentInline(OrganizationScopedAdminMixin, admin.TabularInline):
    model = models.TeachingAssignment
    organization_roles = MANAGERS
    fk_name = "section"
    extra = 0
    fields = ["organization", "teacher", "school_year", "school_class", "subject", "kind"]


@admin.register(models.Site, site=school_admin)
class SiteAdmin(ScopedAdmin):
    list_display = ["name", "level", "code", "organization"]
    list_filter = ["level"]


@admin.register(models.Track, site=school_admin)
class TrackAdmin(ScopedAdmin):
    list_display = ["name", "site", "organization"]


@admin.register(models.Section, site=school_admin)
class SectionAdmin(ScopedAdmin):
    list_display = ["name", "site", "track", "organization"]
    list_filter = ["site"]
    inlines = [TeachingAssignmentInline]


@admin.register(models.SchoolYear, site=school_admin)
class SchoolYearAdmin(ScopedAdmin):
    list_display = ["label", "start_date", "end_date", "is_current", "organization"]


class StudentEnrollmentInline(OrganizationScopedAdminMixin, admin.TabularInline):
    model = models.StudentEnrollment
    organization_roles = MANAGERS
    extra = 0


@admin.register(models.SchoolClass, site=school_admin)
class SchoolClassAdmin(ScopedAdmin):
    list_display = ["__str__", "section", "school_year", "organization"]
    list_filter = ["school_year", "section__site"]
    inlines = [StudentEnrollmentInline]


class GuardianFormSet(BaseInlineFormSet):
    """Controlla il limite di familiari attivi anche tra le righe salvate insieme."""

    def clean(self):
        super().clean()
        attivi = [
            f
            for f in self.forms
            if f.cleaned_data
            and not f.cleaned_data.get("DELETE")
            and f.cleaned_data.get("is_active")
        ]
        if len(attivi) > models.MAX_ACTIVE_GUARDIANS:
            raise ValidationError(
                _("Al massimo %(n)s familiari con accesso attivo.")
                % {"n": models.MAX_ACTIVE_GUARDIANS}
            )
        if sum(1 for f in attivi if f.cleaned_data.get("is_primary")) > 1:
            raise ValidationError(_("Un solo referente per studente."))


class GuardianInline(OrganizationScopedAdminMixin, admin.TabularInline):
    model = models.Guardian
    formset = GuardianFormSet
    organization_roles = MANAGERS
    extra = 0
    fields = ["organization", "user", "kind", "is_primary", "is_active", "verified_at"]


@admin.register(models.Student, site=school_admin)
class StudentAdmin(ScopedAdmin):
    list_display = ["display_name", "internal_code", "birth_date", "organization"]
    # La scelta sull'accesso dei familiari è dello studente maggiorenne (dal tablet, ADR-0018).
    readonly_fields = ["family_access_granted", "family_access_decided_at"]
    search_fields = ["display_name", "internal_code"]
    inlines = [StudentEnrollmentInline, GuardianInline]


@admin.register(models.TeachingAssignment, site=school_admin)
class TeachingAssignmentAdmin(ScopedAdmin):
    list_display = ["teacher", "section", "school_class", "subject", "kind", "school_year"]
    list_filter = ["school_year", "kind"]


# --- Planimetrie, zone e beacon (ADR-0043) ------------------------------------
UNITA = [
    ("", _("dal file (DXF)")),
    ("1", _("metri")),
    ("0.01", _("centimetri")),
    ("0.001", _("millimetri")),
]


class FloorPlanForm(forms.ModelForm):
    file = forms.FileField(
        label=_("file della planimetria"),
        required=False,
        help_text=_("DXF (consigliato: porta la scala), DWG, PDF, PNG o JPEG. Al massimo 20 MB."),
    )
    real_width = forms.DecimalField(
        label=_("larghezza reale (m)"),
        required=False,
        min_value=1,
        help_text=_("solo per PDF e immagini: quanto è larga in metri la parte disegnata"),
    )
    units = forms.ChoiceField(label=_("unità del DXF"), choices=UNITA, required=False)

    class Meta:
        model = models.FloorPlan
        fields = ["organization", "site", "name", "floor"]

    def clean(self):
        dati = super().clean()
        f = dati.get("file")
        if not f and not self.instance.pk:
            raise ValidationError({"file": _("Carica la planimetria.")})
        if f:
            try:
                self.pianta = planimetrie.importa(
                    f.read(planimetrie.MAX_BYTES + 1),
                    f.name,
                    float(dati["real_width"]) if dati.get("real_width") else None,
                    float(dati["units"]) if dati.get("units") else None,
                )
            except planimetrie.ErroreImportazione as e:
                raise ValidationError({"file": str(e)}) from e
            self.nome_file = f.name
        return dati


class PlanZoneInline(OrganizationScopedAdminMixin, admin.TabularInline):
    model = models.PlanZone
    organization_roles = MANAGERS
    extra = 0
    fields = ["organization", "name", "kind", "isolated", "polygon"]


class PlanBeaconInline(OrganizationScopedAdminMixin, admin.TabularInline):
    model = models.PlanBeacon
    organization_roles = MANAGERS
    extra = 0
    fields = [
        "organization",
        "label",
        "zone",
        "protocol",
        "uuid",
        "major",
        "minor",
        "x",
        "y",
        "tx_power_1m",
        "model",
        "battery_due",
    ]


def disegno(plan) -> str:
    """Pianta con zone e beacon, tutto in SVG prodotto qui (mai SVG caricati da fuori)."""
    w, h = float(plan.width_m), float(plan.height_m)
    if plan.svg:
        fondo = plan.svg
    elif plan.image:
        b64 = base64.b64encode(bytes(plan.image)).decode()
        fondo = (
            f'<image href="data:{plan.image_type};base64,{b64}" '
            f'x="0" y="0" width="{w}" height="{h}"/>'
        )
    else:
        fondo = ""
    zone, etichette = [], []
    dimensione = max(min(w, h) / 30, 0.4)  # testo leggibile, in metri come la pianta
    for z in plan.zones.all():
        punti = " ".join(f"{float(x):.2f},{float(y):.2f}" for x, y in z.polygon)
        colore = "#dc2626" if z.isolated else "#2563eb"
        cx = sum(float(x) for x, _ in z.polygon) / len(z.polygon)
        cy = sum(float(y) for _, y in z.polygon) / len(z.polygon)
        etichette.append(
            format_html(
                '<text x="{}" y="{}" font-size="{}" text-anchor="middle" '
                'dominant-baseline="middle" fill="#1c1f22">{}</text>',
                f"{cx:.2f}",
                f"{cy:.2f}",
                f"{dimensione:.2f}",
                z.name,
            )
        )
        zone.append(
            format_html(
                '<polygon points="{}" fill="{}" fill-opacity="0.12" stroke="{}" stroke-width="0.1">'
                "<title>{}</title></polygon>",
                punti,
                colore,
                colore,
                z.name,
            )
        )
    beacon = [
        format_html(
            '<circle cx="{}" cy="{}" r="0.5" fill="#16a34a"><title>{}</title></circle>',
            float(b.x),
            float(b.y),
            b.label,
        )
        for b in plan.beacons.all()
    ]
    return mark_safe(
        f'<svg viewBox="-1 -1 {w + 2} {h + 2}" style="width:100%;max-width:1100px;background:#fff;'
        f'border:1px solid #cbd5e1">{fondo}{"".join(zone)}{"".join(beacon)}'
        f"{''.join(etichette)}</svg>"
        "<p>Rosso: zone poco sorvegliate · blu: altre zone · verde: beacon.</p>"
    )


@admin.register(models.FloorPlan, site=school_admin)
class FloorPlanAdmin(ScopedAdmin):
    form = FloorPlanForm
    list_display = ["name", "site", "floor", "source_format", "width_m", "height_m", "organization"]
    list_filter = ["site"]
    readonly_fields = [
        "source_name",
        "source_format",
        "width_m",
        "height_m",
        "imported_at",
        "anteprima",
    ]
    fieldsets = [
        (None, {"fields": ["organization", "site", "name", "floor"]}),
        (
            "File",
            {
                "fields": [
                    "file",
                    "units",
                    "real_width",
                    "source_name",
                    "source_format",
                    "width_m",
                    "height_m",
                    "imported_at",
                ]
            },
        ),
        ("Anteprima", {"fields": ["anteprima"]}),
    ]
    inlines = [PlanZoneInline, PlanBeaconInline]

    @admin.display(description=_("pianta, zone e beacon"))
    def anteprima(self, obj):
        return disegno(obj) if obj and obj.pk else "—"

    def save_model(self, request, obj, form, change):
        pianta = getattr(form, "pianta", None)
        if pianta:
            obj.svg, obj.image, obj.image_type = pianta.svg, pianta.immagine, pianta.tipo_immagine
            obj.width_m, obj.height_m = pianta.larghezza_m, pianta.altezza_m
            obj.source_format, obj.source_name = pianta.formato, form.nome_file[:200]
            obj.imported_at = timezone.now()
        super().save_model(request, obj, form, change)
