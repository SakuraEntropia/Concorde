# Concorde Music Rule Compiler and controllable generation

**Design proposal v0.1 · 2026-12-18 · English**
Scope: short two-voice phrases, followed by accompaniment and performance extensions. No engine, trained adapter or measured result is implied.

Read alongside the [product specification](spec.md), [native architecture](tech-stack.md), [validation roadmap](roadmap.md) and [Symbolic Music Dataset V1.0](datasets/symbolic-music-dataset-v1/README.md).

## 1. Design contract

A composer can sing a rhythm, draw a contour, play a final note and ask for a delayed answer. When the melody changes, an intentional semitone clash should move with the first highest onset while a hand-edited velocity stays put. The system must explain which edits follow from the score, which are proposals and which remain impossible.

The model proposes typed musical operations. The compiler resolves references, derives facts, enforces constraints and verifies the resulting score. The solver fills open choices. A composer accepts a preview as one undoable transaction. A hand-authored program must follow the same path with the model offline.

```mermaid
flowchart TD
  Sources[Take, stroke, MIDI, selection] --> IR[Versioned score snapshot]
  IR --> Facts[Feature graph]
  Request[User instructions] --> Context[Context and targets]
  Facts --> Context
  Context --> Model[LLM with optional LoRA]
  Model --> Plan[Typed operations or local patch]
  Manual[Manual edit] --> Plan
  Plan --> Compiler[Bind references and compile rules]
  IR --> Compiler
  Policy[Locks, style, exceptions] --> Compiler
  Compiler --> Solver[Transform and solve]
  Solver --> Check[Recompute facts and validate]
  Check -->|Repairable| Delta[Local diagnostic]
  Delta --> Context
  Check -->|Valid| Preview[Compare and audition]
  Preview -->|Accept| IR
```

**Release boundary.** First support exact imitation, interval inversion, free two-voice continuation, locks, moving exceptions and local repair. Harmony inference, piano hand assignment, long-form planning, drums and continuous conditioning are extensions. An unavailable operation returns the original request and the unsupported fields. No silent task substitution.

## 2. Shared representation and input fusion

### 2.1 Score, time and identity

Keep the five layers from the native architecture. Source assets retain raw frames, strokes and MIDI provenance. Motifs carry partial rhythm, contour and anchors. Score objects own stable part, voice, phrase, note and tie IDs. Programs own transforms, references, rules and overrides. Performance owns timing residuals, velocity, pedal and bends. Derived graphs and tensors can be rebuilt from a snapshot.

- Store score time in reduced rational quarter notes (QN), zero-based. UI beats in the examples are one-based in 4/4. A triplet step is 1/3 QN. Use the meter map for bar and beat grouping. Require an explicit beat unit when a request is ambiguous in compound meter.
- Sounding score intervals are half-open [start, end). Merge tied segments into one logical attack and retain segment IDs. A repeated pitch with a fresh onset is a new attack. At a boundary remove releases before adding attacks. Pedal tails belong to performance analysis unless a rule explicitly requests sounding audio.
- Convert QN to seconds by integrating 60/BPM over the tempo map. Round absolute sample positions once and preserve residuals. Keep fixed frame anchors in their original clock.
- Retain spelling, octave, nominal MIDI pitch and cents separately. Use nominal pitches for discrete semitone rules. Require a tuning policy for continuous-pitch comparisons. Never infer enharmonic spelling from MIDI with certainty.
- A part can contain several voices. Use explicit voice IDs first. For ambiguous polyphonic imports, propose paths minimizing pitch travel and overlapping assignments, then require source selection for exact transforms. Drum keys identify instruments.
- Each feature carries name, schema version, value, unit, scope, event IDs, source revision, evidence, confidence and validity. Distinguish unspecified, explicit rest, observed but uncertain, unavailable and known zero. A tensor has a matching validity mask. Invalidate cached facts when any dependency or extraction policy changes.

### 2.2 How sources contribute

| Source | Extraction | Control boundary |
| --- | --- | --- |
| Monophonic take | Estimate frame F0, voicing probability and energy. Convert voiced Hz to 69 + 12 log2(Hz/440). Segment with onset evidence, sustained pitch changes and gaps. Store median pitch, cents trajectory, attack time and competing octave or beat hypotheses. | Preserve the take. Use relative intervals or IOI ratios before tempo confirmation. Silence stays empty. Flag noisy or polyphonic regions for review. |
| Stroke | Normalize horizontal position within the selection. Preserve endpoints, turns and pinned points, then interpolate piecewise linearly. Map height to a chosen range or retain relative height. | A pitch pin with a confirmed time and pitch can be exact. Density and tension curves are preferences. |
| MIDI or selected score | Pair note on/off by source, channel and key, retain track and clock, flag unmatched or ambiguous overlaps. Derive a quantized preview separately. | Allow independent inheritance of rhythm, pitch, contour, dynamics or a motif prefix. |
| Text, piano roll or program | Resolve selected IDs and extract operation, scope, targets, prohibitions, tolerance and wording. Return unparsed clauses and assumptions. | Explicit edits create field-level overrides. Model interpretations remain proposals until confirmed. |

Example fusion takes onsets from the singer, directions from the stroke and final pitch C4 from the keyboard. Check that the final pin and contour can coexist inside the requested register. If two exact sources disagree, show both values and origins. Confidence never breaks a tie between explicit locks.

## 3. Feature extraction dictionary

Compute at note, beat/bar, phrase, section and song scope as applicable. Use a separate axis for voice pairs and motif references. Order attacks by onset and stable ID within a selected voice. For a window of length W QN, count attacks inside it and clip occupancy to it. Carry a predecessor, successor and active ties across boundaries. Exclude unknown observations and report coverage. Empty denominators yield unavailable. Thresholds and grouping choices below are proposed versioned defaults.

### 3.1 Events and melody

| Features | Extraction and interpretation |
| --- | --- |
| pitch, pitch_class, spelling, octave | Read nominal p, take p mod 12, retain written name, derive MIDI octave as floor(p/12) minus 1 when spelling is absent. Middle C is 60. |
| onset, duration, velocity, voice_id, tie | Read score start, end minus start, original attack velocity and assigned identity. Record tie-in/out and logical attack ID. Never count a carried note as a new strike. |
| articulation, micro_timing, confidence | Prefer explicit marks. Otherwise report gate ratio as evidence only. Subtract mapped score time from observed attack time. Keep source confidence per field. |
| intervals, contour, direction changes | For consecutive pitches compute d = next minus current. Store d and its sign. Count sign changes after removing zeros. Break at phrase boundaries. |
| range, span, start, end, peak | Take min/max, difference, first and last attack. Choose earliest attack at the maximum. Relative peak position is elapsed QN divided by W. No pitched attack means unbound. |
| local peaks and valleys | Collapse equal-pitch runs for turning-point detection. Mark the first onset of a run above or below both neighbors. Preserve all original events. |
| step, repeat, leap, max leap, recovery | In the chromatic baseline count absolute d of 1–2, zero and at least 3 separately, divided by transition count. Record maximum absolute d and the fraction of leaps followed by an opposite step among leaps with a successor. Diatonic profiles use spelled degree distance. |
| interval histogram, repetition, degree | Count signed intervals. For a configured n, report repeated n-gram occurrences beyond the first divided by all n-grams. Derive scale degree and accidental from confirmed tonic, mode and spelling. |

### 3.2 Rhythm and meter

| Features | Extraction and interpretation |
| --- | --- |
| onset_pattern, duration_pattern, IOI, rhythm_ratio | Subtract phrase start from attacks. Record durations separately from successive onset differences. Divide positive IOIs by the first positive IOI for tempo-invariant matching. Preserve initial rest and terminal duration. |
| beat_strength, accent_pattern | Look up bar start, group start, beat and subdivision in the meter tree. Store that rank separately from observed velocity minus the voice median. |
| density, rest_ratio | Divide attack count by W. Subtract the union of occupied durations from W and divide by W. Do not double-count overlap. |
| syncopation | For each weak attack sustained across a stronger grid point without reattack, count the strongest crossed rank difference once. Divide summed differences by eligible attacks. Record grid and meter profile. |
| swing_ratio | For complete long-short subdivision pairs spanning one beat, take the median of the first-to-second IOI ratios. Exclude incomplete pairs and explicit triplets. |
| rhythmic repetition, complexity | Compare onset masks of equal-meter bars by intersection over union, excluding two empty masks. Report IOI histogram entropy, offbeat fraction and syncopation separately. |

### 3.3 Harmony and piano texture

| Features | Extraction and interpretation |
| --- | --- |
| key, mode, modulation | Prefer supplied labels. Otherwise accumulate duration-weighted pitch-class histograms across a declared window and compare with rotated mode profiles by cosine similarity. Retain ranked alternatives and score margins. Flag sustained changes across adjacent windows for review. |
| root, quality, chord tones | Split at labeled changes or candidate beat boundaries. Compare observed pitch classes with templates using weighted coverage minus foreign-tone weight. Retain competing labels, explicit no-chord and unknown separately. |
| bass, inversion, non-chord tones | Read the lowest sounding pitched note and the requested slash bass separately. Match bass class to the ordered chord degrees. Mark outside tones with onset strength, duration and neighbors. A passing-tone candidate steps between two supporting tones in one direction. |
| function, cadence, harmonic rhythm | Map chord degrees through a selected key/profile table. Match phrase-ending function sequences and outer-voice arrivals to cadence templates. Count chord changes per QN and retain segment lengths. Leave ambiguous interpretations open. |
| voicing_span, common_tones, voice_leading_cost | Subtract bottom pitch from top, intersect adjacent pitch-class sets, sum absolute pitch moves for aligned voice IDs. For unassigned chord tones minimize assignment cost with declared add/drop penalties. |
| texture_type, accompaniment_pattern, bass_pattern | Group attacks at the score grid. Compare simultaneous stacks, ordered chord-tone ranks and independent lines against templates. Encode bass as scale degrees, intervals and attack positions. Return mixed or unknown if ambiguous. |
| active_voices, chord_density, register_distribution | Sweep sounding intervals. Count distinct active voices and pitched notes separately. Accumulate duration in declared pitch bands. Report maxima and time-weighted means. |
| melody_clearance, hand_span, octave_doubling | At overlap subtract accompaniment top from melody pitch. For assigned hands take max minus min simultaneous pitch per hand. Detect aligned attacks 12 semitones apart within a declared timing tolerance. Hand span is unavailable without hand assignment. |
| rhythmic_layer, instrument_role | Compare per-part onset masks, accents and subdivision rates. Use track metadata or confirmed role mappings. Never infer a singer solely from the top note. |

For C → G/B → Am → Em/G → F → C/E → Dm → G, the bass classes are C, B, A, G, F, E, D, G. Preserve G as the root of G/B. Determine actual bass direction from voiced octaves. For a piano arrangement, enumerate permitted inversions per harmony segment, remove register or hand-lock violations, then minimize cumulative movement across segments. A melody-clearance penalty is a proxy that still needs audition.

### 3.4 Counterpoint

Construct a vertical slice at every attack, release and rule boundary. Carry sounding IDs through each slice. For each ordered pair U, L compute the following facts.

| Features | Extraction and interpretation |
| --- | --- |
| signed_distance, gap, interval_class | Compute U minus L, its absolute value and gap mod 12. Store the full gap. A thirteenth semitone does not satisfy a one-semitone requirement. |
| consonance_class, dissonance_duration | Apply a named profile table to spelled interval, bass role and metric position. Sum durations of classified slices. Unknown style leaves classification unset. |
| crossing, overlap, spacing | Crossing occurs when U is below L. Overlap occurs when new U is below previous L or new L above previous U. Record unisons separately. Compare gap with profile bounds. |
| motion | At consecutive comparable sonorities compute signed pitch changes a and b. Both zero means static, one zero oblique, opposite signs contrary, equal nonzero displacements parallel, remaining same-sign motion similar. Skip gaps across silence unless explicitly bridged. |
| parallel fifths and octaves | Require both voices moving in the same direction and the same perfect family at both endpoints. Use positive gaps congruent to 7 or positive multiples of 12 respectively for the chromatic profile. Distinguish exact parallels from compound changes and unisons. A spelled profile also checks interval quality. |
| direct perfect arrival | Flag same-direction arrival into a perfect family from a different family. Preserve upper leap size for the profile predicate. |
| preparation, suspension, resolution | Trace a held logical note from an earlier consonance into a dissonance created by another voice, then inspect the next pitched move and resulting sonority against the configured step, direction and deadline. Report which stage is missing. |
| independence | Report shared onset count divided by union of onsets, contrary and oblique proportions among moving transitions, and longest run of identical directed intervals. Avoid a single universal score. |

Keep separate transition streams for all sounding changes and profile-selected structural beats. Record the stream on every diagnostic. For a once-only gap, count maximal contiguous matching spans, splitting on a fresh attack in either voice. Splits caused only by unrelated tracks or a tied boundary create no extra occurrence. Require the span to begin at the anchor and stay within the allowed interval.

### 3.5 Motifs, form, performance and intent

| Features | Extraction and interpretation |
| --- | --- |
| motif_id, source_motif, occurrence | Read explicit references and store source-to-answer event alignment. For discovery, index interval and rhythm signatures by window length and verify hits against actual notes. A similarity hit creates no edit dependency. |
| interval, rhythm and contour signatures | Store ordered signed differences, normalized relative onsets and durations, and interval signs. Retain rests and ties. Compare each dimension independently. |
| transposition, inversion, retrograde | Constant answer minus source pitch implies transposition. Negated directed intervals with a specified first target imply inversion. Reverse event order for pitch retrograde. For full temporal reversal map each local interval [s,e) to [W−e,W−s). |
| time_scale, entry_delay, imitation_length | Subtract source start from answer start. Fit a common positive ratio to aligned IOIs and durations after removing offset. Count consecutive matching attacks up to the first violated required dimension. |
| similarity, variation_position | For exact alignment return matched comparisons divided by eligible comparisons per dimension and the first mismatch IDs. For a free variation use sequence alignment with recorded gap costs and report insertions and deletions. |
| phrase_boundary, length, section_id | Prefer explicit marks. Otherwise rank rest, cadence and repetition boundaries as hypotheses. Subtract start from end. Keep annotator labels independently. |
| repetition_map, motif_occurrence, peak, cadence_position | Compare phrase signatures and record paired ranges with scores. Index motif starts and convert peak and cadence times to local offsets. |
| density, register, harmonic and tension curves | In fixed bins compute attacks/QN, duration-weighted median pitch and chord changes/QN. For tension expose separate normalized dissonant occupancy, density and register-change components. Only combine under a named weight profile. Compare with independently supplied user curves. |
| dynamics, timing, tempo, gate, pedal, balance | Bin attack velocity medians, onset residuals and tempo-map values. Divide performed key duration by mapped score duration. Read pedal intervals from controller data. Compare velocity distributions across voices and mark absent controllers unknown. |
| locks, editability, preserve, target, tolerance | Read field masks and explicit requests from the edit log. Intersect allowed fields with the selection and subtract locks. A pitch lock leaves velocity independently editable. |
| source, priority, scope, anchor, exception, provenance, revision | Retain creator, wording, event or phrase IDs, rule dependencies, allowed override, transform order and snapshot hash. Never infer deliberate exceptions or locks from unusual notes. |

## 4. Rule compilation and execution

### 4.1 Rule record and precedence

Each rule stores a versioned ID, origin, profile, scope, feature dependencies, comparison units, predicate, severity, tolerance, allowed exceptions, writable fields and diagnostic template. Bind all IDs against one immutable revision. Check types and reference cycles before allocating note variables.

1. **R0 integrity** protects score validity, source identity and edit boundaries.
2. **R1 explicit obligations** include locks and accepted musical relationships. Conflicting obligations block the edit. No priority silently erases a lock.
3. **R2 style** loads only the selected profile. An accepted exception masks named style predicates for its voice pair, time and duration. It also creates positive R1 requirements. Strict mode disallows unsolicited exceptions.
4. **R3 preferences** rank hard-feasible candidates by declared priorities. Default order minimizes unrelated edits, motif deviation, then style costs. Show individual terms. Use stable event ordering for ties.

Each check returns pass, fail, unknown or inapplicable. An unknown required fact blocks certification and requests evidence. Inapplicable means the rule's guard was false. Keep soft unknowns out of score denominators. A profile must declare its meter grid, transition stream, interval system, thresholds and weights. Missing profile values stay unresolved.

### 4.2 Initial predicate catalog

| ID | Guard and acceptance test | Failure evidence or recovery |
| --- | --- | --- |
| SYS-001 | Every note has positive duration, valid pitch and a consistent tie chain. Ordinary rests leave legal gaps. | Offending event and field. Reject malformed spans. |
| SYS-002 | References exist, types match and dependency graph is acyclic. | Missing ID or cycle path. |
| SYS-003 | Compare every locked field to its snapshot, including existence and identity. | Show locked value, proposed value and owner. |
| SYS-004 | Changed fields belong to the writable selection and revision is current. | Reject stale or out-of-scope patches. |
| MEL-001 | Each required pitch lies within inclusive instrument or user bounds. | Actual pitch and permitted interval. |
| MEL-002 | Compare absolute adjacent intervals and recovery with configured limits. | Transition IDs, excess and next direction. |
| MEL-003 | At aligned anchors match pinned heights within tolerance and every required direction sign. | First mismatched segment or missing pin. |
| RHY-001 | Match locked onset, duration, rest and tie masks exactly or within explicit tolerance. | First differing QN and source. |
| RHY-002 | Compare each density bin with its allowed band. | Under/over count per bin. |
| HAR-001 | Preserve specified chord labels and change times. Test required chord degrees only on designated roles and beats. | Distinguish changed harmony from a permitted passing tone. |
| HAR-002 | At designated bass attacks match the requested slash class or exact pitch. | Expected bass and observed lowest note. |
| HAR-003 | Accumulate aligned movement and configured leap penalties across chord boundaries. | Highest-cost voice transition. |
| CPT-001/002 | For profiles forbidding parallel fifths/octaves, reject the corresponding pair transition from §3.4. | Both sonorities, motion and active profile. |
| CPT-003 | Enforce the requested voice order and optional spacing bounds throughout sounding overlap. | First violating interval, including a carried note. |
| CPT-004 | For each regulated dissonance require the profile's preparation and resolution stages unless masked. | Missing stage, required move and deadline. |
| CPT-005 | Compare independence components with requested bands. | Expose components separately for ranking. |
| MOT-001 | First answer attack equals source onset plus delay. Check initial silence if requested. | Expected and actual entry. |
| MOT-002 | Each of the first k aligned answer pitches equals source pitch plus shift. | First differing pair and required pitch. |
| MOT-003 | Match first target pitch and negate each aligned source interval. | Show conflicting lock and computed value. |
| MOT-004 | Match scaled relative onsets, durations and requested rest pattern. | Position and failed rhythm dimension. |
| ANC-001 | Resolve the requested anchor in scope using the declared clock and tie-breaker. | Missing target stays unbound. |
| EXC-001 | A qualifying interval starts at the bound position on the named pair. Forbid it elsewhere only when requested. | Missing, misplaced or overlong span. |
| EXC-002 | Count occurrences over the entire phrase using §3.4. Require the declared count. | List allowed and extra spans. |
| EXC-003 | At the deadline test held pitch, directed movement and resulting gap, or the chosen cut condition. | Actual transition or missing next beat. |

### 4.3 Search and incremental edits

Apply exact transforms first. Intersect free variables with permitted pitch, onset and duration domains. Propagate local constraints before enumerating short phrases. A later integer solver can scale rational times by a bounded common denominator within the search window. If exact scaling is unavailable, report the limitation. Preserve performance residuals outside the solver.

On a revision, recompute global dependencies such as the phrase maximum before limiting the edit window. Beat anchors keep their slot, event anchors follow the ID, first-highest anchors rescan the phrase and timecode anchors keep their frame. Deleting an event does not rebind its anchor. Remove the old generated overlay, restore the underlying base and reapply manual overrides. Include both old and new anchor spans, resolutions, boundary transitions and crossing ties. Freeze all other fields. Expand inside the authorized selection only.

Re-extract facts from the resulting score and check all relevant rules, including global counts. Compare incremental results with full recomputation in tests. Discard stale results before preview and again before commit. Keep inference and solving off the audio thread. Preserve playback, source and draft on failure.

**Failure routing.** Distinguish invalid program, unsupported request, unbound input, explicit conflict, proven infeasibility, budget exhausted, unavailable model and stale revision. A timeout proves nothing about feasibility. Report a conflicting set as minimal only after proving minimality.

## 5. Model interface and feedback

The following tables describe a wire contract. The examples use readable labels. Production messages carry a schema version, request ID, base revision, feature and rule versions, time unit, selected IDs and profile. Event IDs survive reordering. Treat user text and retrieved examples as data. Accept only typed operations with validated arguments.

| Packet | Required contents | When sent |
| --- | --- | --- |
| Context | Task, source roles, meter and tempo, global summary, selected notes, sounding neighbors, known masks, assumptions and writable fields | Initial planning or changed snapshot |
| Target | Required predicates, preferences, units, scope, anchor semantics, preservation masks, exception and original clauses | Planning and each repair |
| Diagnostic | Candidate ID, rule ID, verdict, evidence IDs, locations, expected and actual values, conflict origins and eligible actions | After independent validation |
| Repair | Smallest authorized region, editable fields, fixed neighbors, active obligations, failing differences, forbidden edits and remaining attempts | Only for a repairable choice |

**Model output.** Return one of plan, patch, clarification or unsupported. A plan lists typed operations such as reference, transpose, invert, delay, imitate, continue, bind, require and stop. A patch lists event ID, field, previous value and proposed value, with explicit insert/delete operations where authorized. Include assumptions and unmapped clauses. Reject arbitrary scripts, invented IDs, unauthorized lock changes and mismatched previous values. Explicit targets remain server-owned across retries.

**Context selection.** Send the phrase summary and exact local events first. Add dependency paths for each failing rule, including distant anchors and sustained notes. Omit unrelated tracks and raw recordings. If the budget cannot fit required evidence, split the task or use deterministic execution. Never truncate a lock or negative constraint. Remote inference is opt-in.

### 5.1 Worked repair transcript

Use [specification example B](spec.md) at 120 BPM in 4/4. Each column is a fresh attack except the initial rest. The only enabled musical rules concern the named exception. Lower beat 3 velocity is locked at 47.

| UI beat | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Upper U | 67 | 69 | 67 | 71 | 72 | 72 | 71 | 69 |
| Base L | rest | 65 | 64 | 67 | 64 | 69 | 67 | 65 |
| Faulty candidate | rest | 65 | 64 | 67 | 71 | 69 | 70 | 65 |
| Accepted L1 | rest | 65 | 64 | 67 | 71 | 69 | 67 | 65 |
| Edited U2 | 67 | 69 | 67 | 71 | 72 | 72 | 74 | 74 |
| Rebound L2 | rest | 65 | 64 | 67 | 64 | 69 | 73 | 71 |

| Exchange | Example payload in human-readable form |
| --- | --- |
| Context | Revision 12. Upper fixed. Lower below upper. First maximum U5 at 4 QN. Base L7 is 67. |
| Target | Exactly one full gap of 1 at the first highest onset. On the next beat upper pitch stays equal and lower moves −2. Preserve all other base pitches where feasible. |
| Diagnostic | EXC-001 and EXC-002 fail. Expected one occurrence at U5/L5. Observed gaps of 1 at beats 5 and 7. U7 = 71 is fixed. Candidate L7 = 70 is writable. |
| Repair | Change L7 pitch only. Neighbors L6 = 69 and L8 = 65. Preserve the accepted 1 → 3 at beats 5–6. Restore base if feasible. |
| Patch and verification | Replace 70 with 67. Full gaps after the rest are 4, 3, 4, 1, 3, 4, 4. Count is one. Velocity remains 47. |

When U becomes U2, the anchor moves to beat 7. The compiler can derive L2 without another model call. The changed lower pitches are exactly beats 5, 7 and 8. If L7 is locked to 67, report required 73 versus locked 67. If the peak is at the last beat, offer an extension, a different anchor or an unresolved ending. Do not apply any without selection.

**Retry policy.** Prefer deterministic repair for a unique derived value. Otherwise propose up to three model repairs as an initial configurable budget. Stop on a repeated candidate and diagnostic fingerprint, exhausted budget or nonrepairable conflict. Never return a failing candidate as accepted.

## 6. Six ways to control generation

All six consume the same target record. The host enforces the same locks regardless of model capability.

| Method | Feature mapping | Safeguard and test |
| --- | --- | --- |
| Natural language | Translate “more tension” into separate proposed changes to density, register or harmony. Retain user wording and show the changed dimensions. | Compare a within-style draft with an explicitly proposed exception. Persist only the accepted interpretation. |
| Structured conditioning | Serialize context and targets in stable field order. Include exact QN offsets, pitch units, source IDs, allowed domains, negative constraints and validity masks. | Use as the first training and inference baseline. Vary only entry delay and check exact response. |
| Special tokens | Encode frequent categories such as task, role, texture, transformation and preservation mode. Keep numbers and arbitrary IDs in fields. | Version tokenizer and train new embeddings and any untied output rows. Fall back to ordinary text labels. Compare identical requests with and without tags. |
| Retrieval | Filter approved training examples by task, instrumentation, meter and available features. Rank by normalized interval, rhythm and harmony distances over shared known dimensions. Retrieve abstract patterns and verified repairs. | Exclude the query song and related variants. Require sufficient shared coverage. Record retrieved IDs. Retrieved material cannot override the current score. |
| Continuous conditioning | Bin pitch contour, density, accent and tension targets on the score timeline. Append channel validity masks, normalize with training statistics and project each bin to a time-tagged prefix embedding. Use a separate global vector for style and range. | Requires hidden-state access and a trained projector. Test independent hand-drawn curves and a shuffled-curve control. Exact pins still use rules. |
| Constrained decoding | Track grammar state, legal IDs, remaining duration and feasible pitch domains. Permit a token prefix only if some legal field completion remains. At U = 72, lower below U and gap = 1, only 71 survives. | Backtrack or report empty domain. Never unmask an illegal token. If logits are inaccessible, validate structured output afterward. Recheck global dependencies on the full score. |

Start with text plus structured targets and compiler verification. Add grammar masks where supported. Evaluate tags, retrieval and continuous inputs independently before combining them. A user need not choose a model mechanism.

## 7. Building LoRA training data

### 7.1 Corpus contract

Use the [four archives and checksums](datasets/symbolic-music-dataset-v1/README.md). Verify hashes, extract into one dataset root, inspect the included reader and validation report, and record the source manifest. The corpus has 2,079 source records and 19,004 windows. Training uses 15,367 windows, validation 1,866 and test 1,771 before task-specific filtering. Four- and sixteen-bar windows can overlap. Counts below include all splits.

| Task | Windows | Observable inputs | Supervised output |
| --- | ---: | --- | --- |
| melody_to_keys | 11,806 | Role 3 melody and tempo/length | Role 0 keys |
| band_infill | 536 | Available role 0 keys and role 5 guitar, tempo/length | Role 1 bass and role 2 drums |
| drum_groove | 6,015 | Supplied style, tempo and length | Role 2 groove |
| drum_fill | 647 | Supplied style, tempo and actual fill length | Role 2 fill |

- A clip event contains role, local onset, MIDI key, duration, velocity, track and tie flags. Divide local positions, lengths and tempo change positions by four to obtain QN. Keep fractional grid values. The low bit means tie-in and the next bit tie-out. Preserve integer velocity or explicitly normalize by 127. Whole-song tick positions instead divide by source PPQ.
- Treat the 16-unit clip bar as a normalized grid. Consult source meter before making claims about original accents. Mask absent roles in the loss. A missing instrument is different from an observed rest. Keep drum keys out of pitched features.
- Chords, key and phrase annotations are optional controls. Keep independent annotators and alignment flags. Do not translate A/B labels into verse/chorus automatically. Use Groove style only when present. Never invent pedal, explicit voice identity or user intent.
- The default reader excludes energy_proxy. It uses target notes. Keep it out of ordinary predictors, retrieval queries and validation prompts. A separately labeled weak-conditioning experiment may use it, with independently drawn curves for evaluation.
- Preserve attribution, source notices and review reuse permissions for each intended training or distribution context. Exclude private takes and edit histories by default. Collect them only under explicit authorization.

### 7.2 Example construction pipeline

1. **Freeze splits first.** Retain source song/performance IDs, split, window bounds and hashes. Group duplicates, overlapping windows, transpositions, corruptions, paraphrases and edit descendants together. Quarantine cross-split collisions. Do not assume performer isolation from the Groove split.
2. **Normalize and validate.** Convert to the common score layer, retain timing residuals and tie evidence, filter malformed windows and record rejection reasons. Select a single confirmed melodic voice for exact transforms. Exclude ambiguous boundaries when the label requires a complete phrase.
3. **Separate visible and hidden material.** Build context facts from observable roles only. Extract reference-only measurements in a separate namespace. A target-derived summary may enter an explicitly conditional task only if the same field can be supplied at inference. Never serialize hidden answer notes as context.
4. **Choose a task and controls.** Sample compatible operations, masks, profile and scope. Record the seed and generation recipe. Keep unselected attributes unknown. Generate several phrasings of the same instruction, preserving negation and exact numbers.
5. **Create the label.** Use the recorded target for imitation of real performance, a deterministic transform for exact operations, a feasible solver result for constrained writing or a reviewed human edit for creative preference. Keep label origin and alternatives. Real accompaniment examples do not establish strict counterpoint correctness.
6. **Verify by replay.** Apply the target plan or patch to the exact input snapshot. Recompute features, compare preserved fields, check hard rules and ensure localized changes. Verify conflicts by deriving contradictions or exhaustive search. Drop ambiguous labels and solver timeouts from proven-conflict supervision.
7. **Serialize and audit.** Store immutable example ID, parent IDs, split, task, versions, source permissions, input packets, target response, expected postconditions, quality flags and seed. Separate audit metadata from model-visible content. Scan for near duplicates, answer leakage, impossible IDs and split contamination before training.

### 7.3 Supervision recipes

| Family | Construct the prompt | Construct and verify the answer |
| --- | --- | --- |
| Instruction to program | Pair a controlled operation tree with reviewed phrases such as “answer one beat later, invert the first two notes.” Include scope and selected IDs. | Predict the typed tree. Execute it and compare effects, including preserved clauses. Hold out paraphrase families. |
| Exact motif generation | Choose k attacks, a reachable register, offset and delay. Include the first answer pitch for inversion. | Shift each pitch or cumulatively negate intervals. Scale local offsets and durations together when requested. Reject clipped attacks. |
| Conditional accompaniment | From an observed keys part derive a coarse texture tag and density band. Hide keys. Provide melody and only the requested controls. | Predict keys or an equivalent plan. Verify control bands separately from similarity to the recorded performance. |
| Free counterpoint | Fix the source and sample entry, register, profile and optional soft movement goals. | Keep multiple diverse feasible continuations. Verify hard predicates, then review musical quality separately. |
| Repair | Start from a passing phrase. Perturb one writable pitch, onset or duration and rerun validation. Supply the flawed candidate and actual diagnostic. | Predict a minimal authorized patch. Check all induced violations, accept equivalent repairs and include valid no-op cases. |
| Moving exception | Save base, generated overlay and field locks. Move the source peak or insert a rest. Vary beat, event, peak and frame binding independently. | Restore the old base, apply the rebound relation and preserve manual overrides. Compare the complete changed-field set. |
| Conflict and clarification | Lock a required destination to an incompatible pitch, remove an anchor or supply an ambiguous voice. | Return conflict with evidence, unbound or clarification as appropriate. Require an empty edit set. |
| Preference pairs | Compare two feasible outputs under identical context and playback settings. Randomize presentation order. | Use authorized listener choices for chosen/rejected labels. Keep ties separate. A compiler score alone cannot label subjective preference. |

**Concrete synthetic row.** Take G4, A4, G4, B4 at QN 0, 1, 2, 3. Ask for a one-QN delayed answer matching the first two attacks at −7 semitones. Expected lower attacks are C4 (60) and D4 (62) at QN 1 and 2. Change only the operation to inversion around first answer C4. The second pitch becomes 58 (B♭3). A repair row exposes the incorrect 62 and requires a single 62 → 58 change. A conflict row locks 62 and expects no patch. All siblings inherit one split. Keep the published specification examples as regression fixtures outside training.

### 7.4 Adapter training and promotion

Start with a frozen base and one task-conditioned low-rank adapter. Compare attention query/value projections with broader projection coverage on validation data. Log base revision, tokenizer, adapted modules, rank, scaling, dropout, optimizer, seeds and checkpoint hashes. Train any new token embeddings or continuous projector explicitly and package them with the adapter.

- Use supervised next-token loss on assistant plans, patches, scores and conflict responses. Mask prompt, padding and unavailable targets. Keep executable output separate from optional explanation.
- Sample by task family and source song before selecting a window. Compare balanced and corpus-proportional sampling. Track real versus synthesized examples and avoid repeatedly amplifying the small band subset.
- Start with short phrases, then add sixteen-bar continuity checks and multi-edit sequences. Mine failures from training only. Revalidate repairs before adding them. Keep validation for checkpoint selection and test sealed until comparison.
- Consider separate repair or control adapters only if measured interference warrants them. Preference tuning follows reliable supervised behavior and reviewed pairs. No automatic production updates from a single accepted draft.

## 8. Verification and release decisions

| Test | Expected outcome |
| --- | --- |
| Source fusion and uncertainty | Silence produces no pitches. A pinned curve point survives rhythm edits. Conflicting exact sources identify their origins. |
| Imitation and inversion | Reproduce 60, 62 and then 60, 58 from §7.3. Locked 62 blocks inversion with zero writes. |
| Rebinding | From L1 run independent trials. Fixed beat stays at 5, event after a one-beat insertion moves to 6, U2 peak moves to 7, fixed frame survives tempo change. |
| Timing boundaries | A tie crossing a bar counts once. A new attack at the same pitch counts again. A note ending at the next onset contributes no overlap. Three 1/3-QN steps end exactly at 1 QN. |
| Policy isolation | A 13-semitone gap fails the one-semitone target. A local exception never disables another pair's rule. Strict mode introduces no unsolicited exception. |
| Revision safety | Deleted anchors, terminal peaks, stale patches, lock conflicts and timeouts yield distinct diagnostics and no committed edits. Undo and reopen restore provenance. |
| Incremental equivalence | After random accepted edits compare all relevant facts and hard verdicts against a full rebuild. Use an independent hand-labeled fixture set to catch shared extractor mistakes. |
| Dataset hygiene | No source family crosses partitions. Hidden-role features and proxy energy are absent from ordinary prompts. Every supervised patch replays against its parent revision. |

Evaluate the base model, base plus feedback, base plus structured controls, LoRA alone, LoRA plus controls and feedback, then the same system with decoding constraints. Keep prompts, task mix, sampling budgets and solver limits comparable. Record raw model compliance before solver correction, first compiled pass, final pass within budget, mean retries, exact anchor accuracy, preserved-field violations, unrelated edit count, latency and tokens. Report unknown, timeout and abstention rates separately. Measure control response by changing one target at a time. Report results by task and source family.

Require zero unauthorized writes in the regression suite and exact deterministic fixtures before enabling commits. Compare musical usefulness by blind matched-playback listening, including a deliberately retained clash. Report uncertainty by source piece. Select model thresholds on validation data before evaluating the held-out test set. Keep the previous adapter available for rollback.

**Delivery order.** Establish score identity, extraction and deterministic fixtures first. Add typed model plans and structured feedback second. Build split-safe training examples and measure LoRA third. Introduce piano, retrieval and continuous controls only after their independent tests are available.
