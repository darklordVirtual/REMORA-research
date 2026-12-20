# Review og utfall av Erlends bevispakke, 2026-12-20

## Formål og avgrensning

Denne rapporten skiller Erlend Bårli-Olsens leveranse fra den etterfølgende
reviewen og tiltakene som er gjennomført. Den er en teknisk statusrapport,
ikke en uavhengig sertifisering eller et bevis for hele REMORA-runtime.

Reviewgrunnlaget er `origin/dev` ved
`a5022ac2c0a9576cfdd34e1964d8c619708067e4`, samme revisjon som Erlend
kontrollerte. Arbeidskopien ble fast-forwardet fra `c0edd8b5` før
etterprøvingen. Kodeendringene som vurderes er lokale commits `e57240a4` og
`e153b01f`. Selve rapporten og valideringsartefaktet er separate
dokumentcommits. Endringene er ikke pushet.

Valideringstallene i denne rapporten er bundet til
[`artifacts/review-outcome-2026-12-20/manifest.json`](../../artifacts/review-outcome-2026-12-20/manifest.json),
som lenker til kommandoer, logger og SHA-256-summer.

Den brukerleverte filen `REMORA-Bevispakke-for-Stian.zip` er ikke committed.

## Del 1: Hva Erlend kom med

### Leveranse

Bevispakken inneholder en norsk hovedrapport, en frittstående Lean-modell,
et Python-kontrollskript, et SMT2-vedlegg, logger, manifest og SHA-256-summer.
Hovedspørsmålet er hvilken myndighet som kan dokumenteres ved vurdering,
opptak, sending og faktisk effekt.

Rapporten prioriterer:

1. et avgrenset bevis for WS1-M4 ved `admit` og `permit`, med et moteksempel
   etter siste kontroll;
2. regler for når en ukjent operasjon kan lukkes eller forsøkes igjen;
3. binding mellom rapport, observasjon og påstått effekt;
4. kontrollvalg under et begrenset budsjett;
5. en simulatorstudie med menneske, agent og lokal regulator.

### Kontrollert innhold

| Komponent | Resultat av etterprøving |
|---|---|
| Arkivintegritet | Alle 14 filer besto SHA-256-kontrollen. |
| Python-kontroll | Reprodusert ved `a5022ac2`: 324 historikker, 40 kappløp, 14 tillatelser, 370 avslag, 358 reservasjoner, 288 duplikater og 650 exhausted-resultater. |
| TLA+ | 17 av 17 konfigurasjoner ga forventet resultat. De ti bruddene er forventede moteksempler i modellvariantene, ikke nye runtime-feil. |
| Lean | Kildefilens SHA-256 stemmer. Ingen `sorry`, `admit`, nye `axiom` eller `unsafe` ble funnet. Lean-kompileringen ble ikke reprodusert lokalt. |
| Z3 | Vedlegget samsvarer med loggen `unsat`, `sat`, `sat`. Løserkjøringen ble ikke reprodusert lokalt. |
| Erlends testlogger | 1 583 beståtte tester er rapportert, inkludert 92 PostgreSQL-tilfeller. PostgreSQL-kjøringen ble ikke reprodusert lokalt. |

### Faglig vurdering

De sentrale avgrensningene i leveransen er korrekte og skal beholdes:

- `at_effect: NOT_ESTABLISHED` beskriver fortsatt effektøyeblikket.
- Et resultat ved `admit` eller `permit` er ikke et bevis om fysisk effekt.
- Lean-teoremene gjelder en abstrakt modell. Uten refinement-binding beviser
  de ikke at Python-koden oppfyller modellen.
- Et ukjent utfall skal ikke omskrives til FAILED uten en autoritativ
  observasjon.
- Rapportvalg må binde operasjon, rapportidentitet og innhold.
- Forslag til nye forskningsbidrag etablerer ikke originalitet eller nye
  capability-statuser uten egen gjennomgang og evidens.

### Tiltak fra leveransen

Erlends uavhengige ledger-kontroll er omsatt til committed regresjonstester i
[`test_ws1_task_budget.py`](../../tests/test_ws1_task_budget.py):

- alle 324 firestegshistorikker med gjenåpning av SQLite-ledgeren;
- kappløp med dupliserte og forskjellige operasjonsnøkler;
- avvisning av endret binding, request og kostnad på en eksisterende nøkkel;
- invarianten om at `spent` aldri overstiger cap.

Alle 12 tester i filen passerer. Ledger-oppførselen er ikke endret.

### Videre arbeid fra leveransen

| Prioritet | Arbeid | Avgrensning |
|---|---|---|
| 1 | Gjennomfør RF-16 / FM-01 og FM-02 med pinned Lean-bygging og eksplisitt refinement-map. | Ikke oppgrader runtime-status før bindingen er testet og reviewet. |
| 2 | Formaliser FM-T03 og FM-T04 for rapport, observasjon og påstått effekt. | Eksisterende tester er ikke et generelt bevis. |
| 3 | Sammenlign adaptive oppslagsvalg med en eksakt referanse på små tilfeller. | Mål fullføringsgrad, kostnad og unødvendige avslag sammen. |
| 4 | Reproduser Lean og Z3 i et pinned miljø og PostgreSQL-kontrakten i dedikert CI. | Ikke oppdater evidensnivået før kjøringene er registrert. |

## Del 2: Hva reviewen gjorde

### Bekreftet kodefeil og rettelse

En worker kunne velge en pending outbox-rad og deretter oppleve at en annen
worker gjorde raden terminal før `claim()`. Det ga en ubehandlet `ValueError`
i den taperende tråden. Atomisk admission hadde samme kappløpsproblem.

Reviewen innførte:

- `OutboxClaimTerminal` i
  [`outbox.py`](../../remora/enforcement/outbox.py), fortsatt en
  `ValueError`-subklasse, slik at direkte re-claim av terminal rader forblir
  forbudt;
- eksplisitt oversettelse til `ClaimLost` i
  [`admission.py`](../../remora/execution/admission.py);
- felles claim-håndtering i [`service.py`](../../remora/execution/service.py),
  som behandler det normale kappløpet uten å forbruke en grant;
- eksplisitt kontroll av trådunntak i
  [`test_dispatch_worker.py`](../../tests/test_dispatch_worker.py), slik at de
  ikke lenger passerer som bare en advarsel;
- en ny regresjonstest for terminal claim i
  [`test_atomic_admission.py`](../../tests/test_atomic_admission.py).

Regresjonstesten feilet med den opprinnelige `ValueError` før rettelsen og
passerer etter rettelsen.

### Dokumentasjonsavvik og rettelser

| Avvik | Rettelse |
|---|---|
| Livssyklusdokumentasjonen sa at en standalone reconciler fortsatt manglet. | [`execution-lifecycle.md`](../execution-lifecycle.md) beskriver nå `run_outbox_reconciler.py`, planlagt kjøring og krav om durable state. |
| API-referansen sa at ingen produsent fylte `effect`. | [`07-api-reference.md`](../07-api-reference.md) beskriver read-time-projeksjonen fra tenant chain, outbox og effect verification, og at `/v1/assess` beholder standardverdiene. |
| Fire capability-bindinger og boundary-deklarasjonen ble berørt av kodeendringen. | CAP-018, CAP-023, CAP-030 og CAP-031 er re-audited uten endring av status, scope eller caveat i [`capability_register_v1.yaml`](capability_register_v1.yaml) og [`remora-boundaries-v1.yaml`](../interop/remora-boundaries-v1.yaml). |

### Assurance og commits

| Commit | Innhold |
|---|---|
| `e57240a4` | Runtime-rettelser, regresjonstester, dokumentasjon og oppdatert changelog. |
| `e153b01f` | Rebinding av fire capabilities, boundary-summary og code provenance. |

Ingen capability- eller claim-status ble oppgradert som følge av reviewen.

## Del 3: Verifisering og restpunkter

### Grønne kontroller

| Kontroll | Resultat |
|---|---|
| Samlet berørt runtime- og kontraktsuite | 361 bestått, 50 PostgreSQL-hopp. Tidligere utsatte JWT- og OpenTelemetry-tester er inkludert etter installasjon av deklarerte extras. |
| Dokumentasjonsgovernance | 35 bestått. |
| Ruff | Bestått. |
| Mypy | 516 kildefiler uten feil. |
| Dokumentasjonslenker | 2 579 kontrollert, ingen brutte interne lenker. |
| Prose, claims, product truth, provenance, capability og boundary | Bestått. |
| `remora doctor` med `review`-profil | Alle harde krav bestått. |
| CLI-smoketest | En faktisk advisory `assess` returnerte `ACCEPT`. |

### Avgrensninger

- En full kjøring ga 15 510 bestått og 15 feil. To skyldtes manglende isolert
  `cffi`, og tretten skyldtes boundary-rebinding. Alle 15 ble rettet og er
  re-kjørt i den grønne, avgrensede suiten over.
- Et senere forsøk på en ny full kjøring ble stoppet av miljøet med signal
  143. Den siste helekjøringen er derfor ikke rapportert som grønn.
- PostgreSQL-kontrakten er ikke kjørt lokalt uten `REMORA_PG_DSN`.
- Lean og Z3 er ikke kjørt lokalt.
- Dokumentasjonsgaten rapporterer kun pre-eksisterende advisory-advarsler:
  manglende registeroppføring for `docs/site-review.md`, 66 dokumenter uten
  review-dato og README over soft cap.

## Konklusjon

Erlends leveranse er teknisk konsistent og gir et godt grunnlag for videre
formelt arbeid. De umiddelbart anvendbare kontrollene er nå committed som
regresjonstester. Reviewen rettet i tillegg et konkret claim-kappløp og to
dokumentasjonsavvik. Sterkere påstander krever fortsatt refinement-arbeid,
PostgreSQL-kjøring og reproduksjon av Lean og Z3.
