# Changelog — eduwisp-school

## Non rilasciato / Unreleased

- Nomi dei campi, scelte e messaggi (planimetrie comprese) traducibili (ADR-0049). *Translatable field names, choices and messages.*
- Planimetria: i nomi delle zone sono scritti sulla pianta, non solo al passaggio del mouse. / *Zone names drawn on the floor plan.*

- Planimetrie, zone e beacon per l'SOS a scuola (ADR-0043, proposta): importazione da DXF (scala dal file), DWG (con LibreDWG, se c'è), PDF, PNG e JPEG; anteprima con zone poco sorvegliate e beacon; stima della posizione dalle letture dei beacon; planimetria di esempio per la demo. Le planimetrie si vedono solo nell'amministrazione dell'istituto. Nuova dipendenza: `ezdxf` (MIT). / *Floor plans, zones and beacons for school SOS.*

- Creazione del repository (fase di progettazione). / *Repository created (design phase).*
- Licenza AGPL-3.0-or-later con termini aggiuntivi (sezione 7), publiccode.yml e controllo DCO. / *AGPL-3.0-or-later licence with additional terms, publiccode.yml and DCO check.*
- Prototipo v0: plessi e ordini di scuola, sezioni e indirizzi, anni scolastici, classi, studenti, iscrizioni, incarichi dei docenti per sezione o classe. / *v0 prototype: sites and school levels, sections and tracks, school years, classes, students, enrolments, teaching assignments by section or class.*
- Familiari (ADR-0018): collegamento genitore, tutore o affidatario–studente, un referente e al massimo due attivi, `students_for_guardian` limitato all'anno in corso. / *Family links (ADR-0018): one main contact, at most two active, `students_for_guardian` limited to the current year.*
- Studenti maggiorenni (ADR-0018): data della maggiore età e scelta dello studente; dai 18 anni i familiari perdono l'accesso salvo consenso; `linked_students`. / *Adult students: families lose access at 18 unless the student consents.*
