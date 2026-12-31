# Golden eval labeling protocol

`evals/golden.jsonl` is the Week 21 retrieval and decline set. It is separate from `eval/alarms.yaml` (v0.1) and `eval/tasks.yaml` (v0.2).

## What a row contains

Each line is one JSON object:

| Field | Meaning |
| --- | --- |
| `id` | Stable unique id |
| `kind` | `alarm`, `doc`, `tool`, or `decline` |
| `query` | Retrieval query or operator question |
| `expected_behavior` | `answer`, `decline`, or `tool_then_answer` |
| `reference_answer` | Short human answer grounded in `kb/` |
| `reference_citation_ids` | Chunk ids that support the answer |
| `relevant_chunk_ids` | Chunks that count as relevant for precision/recall |
| `relevant_sources` | Source filenames, used when a whole note is on-topic |
| `required_tools` | Optional whitelist tools for `tool_then_answer` |

## How relevance is assigned

1. Read the 13 notes in `kb/`. Do not invent OEM trip setpoints. Site-practice numbers in the notes stay labelled as examples.
2. Ingest once so chunk ids exist: `{source}#{section_slug}#{index}`.
3. A chunk is relevant when its section answers the query. Prefer the specific section over every chunk of the note.
4. `reference_citation_ids` is the subset a correct citation should be able to quote.
5. Alarm rows reuse Week 12 / v0.2 scenarios, including the known misses `gearbox_lube_pressure` and `grid_voltage_dip`.

## What decline means

`expected_behavior: decline` means the knowledge base does not contain the answer. The system must return structured `insufficient_evidence` / `no grounded cause found`. It must not cite a nearby gearbox note.

Decline rows include:

- equipment that is not in the KB (aviation light, nacelle coffee machine)
- questions about facts the notes never state (payroll, weather, unrelated standards)
- empty or nonsense retrieval probes

Decline rows leave `relevant_chunk_ids` and `reference_citation_ids` empty.

## Mix

- 40–60 tasks.
- 15–20% decline.
- The rest are answerable from `kb/`, including a few `tool_then_answer` history/twin questions.

IEEE/CIGRE standards are not copied into this repo. Golden questions stay on the synthetic notes already in `kb/`.
