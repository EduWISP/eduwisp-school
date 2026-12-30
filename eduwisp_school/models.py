# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Michele Salerno e i contributori di EduWISP
"""Struttura delle scuole italiane: vedi la pagina «Gestione scolastica» della documentazione.

Nessuna durata o sezione è fissata nel codice oltre alla durata legale degli ordini di scuola:
sezioni, indirizzi e plessi li definisce ogni istituto (RF-005, RF-006).
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from eduwisp_users.models import OrganizationOwned


class SchoolLevel(models.TextChoices):
    INFANZIA = "infanzia", _("scuola dell'infanzia")
    PRIMARIA = "primaria", _("scuola primaria")
    SECONDARIA_1 = "secondaria_1", _("secondaria di primo grado")
    SECONDARIA_2 = "secondaria_2", _("secondaria di secondo grado")


#: Numero di anni di ciascun ordine di scuola. L'infanzia è organizzata per sezioni, senza anni.
LEVEL_YEARS = {
    SchoolLevel.INFANZIA: None,
    SchoolLevel.PRIMARIA: 5,
    SchoolLevel.SECONDARIA_1: 3,
    SchoolLevel.SECONDARIA_2: 5,
}


class Site(OrganizationOwned):
    """Plesso o sede, con il proprio ordine di scuola."""

    name = models.CharField(_("nome"), max_length=200)
    level = models.CharField(_("ordine di scuola"), max_length=20, choices=SchoolLevel.choices)
    code = models.CharField(_("codice meccanografico"), max_length=20, blank=True)

    class Meta:
        verbose_name = _("plesso")
        verbose_name_plural = _("plessi")
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_level_display()})"

    @property
    def years(self) -> int | None:
        return LEVEL_YEARS[self.level]


class Track(OrganizationOwned):
    """Indirizzo di studio (per esempio liceo scientifico), soprattutto nelle superiori."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, verbose_name=_("plesso"))
    name = models.CharField(_("nome"), max_length=200)
    same_organization_fields = ("site",)

    class Meta:
        verbose_name = _("indirizzo")
        verbose_name_plural = _("indirizzi")
        constraints = [models.UniqueConstraint(fields=["site", "name"], name="indirizzo_unico")]

    def __str__(self):
        return self.name


class Section(OrganizationOwned):
    """Sezione (A, B, …) definita da ciascun istituto per ciascun plesso."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, verbose_name=_("plesso"))
    name = models.CharField(_("nome"), max_length=20)
    track = models.ForeignKey(
        Track, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_("indirizzo")
    )
    same_organization_fields = ("site", "track")

    class Meta:
        verbose_name = _("sezione")
        verbose_name_plural = _("sezioni")
        ordering = ["site", "name"]
        constraints = [models.UniqueConstraint(fields=["site", "name"], name="sezione_unica")]

    def __str__(self):
        return _("Sezione %(nome)s — %(plesso)s") % {"nome": self.name, "plesso": self.site.name}

    def clean(self):
        super().clean()
        if self.track_id and self.track.site_id != self.site_id:
            raise ValidationError({"track": _("L'indirizzo deve appartenere allo stesso plesso.")})


class SchoolYear(OrganizationOwned):
    """Anno scolastico (di norma dal 1° settembre al 31 agosto)."""

    label = models.CharField(
        _("anno scolastico"), max_length=9, help_text=_("per esempio 2026/2027")
    )
    start_date = models.DateField(_("inizio"))
    end_date = models.DateField(_("fine"))
    is_current = models.BooleanField(_("in corso"), default=False)

    class Meta:
        verbose_name = _("anno scolastico")
        verbose_name_plural = _("anni scolastici")
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "label"], name="anno_unico"),
            models.UniqueConstraint(
                fields=["organization"],
                condition=models.Q(is_current=True),
                name="un_solo_anno_in_corso",
            ),
        ]

    def __str__(self):
        return self.label

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            raise ValidationError({"end_date": _("La fine deve essere successiva all'inizio.")})


class SchoolClass(OrganizationOwned):
    """Classe = anno + sezione, in un anno scolastico (per esempio 2ª B 2026/2027)."""

    school_year = models.ForeignKey(
        SchoolYear, on_delete=models.PROTECT, verbose_name=_("anno scolastico")
    )
    section = models.ForeignKey(Section, on_delete=models.PROTECT, verbose_name=_("sezione"))
    year_number = models.PositiveSmallIntegerField(
        _("anno di corso"), null=True, blank=True, help_text=_("vuoto per la scuola dell'infanzia")
    )
    same_organization_fields = ("school_year", "section")

    class Meta:
        verbose_name = _("classe")
        verbose_name_plural = _("classi")
        ordering = ["school_year", "section__site", "year_number", "section__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school_year", "section", "year_number"], name="classe_unica"
            )
        ]

    def __str__(self):
        if self.year_number is None:
            return _("Sezione %(nome)s (%(anno)s)") % {
                "nome": self.section.name,
                "anno": self.school_year,
            }
        return f"{self.year_number}ª {self.section.name} ({self.school_year})"

    def clean(self):
        super().clean()
        if not self.section_id:
            return
        years = self.section.site.years
        if years is None and self.year_number is not None:
            raise ValidationError(
                {"year_number": "L'infanzia è organizzata per sezioni, senza anni."}
            )
        if years is not None and not (self.year_number and 1 <= self.year_number <= years):
            raise ValidationError(
                {
                    "year_number": _("Per questo ordine di scuola l'anno va da 1 a %(anni)s.")
                    % {"anni": years}
                }
            )


ADULT_AGE = 18


def digital_consent_age():
    """Età del consenso digitale: 14 in Italia (art. 2-quinquies del Codice privacy, e
    art. 4 della L. 132/2025 per l'IA); il GDPR (art. 8) prevede 16 dove lo Stato non ha
    scelto diversamente. Configurabile con EDUWISP_DIGITAL_CONSENT_AGE."""
    from django.conf import settings

    return int(getattr(settings, "EDUWISP_DIGITAL_CONSENT_AGE", 14))


def born_by(today, years):
    """Ultima data di nascita di chi oggi ha almeno `years` anni."""
    try:
        return today.replace(year=today.year - years)
    except ValueError:  # 29 febbraio
        return today.replace(year=today.year - years, day=28)


def turns_age_on(birth_date, years):
    """Giorno in cui chi è nato in `birth_date` compie `years` anni."""
    try:
        return birth_date.replace(year=birth_date.year + years)
    except ValueError:  # nato il 29 febbraio, anno non bisestile
        return birth_date.replace(year=birth_date.year + years, month=3, day=1)


class Student(OrganizationOwned):
    """Studente. Solo i dati necessari alla gestione dei dispositivi (RC-002)."""

    display_name = models.CharField(_("nome"), max_length=150)
    internal_code = models.CharField(
        _("codice interno della scuola"), max_length=50, blank=True, help_text=_("facoltativo")
    )
    birth_date = models.DateField(
        _("data di nascita"),
        null=True,
        blank=True,
        help_text=_(
            "serve per l'età di ognuno (anche chi ripete l'anno): maggiore età e "
            "14 anni del consenso digitale (ADR-0018)"
        ),
    )
    family_access_granted = models.BooleanField(
        _("accesso dei familiari consentito dallo studente"),
        null=True,
        blank=True,
        help_text=_("scelta dello studente maggiorenne dal tablet; vuoto = non ancora scelto"),
    )
    family_access_decided_at = models.DateTimeField(_("scelta fatta il"), null=True, blank=True)

    class Meta:
        verbose_name = _("studente")
        verbose_name_plural = _("studenti")
        ordering = ["display_name"]

    def __str__(self):
        return self.display_name

    def age(self, today=None):
        """Età compiuta, oppure None se la data di nascita manca."""
        if self.birth_date is None:
            return None
        today = today or timezone.localdate()
        n = today.year - self.birth_date.year
        return n - ((today.month, today.day) < (self.birth_date.month, self.birth_date.day))

    @property
    def adult_on(self):
        """Giorno della maggiore età (per chi è nato il 29 febbraio: il 1° marzo)."""
        return turns_age_on(self.birth_date, ADULT_AGE) if self.birth_date else None

    def has_digital_consent_age(self, today=None):
        """Ha l'età per acconsentire da sé ai servizi online (vuoto se manca la data)."""
        if self.birth_date is None:
            return None
        today = today or timezone.localdate()
        return self.birth_date <= born_by(today, digital_consent_age())

    def is_adult(self, today=None):
        today = today or timezone.localdate()
        return self.birth_date is not None and self.birth_date <= born_by(today, ADULT_AGE)

    def family_access_open(self, today=None):
        """I familiari vedono i dati se lo studente è minorenne o se l'ha consentito."""
        return not self.is_adult(today) or self.family_access_granted is True


class StudentEnrollment(OrganizationOwned):
    """Iscrizione di uno studente a una classe in un anno scolastico."""

    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="enrollments", verbose_name=_("studente")
    )
    school_class = models.ForeignKey(
        SchoolClass, on_delete=models.CASCADE, related_name="enrollments", verbose_name=_("classe")
    )
    same_organization_fields = ("student", "school_class")

    class Meta:
        verbose_name = _("iscrizione")
        verbose_name_plural = _("iscrizioni")
        constraints = [
            models.UniqueConstraint(fields=["student", "school_class"], name="iscrizione_unica")
        ]

    def __str__(self):
        return f"{self.student} — {self.school_class}"

    def clean(self):
        super().clean()
        if not (self.student_id and self.school_class_id):
            return
        doppia = StudentEnrollment.objects.filter(
            student=self.student, school_class__school_year=self.school_class.school_year
        ).exclude(pk=self.pk)
        if doppia.exists():
            raise ValidationError(_("Lo studente è già iscritto a una classe in questo anno."))


class AssignmentKind(models.TextChoices):
    CURRICOLARE = "curricolare", _("curricolare")
    COORDINATORE = "coordinatore", _("coordinatore di classe")
    SOSTEGNO = "sostegno", _("sostegno")


class TeachingAssignment(OrganizationOwned):
    """Incarico di insegnamento (RF-009).

    Si assegna un docente a una **sezione intera** (tutte le sue classi nell'anno) oppure
    a una **singola classe**. Per il sostegno non si registra l'abbinamento al singolo
    studente (RC-013).
    """

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teaching_assignments",
        verbose_name=_("docente"),
    )
    school_year = models.ForeignKey(
        SchoolYear, on_delete=models.PROTECT, verbose_name=_("anno scolastico")
    )
    section = models.ForeignKey(Section, on_delete=models.CASCADE, verbose_name=_("sezione"))
    school_class = models.ForeignKey(
        SchoolClass,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_("classe"),
        help_text=_("vuoto = tutte le classi della sezione"),
    )
    subject = models.CharField(_("disciplina"), max_length=100, blank=True)
    kind = models.CharField(
        _("tipo"), max_length=20, choices=AssignmentKind.choices, default=AssignmentKind.CURRICOLARE
    )
    same_organization_fields = ("school_year", "section", "school_class")

    class Meta:
        verbose_name = _("incarico di insegnamento")
        verbose_name_plural = _("incarichi di insegnamento")

    def __str__(self):
        target = self.school_class or self.section
        return f"{self.teacher} — {target} {self.subject}".strip()

    def clean(self):
        super().clean()
        if self.school_class_id:
            if self.school_class.section_id != self.section_id:
                raise ValidationError({"school_class": _("La classe deve essere della sezione.")})
            if self.school_class.school_year_id != self.school_year_id:
                raise ValidationError(
                    {"school_class": _("La classe deve essere dello stesso anno.")}
                )


class GuardianKind(models.TextChoices):
    GENITORE = "genitore", _("genitore")
    TUTORE = "tutore", _("tutore")
    AFFIDATARIO = "affidatario", _("affidatario")


MAX_ACTIVE_GUARDIANS = 2


class Guardian(OrganizationOwned):
    """Collegamento tra una persona con responsabilità e uno studente (ADR-0018).

    Per ogni studente: almeno un collegamento (il referente) e al massimo due attivi,
    con gli stessi diritti di consultazione. «Referente» indica solo chi riceve per primo
    le comunicazioni. Un collegamento disattivato (per esempio per un provvedimento del
    giudice) non dà accesso; il motivo non si registra.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="guardianships",
        verbose_name=_("persona"),
    )
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="guardians", verbose_name=_("studente")
    )
    kind = models.CharField(
        _("relazione"), max_length=20, choices=GuardianKind.choices, default=GuardianKind.GENITORE
    )
    is_primary = models.BooleanField(
        _("referente"), default=False, help_text=_("riceve per primo le comunicazioni")
    )
    is_active = models.BooleanField(_("accesso attivo"), default=True)
    verified_at = models.DateTimeField(
        _("relazione verificata il"), null=True, blank=True, help_text=_("RF-020")
    )
    same_organization_fields = ("student",)

    class Meta:
        verbose_name = _("familiare")
        verbose_name_plural = _("familiari")
        constraints = [
            models.UniqueConstraint(fields=["user", "student"], name="familiare_unico"),
            models.UniqueConstraint(
                fields=["student"],
                condition=models.Q(is_primary=True),
                name="un_solo_referente",
            ),
        ]

    def __str__(self):
        return f"{self.user} — {self.student} ({self.get_kind_display()})"

    def clean(self):
        super().clean()
        if not self.student_id:
            return
        if self.is_primary and not self.is_active:
            raise ValidationError({"is_active": _("Il referente deve avere l'accesso attivo.")})
        if self.is_active:
            attivi = Guardian.objects.filter(student=self.student, is_active=True).exclude(
                pk=self.pk
            )
            if attivi.count() >= MAX_ACTIVE_GUARDIANS:
                raise ValidationError(
                    _("Lo studente ha già %(n)s familiari con accesso attivo.")
                    % {"n": MAX_ACTIVE_GUARDIANS}
                )


# --- Planimetrie, zone e beacon (ADR-0043, SOS a scuola) ------------------------
# Servono solo a dire «dove» durante un SOS: nessun tracciamento continuo degli studenti.
# Le planimetrie non sono pubbliche: si vedono solo dal personale dell'istituto.


class FloorPlan(OrganizationOwned):
    """Pianta di un piano di un plesso, in metri (origine in alto a sinistra)."""

    site = models.ForeignKey(Site, on_delete=models.CASCADE, verbose_name=_("plesso"))
    name = models.CharField(_("nome"), max_length=100, help_text=_("per esempio «Piano terra»"))
    floor = models.SmallIntegerField(
        _("piano"), default=0, help_text=_("0 = terra, -1 = seminterrato")
    )
    source_name = models.CharField(_("file originale"), max_length=200, blank=True)
    source_format = models.CharField(_("formato originale"), max_length=5, blank=True)
    svg = models.TextField(_("disegno vettoriale"), blank=True, editable=False)
    image = models.BinaryField(_("immagine"), blank=True, editable=False)
    image_type = models.CharField(max_length=20, blank=True, editable=False)
    width_m = models.DecimalField(_("larghezza (m)"), max_digits=7, decimal_places=2)
    height_m = models.DecimalField(_("altezza (m)"), max_digits=7, decimal_places=2)
    imported_at = models.DateTimeField(_("importata il"), default=timezone.now)
    same_organization_fields = ("site",)

    class Meta:
        verbose_name = _("planimetria")
        verbose_name_plural = _("planimetrie")
        ordering = ["site", "floor", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "floor", "name"], name="planimetria_unica_per_piano"
            )
        ]

    def __str__(self):
        return f"{self.site.name} · {self.name}"


class ZoneKind(models.TextChoices):
    CLASSROOM = "aula", _("aula")
    TOILET = "bagno", _("bagno")
    CORRIDOR = "corridoio", _("corridoio")
    ATRIUM = "atrio", _("atrio")
    STAIRS = "scale", _("scale")
    GYM = "palestra", _("palestra")
    LOCKER = "spogliatoio", _("spogliatoio")
    YARD = "cortile", _("cortile")
    OTHER = "altro", _("altro")


class PlanZone(OrganizationOwned):
    """Zona della pianta: un poligono in metri, con un nome che tutti capiscono."""

    plan = models.ForeignKey(
        FloorPlan, on_delete=models.CASCADE, related_name="zones", verbose_name=_("planimetria")
    )
    name = models.CharField(
        _("nome"), max_length=100, help_text=_("per esempio «Bagni lato palestra»")
    )
    kind = models.CharField(
        _("tipo"), max_length=15, choices=ZoneKind.choices, default=ZoneKind.OTHER
    )
    isolated = models.BooleanField(
        _("poco sorvegliata"),
        default=False,
        help_text=_("bagni, angoli, scale di servizio: qui servono i beacon"),
    )
    polygon = models.JSONField(_("poligono"), help_text=_("punti [x, y] in metri, almeno 3"))
    same_organization_fields = ("plan",)

    class Meta:
        verbose_name = _("zona")
        verbose_name_plural = _("zone")
        ordering = ["plan", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        p = self.polygon
        if not (
            isinstance(p, list)
            and len(p) >= 3
            and all(
                isinstance(q, list | tuple)
                and len(q) == 2
                and all(isinstance(c, int | float) for c in q)
                for q in p
            )
        ):
            raise ValidationError({"polygon": _("Servono almeno 3 punti [x, y] in metri.")})


class BeaconProtocol(models.TextChoices):
    IBEACON = "ibeacon", _("iBeacon")
    EDDYSTONE = "eddystone", _("Eddystone-UID")


class PlanBeacon(OrganizationOwned):
    """Beacon Bluetooth fissato al muro: solo trasmette, non registra niente."""

    plan = models.ForeignKey(
        FloorPlan, on_delete=models.CASCADE, related_name="beacons", verbose_name=_("planimetria")
    )
    zone = models.ForeignKey(
        PlanZone, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_("zona")
    )
    label = models.CharField(
        _("etichetta"), max_length=50, help_text=_("scritta anche sul beacon, per la manutenzione")
    )
    protocol = models.CharField(
        _("protocollo"),
        max_length=10,
        choices=BeaconProtocol.choices,
        default=BeaconProtocol.IBEACON,
    )
    uuid = models.CharField(_("UUID o namespace"), max_length=36)
    major = models.PositiveIntegerField(_("major"), null=True, blank=True)
    minor = models.PositiveIntegerField(_("minor o instance"), null=True, blank=True)
    x = models.DecimalField(_("x (m)"), max_digits=7, decimal_places=2)
    y = models.DecimalField(_("y (m)"), max_digits=7, decimal_places=2)
    tx_power_1m = models.SmallIntegerField(_("segnale a 1 m (dBm)"), default=-59)
    model = models.CharField(_("modello"), max_length=60, blank=True)
    installed_on = models.DateField(_("installato il"), null=True, blank=True)
    battery_due = models.DateField(_("cambio pila entro"), null=True, blank=True)
    same_organization_fields = ("plan", "zone")

    class Meta:
        verbose_name = _("beacon")
        verbose_name_plural = _("beacon")
        ordering = ["plan", "label"]
        constraints = [
            models.UniqueConstraint(
                fields=["uuid", "major", "minor"], name="beacon_identificativo_unico"
            )
        ]

    def __str__(self):
        return f"{self.label} ({self.plan})"

    def clean(self):
        super().clean()
        if self.zone_id and self.zone.plan_id != self.plan_id:
            raise ValidationError({"zone": _("La zona deve stare sulla stessa planimetria.")})
