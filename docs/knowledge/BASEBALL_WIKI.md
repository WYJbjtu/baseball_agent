# Seasonal Baseball Wiki — operator guide

The Wiki is a set of versioned inputs to **Shared Knowledge**, not another database, agent, HTTP service or answer cache. The existing Retrieval Service reads it. A code upgrade does **not** change the serving edition. Builds, searches, audits and recovery below are offline. Use a trusted, private local filesystem; the SQLite file can contain operator-only records and older versions of corrected material.

## Stage an edition

Use the dependencies in the `knowledge` extra (including SQLite FTS5 and PyArrow). From the project root, choose **one** initial path:

```sh
umask 077
export OPENBLAS_NUM_THREADS=1
stage=$(mktemp -d)
db="$stage/knowledge.sqlite3"

# A: fresh, all packaged material, no operator archive needed
python -m ballagent knowledge --db "$db" build

# B instead: with no writer running, copy an existing KB, retaining private
# projections and historical revisions. Don't copy a live WAL database this way.
# cp -- "$HOME/.local/share/baseball-agent/knowledge.sqlite3" "$db"
# python -m ballagent knowledge --db "$db" audit
# python -m ballagent knowledge --db "$db" season all

python -m ballagent knowledge --db "$db" audit
python -m ballagent knowledge --db "$db" coverage
python -m ballagent knowledge --db "$db" snapshots
python -m ballagent knowledge --db "$db" search '2023 ALCS Game 7 final score' --club TEX
python -m ballagent knowledge --db "$db" search '2025 年国联赛扬奖得主是谁？' -k 2
python -m ballagent knowledge --db "$db" search 'K/9 and K%' --collection metric
python -m ballagent knowledge --db "$db" resolve 'イチロー' --year 2012
python -m ballagent knowledge --db "$db" inspect 'rule:timer:2024'
python -m tools.wiki_probe "$db" --retrosheet
```

Keep a private, checksum-verified backup and review the results before selecting an edition. For other local commands set `BASEBALL_KNOWLEDGE_DB` to the approved **absolute** path; no switch, deployment or service restart happens automatically. For the full private **rebuild** see [ingestion](../DEVELOPER_SETUP.md). `BASEBALL_KNOWLEDGE_ENABLED=0` disables use by NL roles. Do not commit or distribute a DB, prompt log, user conversation, provider output or credentials.

## What is covered

| Family | Packaged edition (base 2026-12-18, guidance 2026-12-28) | Important boundaries |
|---|---|---|
| Championship / awards | World Series winner, opponent, score and MVP, 1995–2026; AL/NL MVP, Cy Young, Rookie and Manager of the Year 2010–26. Also selected earlier events and non-played series. | 32 series and 136 league honors **including** seven older individually sourced notes. Award team is for that award season. A text-only name is not a verified player ID. |
| Teams, games and players | Standings, 2017 and 2023–26. Daily Logs in 2017, 2023, 2026 supply 119 postseason scores, 31 series, nine observed pitching leader summaries and 6,195 player/club/stage lines over 3,062 Retro IDs. | The 2024–25 standings are editorial, not derived from logs. Derived standings count each game once; ties aren't resolved by winning percentage. Starts = pitcher order 1. Outs, earned runs and strikeouts come from pitching rows, not pitch-count proxies. No complete active roster, salary or injury feed. |
| Reference | 44 selected MLBAM profiles, 35 club spans for 12 players, selected trades, signings, career milestones, franchise moves, dated rule changes and source guidance. | MLBAM ≠ Retro ID ≠ club code ≠ game ID. A full-name match can suggest a candidate, **never** link ID systems. `--club` is a project franchise tag (e.g. `ATH`, including Oakland seasons), not a contemporaneous label or permission to infer a roster. A signing date need not be a playing season. |
| Analysis and vocabulary | 47 metric records including 10 local contracts; grain, denominators, versioned tracking conventions, selection effects and strategy; English and Chinese plus selected Japanese, Korean and Spanish aliases. | `calculable` concerns the built-in metric contract only. Inspect actual fields and populations before writing SQL/Python. No invented season weights, league rankings, estimated measurements or official status from incomplete samples. Aliases/glosses aid retrieval, not official translations. |

The [source register](../../ATTRIBUTION.md) describes permissions and locators. **The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

`coverage` reports actual source/collection counts, years with represented relationships, latest dated event, oldest review per pack and packs at least 365 days past review. These are different clocks. `annual_review_due` is an operator reminder, **not** proof that newer facts are true or older facts are false. `status` includes pack digests, input versions, latest update counts and the encoder digest. Check the exact record for applicable years, event date, declared source, review and parent links. A year appearing in coverage does not imply completeness; an empty search is not negative evidence. No edition certifies live status.

## Add a season or correct a record

1. Review the applicable source, date, evidence scope, derivation and use rights. Record the locator and a short original note or structured fact, never a downloaded article or model answer. `ballagent/knowledge_wiki.py` contains the reviewed reference families and adapters. These are provenance checks, **not** an HTTP allow-list. New source families require a separate review, bounded importer, tests and register change.
2. In `ballagent/wiki_assets/seasons.json`, add a four-digit key with `reviewed` (ISO day). Use `world: [winner_code, opponent_code, losing_games, mvp]` and/or `mvp`, `cy-young`, `roy`, `manager` as **[AL, NL]** pairs of `[club, person, position]` (omit position for managers). A person is an integer referencing `players.json` or a sourced display name. A `null` slot in the shipped data defers to an existing base note. Omit unknown categories. `standings` provides the six divisions in official order; each division is a space-delimited list of `CODE W-L` pairs. The adapter validates membership, order and aggregate wins = losses. Review alignment, club names and playoff format before importing a new era. Do not silently extend the modern assumptions backward.
3. For other events use `notes` in that season, with `id`, `collection`, `title`, `aliases`, `text`, `url`, optional `people` (MLBAM), `attributes.date`, `attributes.clubs`, `version` and `reviewed`. Keep IDs stable across corrections. Use `baseball.json` for [baseball guidance](SHARED_KNOWLEDGE.md#baseball-terminology-and-rules), `sections.json` for other reference notes spanning editions, `affiliations.json` for selected inclusive playing seasons and `metrics.json` for methods. For changed rules use distinct IDs and explicit `years`; `attributes.effective` bounds must agree exactly. Record exceptions or gaps explicitly. Don't just advance the global review date. For a new Daily Logs edition follow the separate [source review](../../ATTRIBUTION.md); the builder never downloads one or infers permission from a path.
4. In a private copy run `knowledge --db "$db" season YYYY` (substitute the year). This **replaces** that year's contents and shared `reference` pack. `season reference` updates only the shared pack. `season all` applies all packaged keys and is appropriate for cross-year identity changes and initial v2 migration. Removing a member of a replaced pack withdraws its active alias, facets, FTS row and vector. Omitting an entire pack is **not** a deletion. Do not edit pack ownership to override a base note. Changes to `knowledge_assets/` or operator inputs require the full explicit-input rebuild. Duplicate JSON keys, conflicting IDs, unrecognized sources, invalid years, inconsistent log scores or a World Series/log disagreement stop publication.
5. Review `last_update` (on an `unchanged` replay this describes the last actual publication), `coverage`, `audit`, `snapshots`, selected positive/negative searches and `python -m tools.offline_tests tests/test_baseball_wiki.py tests/test_baseball_guidance.py`. Verify claims against sources as well as running the tests. The probe measures retrieval, not truth. Seasonal edits do not refit LSA: new vocabulary can need a later full `reindex` with every original input. Seasonal facts use typed indexes and FTS; the reference and base records also use local vectors. Only changed records are reindexed on a pack update, but staging copies the database and checks the complete active reference list.

## Recovery and evidence boundaries

`inspect id` reads the current record; `inspect id@sha256` checks an immutable body, even after withdrawal. `snapshots N` lists that generation's exact refs and manifest. A per-path writer lock protects a private stage. A pre-rename failure leaves the prior edition in place; after an interruption check `audit` and `snapshots` and reapply the same input. A new writer removes abandoned stages, never resumes their journals. Reserve space for the database, its history, the staged copy and scratch space. Readers already connected can finish on the old generation.

To undo a bad release on a private copy, run `python -m ballagent knowledge --db "$db" restore N` followed by `audit`. Restore rebuilds all active indexes from retained revisions and the saved encoder, audits before publication and **appends** a generation. Later corrections remain inspectable. Restoring a v2 snapshot preserves its active refs under the v3 container, not its v2 fingerprint. A lost/corrupt file needs an independently stored, audited backup, not SQL edits or a snapshot in the same damaged file. There is no automatic pruning. Start a new conversation after switching editions; superseded citations are not reusable as current evidence.

Operator searches see more than model-backed requests. Runtime masks private archive, cache and catalog derivatives; Daily Logs also require the existing Retrosheet channel. An authorized material lookup spends a normal acquisition and sends scoped passages to Judge. Hints, ranks and source-discovery vocabulary are not findings or citations. Official-original, independent-visit and current-status requests need appropriate external evidence. See [role and retrieval semantics](SHARED_KNOWLEDGE.md) and [developer setup](../DEVELOPER_SETUP.md).
