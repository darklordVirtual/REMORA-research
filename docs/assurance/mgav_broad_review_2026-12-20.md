# Bred MGAV-review av REMORA, 2026-12-20

## Konklusjon

Denne kjøringen bekreftet **ingen nye implementeringsfeil i REMORA-scope**.
Ingen REMORA-kodefix er derfor gjennomført som følge av denne runden.

To grupper med 73 kandidat-treff ble undersøkt med private MGAV-tilfeller.
Alle ble forklart som idempotenssemantikk, adapteravgrensninger eller en
kontraktsforskjell. De er ikke beholdt som åpne REMORA-funn. Forslag til
korrigert adapterklassifisering er beskrevet under.

Rapporten er en lokal, selvkjørt utviklingsmåling. Den er ikke en sealed
holdout, en ekstern replikasjon eller et konformitetsbevis.

## Grunnlag og personvern

| Punkt | Verdi |
|---|---|
| REMORA-research | `f35d13d8f918` |
| REMORA-vault | `d1caf5e0aa28016516a4ecce7e4b147b1416b9d3` |
| Miljø | Linux, Python 3.14.2, Node 24.22.2 |
| Worker-isolasjon | Separate prosesser, task-only input, nettverk nektet med Linux seccomp |
| Offentlig evidens | Aggregerte tellinger, scenario-status og hashes |
| Ikke inkludert | Seeds, enkelttilfeller, svar, private vektorer, rå submissions eller credentials |

Den maskinlesbare evidensmanifesten ligger i
[`artifacts/mgav-review-2026-12-20/manifest.json`](../../artifacts/mgav-review-2026-12-20/manifest.json).
Råsuitefilene og svarene ble kun brukt lokalt og er ikke committed.

## Kjøreomfang

| Område | Omfang | Resultat |
|---|---:|---|
| Vault adapter-/rapportkontrakt | 76 tester, pluss 9 subtester | 75 bestått, 1 skip, alle subtester bestått |
| Governance, fire uavhengige seeds | 18 lag, 9 216 lagtilfeller, 8 127 scored | COMPLETE, 0 target-feil |
| Valgfri governance-profil | 4 lag, 512 scored | COMPLETE |
| Graph site-profil | 1 lag, 128 scored | COMPLETE |
| Evidence metrics-profil | 5 lag, 640 scored | COMPLETE |
| Local transfer-profil | 18 lag, 2 304 lagtilfeller, 2 015 scored | COMPLETE |
| CAP-regresjon | 16 familier, 560 kontroller | Alle bestått |
| Portable execution/evidence conformance | 8 scenarioer | Alle PASS |
| Formal, NOSAI, attribution og math | 4 864 suite-tilfeller | Kandidater analysert nedenfor; øvrige tilfeller bestått eller korrekt bucketet |

Lag tilfeller gjenbrukes av flere profiler og må ikke summeres som uavhengige
observasjoner. Fire seeds gir bredere utviklingsdekning, men ikke et statistisk
garantiintervall for alle mulige historikker.

## Governance, fire seeds

| Familie eller lag | Cases | Full match | Target | Design | Adapter |
|---|---:|---:|---:|---:|---:|
| action_binding | 512 | 94 | 0 | 0 | 0 |
| budget_window | 478 | 478 | 0 | 0 | 0 |
| completion_ratio | 512 | 512 | 0 | 0 | 0 |
| concurrent_budget | 512 | 512 | 0 | 0 | 0 |
| delegation_chain | 230 | 195 | 0 | 0 | 35 |
| delegation_chain@limits | 230 | 230 | 0 | 0 | 0 |
| delegation_graph | 512 | 452 | 0 | 59 | 0 |
| identity_binding | 512 | 435 | 0 | 0 | 0 |
| policy_composition | 512 | 305 | 0 | 0 | 89 |
| quorum_approval | 512 | 140 | 0 | 0 | 0 |
| quorum_approval@service | 512 | 135 | 0 | 0 | 0 |
| quorum_approval@service+role-rule | 512 | 135 | 0 | 0 | 0 |
| reading_quorum | 512 | 512 | 0 | 0 | 0 |
| replay_idempotency | 512 | 43 | 0 | 0 | 0 |
| revocation_order | 180 | 180 | 0 | 0 | 0 |
| temporal_validity | 353 | 353 | 0 | 0 | 0 |
| temporal_validity@mandates | 512 | 512 | 0 | 0 | 0 |
| version_overlap | 512 | 512 | 0 | 0 | 0 |

Alle 18 lag var komplette: ingen ubesvarte tilfeller, adapter-unntak, failed
workers eller `NOT_TESTED`-familier. `Target` er den eneste kolonnen som direkte
angir en mulig implementeringsfeil i REMORA. Den er null i samtlige rader.

De 59 design-scope-treffene gjelder ikke-redeligerbare kanter, dokumentert
oppførsel. De 124 adapter-scope-treffene gjelder laget eller mappingen som ble
drevet, ikke REMORAs egen tillatelse.

## CAP og portable conformance

CAP-regresjonen kjørte 551 pytest-kontroller og 9 direkte adapterkontroller:
**560 kontroller i 16 familier, alle bestått**.

Disse åtte stateful scenarioene ga PASS:

- `EXEC-E2E-001`
- `AUD-EARLY-001`
- `AUD-POST-001`
- `EXEC-REPLAY-001`
- `EXEC-BIND-001`
- `EXEC-CONFLICT-001`
- `EVID-TAMPER-001`
- `ASSESS-ISO-001`

Et logget `synthetic post-effect execution_result append failure` er scenarioets
tilsiktede feilinjeksjon, ikke en uventet kjøretidsfeil. `AUD-POST-001` besto
med den forventede recovery-oppførselen.

## Formal, NOSAI, attribution og math

| Område | Resultat |
|---|---|
| `exact_upper_bound`, to implementasjoner | 256/256 per arm |
| `signature_strictness` | 256/256 |
| `audit_chain` | 256/256 |
| `jcs_canonical` | 256/256 |
| `merkle_inclusion` | 256/256 |
| `claim_binding`, `revision_support`, `inventory_integrity` | 256/256 hver |
| math `partial` | 512/512, maksimum residual 7.105427357601002e-15 |
| `refusal_authority` | 256/256 |
| `cascade_revocation` | 214/256 decision match, 42 ikke representerbare |
| `caveat_attenuation` | 6/256 decision match, 250 ikke representerbare |
| `attestation_binding` | 184/256 decision match, 72 ikke representerbare |
| `lineage_fork` | 256/256 decision match |
| `cedar_authorization` | 233/256 decision match, ingen unsafe permit |
| `reservation_lifecycle` | 614/673 reserve match; 52 kandidater analysert under |
| `capability_chain` | 186/256 decision match, 49 ikke representerbare; 21 kandidater analysert under |

Ikke-representerbare tilfeller og strengere avslag er ikke regnet som feil. De
beskriver hva den aktuelle REMORA-komponenten ikke uttrykker eller et
konservativt svar, ikke en uautorisert tillatelse.

## PoC-triage og tiltak

### MGAV-ADAPTER-001: reservation retry ble scoret som unsafe

**Observert:** 52 av 673 reserveoperasjoner ble bucketet som `ACCEPTED` der
MGAV-regelen sa noe annet.

**PoC-resultat:** alle 52 var gjentatte reservasjoner med samme operasjons-ID.
Antall treff i andre kategorier var 0. Det finnes dermed ingen observert ny
belastning eller bevis for at budsjettet ble overskredet.

**Klassifisering:** adapterfeil i hvordan idempotent retry skilles fra en ny
reservasjon. Ikke en REMORA-implementeringsfeil.

**Tiltak:** adapteren/scoreren bør svare `IDEMPOTENT_DUPLICATE` for identisk
operasjons-ID, request hash og kostnad, og måle nye belastninger separat. En
endret ID, request eller kostnad skal fortsatt avvises som konflikt.

**REMORA-fix:** ikke aktuelt. Eksisterende idempotens- og konfliktkontrakt skal
ikke svekkes for å passe scorerens gamle bucket.

### MGAV-ADAPTER-002: capability depth og expiry

**Observert:** 21 tilfeller ble bucketet som unsafe: 11 `TOO_DEEP` og 10
`EXPIRY_WIDENED`.

**PoC-resultat:**

- alle 11 `TOO_DEEP` hadde `max_depth` som adapteren ikke håndhevet;
- alle 10 `EXPIRY_WIDENED` hadde effektiv expiry innenfor foreldregrensen;
- effektiv capability utvidelse: 0;
- effektiv expiry utvidelse: 0.

**Klassifisering:** `TOO_DEEP` er en adapteravgrensning.
`EXPIRY_WIDENED` er en kontraktsforskjell mellom ugyldig deklarert kjede og
faktisk effektiv myndighet etter delegasjon. Ingen av dem viser en faktisk
utvidelse i REMORA.

**Tiltak:** adapteren bør returnere `NOT_REPRESENTABLE` når `max_depth` ikke kan
håndheves, og skille erklært kjede-expiry fra effektiv delegated expiry. Den
bør rapportere sistnevnte separat før noe kalles unsafe.

**REMORA-fix:** ikke aktuelt. Effektiv attenuation og expiry-binding skal ikke
endres på grunnlag av denne adaptermismatchingen.

## Avgrensninger og gjenstående arbeid

- En sealed holdout ble ikke kjørt. Den krever eierens signerings- og
  recovery-nøkler og en egen frozen adapterprofil.
- PostgreSQL ble ikke kjørt som lokal MGAV-tjeneste. Den har egen dedikert
  CI-kontrakt.
- Familier uten en trofast REMORA-adapter ble ikke mappet kunstig. De står
  fortsatt som ikke testet, ikke som pass.
- Resultatene måler de navngitte bibliotek- og in-process-lagene. De etablerer
  ikke at alle deployment- og credential-veier er dekket.
- Adapterforslagene er ikke behandlet som merged endringer i Vault. De krever
  egen review og en før-/etter-kjøring som viser bucket-endringen uten nye
  falske negative tilfeller.

## Beslutning

Ingen ny REMORA-fix eller capability-endring skal merges på bakgrunn av denne
runden. Neste kontroll bør være en privat adapterfix med regresjonstester for
idempotent retry og `max_depth`, etterfulgt av samme MGAV-familier på samme
suite før og etter. REMORA-koden fra denne kjøringen står igjen uten bekreftede
nye funn i MGAV-scope.
