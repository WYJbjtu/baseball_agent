# Player photography · 2026-12-22 UTC

The [attribution register](../../ballagent/ui/assets/players.json) ships with [892 local photos](../../ballagent/ui/assets/portraits) for **761 MLBAM identities**. Every file is a reviewed 240 × 240 square crop, resize and WebP conversion of a Wikimedia Commons photograph. These are editorial identifiers, not an official headshot product, evidence, a model input or a roster database. Keep the per-image credits, links, licenses and change notices with copies. Publicity, endorsement, trademark and other rights may apply independently.

## What is covered

- **117 previous images preserved**, including their original filenames and attribution. Historical review added 275 assets for 208 people (152 new identities). The current-roster pass added another 500 for 492 new identities, including eight additional variants. In total 90 people have multiple photos; 77 have photos with multiple verified MLB clubs. Examples: Gerrit Cole (PIT/HOU/NYY), Shohei Ohtani (LAA/LAD), Mookie Betts (BOS/LAD), Juan Soto (WSH/SD/NYY/NYM), Max Scherzer (DET/WSH/NYM). This is not exhaustive career coverage.
- **679 photos** have an identified MLB club context (557 people); four are reviewed neutral; 209 have no usable MLB club binding. Minor-league, college, national or other uniforms are not silently assigned to an MLB parent. The gallery shows all reviewed photos. The stricter card selector may use a silhouette even for a pictured player. Capture precision: 802 day, 20 month, 63 year, 7 unknown. A date on a Commons upload is **not** a capture date.
- **42/44** project [Wiki identities](../../ballagent/wiki_assets/players.json). Luis Gil and Julio Rodríguez remain absent after review. **310/2,563** distinct pitchers in the operator's 2015–23 archive, including **50/50** highest by retained pitch rows. This count uses positive pitcher IDs, valid names and dates in the matching partition; all game types, including short stints and position players pitching. Rank ties break by lower numeric ID. No roster, private partition, dictionary or ranking is bundled. The populations overlap; these figures are not additive.
- **10,797,006 encoded bytes.** Licenses by photo: CC BY 2.0: 239, 3.0: 2, 4.0: 146; CC BY-SA 2.0: 287, 3.0: 15, 4.0: 114; CC0 1.0: 89. Each adaptation retains the terms for that image, including ShareAlike where required. CC0 is an explicit dedication, not the same as an unverified “public domain” label. [Attribution](../../ATTRIBUTION.md).

### Dated roster census, not a claim of complete active-player coverage

For **2026-12-22**, checked the MLB Stats API [sport/season club list](https://statsapi.mlb.com/api/v1/teams?sportId=1&season=2026) against all 30 team IDs, then each `/api/v1/teams/{id}/roster/{40Man|active}?date=2026-12-22` response. Both returned the same **1,192 unique players**, all status `A`, matching teams. This is an **offseason** snapshot, not 30 in-season 26-man lists, injured-list coverage, minor-league systems, free agents or everyone who played in 2026. A future API replay can differ. Join on exact MLBAM ID. Count identities, not files or name matches.

| Club | Population | Any photo | Any MLB club | Roster club | Club + capture year |
|---|---:|---:|---:|---:|---:|
| ARI | 38 | 14 | 12 | 9 | 8 |
| ATH | 40 | 16 | 4 | 1 | 1 |
| ATL | 40 | 23 | 18 | 13 | 4 |
| BAL | 40 | 13 | 10 | 6 | 3 |
| BOS | 39 | 16 | 13 | 4 | 1 |
| CHC | 40 | 18 | 9 | 3 | 2 |
| CIN | 40 | 20 | 9 | 6 | 1 |
| CLE | 40 | 21 | 18 | 16 | 5 |
| COL | 40 | 13 | 10 | 1 | 0 |
| CWS | 40 | 12 | 5 | 0 | 0 |
| DET | 40 | 22 | 11 | 6 | 5 |
| HOU | 40 | 13 | 9 | 6 | 0 |
| KC | 40 | 29 | 10 | 4 | 0 |
| LAA | 39 | 18 | 9 | 7 | 0 |
| LAD | 40 | 26 | 20 | 16 | 1 |
| MIA | 40 | 14 | 7 | 2 | 0 |
| MIL | 40 | 17 | 12 | 8 | 4 |
| MIN | 39 | 17 | 8 | 2 | 1 |
| NYM | 40 | 28 | 25 | 18 | 8 |
| NYY | 40 | 15 | 9 | 3 | 0 |
| PHI | 39 | 23 | 14 | 9 | 0 |
| PIT | 40 | 16 | 6 | 4 | 1 |
| SD | 40 | 23 | 15 | 12 | 4 |
| SEA | 38 | 18 | 11 | 5 | 2 |
| SF | 40 | 13 | 11 | 3 | 0 |
| STL | 40 | 19 | 17 | 15 | 4 |
| TB | 40 | 19 | 10 | 7 | 5 |
| TEX | 40 | 18 | 11 | 3 | 0 |
| TOR | 40 | 19 | 11 | 4 | 1 |
| WSH | 40 | 12 | 7 | 5 | 0 |
| **Unique union** | **1,192** | **545** | **341** | **198** | **61** |

Thus **45.72%** have any reviewed photo, **16.61%** have one matching the roster club and **5.12%** have a club-and-year match. Even a match does not establish the player’s role, contractual status, current appearance or affiliation on a particular day.

**647 without a reviewed photo** in this pass (one disposition per missing identity): 276 no lead image returned, 186 no verified English biography link among titles tested, 65 unusable crops, 46 public-domain labels outside the allowlist, 32 review flags or video-derived files, 22 reviewed alternatives unsuitable, 9 artist missing or special terms, 7 identity/context conflicts, 2 held for further rights review, 2 no Commons metadata. This describes the search and clearance limits, not a finding that photos do not exist. The historical pass also left gaps: for example no acceptable Padres variant for Blake Snell. A busy Commons search was not retried.

## Register and selection

- Schema 2: `players[mlbam]` holds `name`, `aliases`, a public identity link and an ordered list of `assets`. Each key identifies one `assets[assetId]`, where the ID is the derivative SHA-256; `file` is that digest plus `.webp`. Multiple years and clubs coexist; no replacement on transfer. A photo has its own MLBAM ID, `team` or null, `neutral`, `capture` (ISO year/month/day precision or null), `precision` and reviewed `context`. The team is what the photographer captured or identified, **never inferred from the career list**. Context may include a training uniform or club event rather than a playing appearance.
- `title`, `credit`, `identity`, `source`, `license`, `licenseUrl`, `changes`, `reviewed`, `acquired` and upstream upload `version` retain provenance. `originalSha1` identifies the Commons revision; it is **not** a claim to have downloaded the full original. The reviewed thumbnail URL, SHA-256 and pixel crop plus derivative hash bind restoration. The register contains neither candidate descriptions nor private source records.
- Club scope comes first from a verified pitching/batting team in the result. Otherwise show the [Wiki seasons](../../ballagent/wiki_assets/affiliations.json) or [supplementary spans](../../ballagent/ui/assets/season-clubs.json) as a **season annotation**, not a performance split. The latter contains 699 identities: 697 linked Wikipedia revision references for selected MLB playing seasons and two retained MLB profile entries. These are facts, not copied biographies. Codes are normalized, e.g. Oakland → ATH. Overlapping years remain multiple; spans do not claim days, transactions, current rights or appearances. `python -m tools.prepare_affiliations /absolute/private/proposal.json` proposes literal spans from linked public biographies with unique matching MLB profile IDs. Verify revisions, aliases, non-MLB leagues, coaching sections, mixed years and unsupported franchises before merging. Some histories are deliberately partial.
- For a single team choose a verified same-team picture nearest the season (same year first, unknown date last), then reviewed neutral. For a mixed season prefer neutral; never choose one of two clubs based on gallery order. If there is no club information, an unambiguous same-year picture may identify the person, with photo club and date explicitly labeled. Otherwise show the anonymous illustration. A failed download also leaves it visible. Photos never establish names by resemblance or change the analysis. Search the gallery by name, alias, ID, club or capture date.

## Photo credits and period selection

Each nameplate group, statistical comparison, profile and batting order includes one expandable **Photo credits** section when a picture is available. In the searchable gallery, each figure has its own control. Tap or click the summary, or focus it and press Enter or Space. Each entry identifies the player, creator credit, image title and source, Commons revision, capture context, changes and linked license. Multiple copies of the same derivative in a component share an entry. A failed image leaves the silhouette and removes its credit only once every copy has failed. Missing attribution information prevents the derivative from being displayed.

Keep the [full register](../../ballagent/ui/assets/players.json) with the derivatives. For a screenshot or other export, include the corresponding credits and links, including applicable change and ShareAlike notices. The license of the specific image controls its reuse. See the [attribution file](../../ATTRIBUTION.md) and the image's original source. The disclosure links to the applicable Creative Commons terms, including [BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/legalcode.en), [BY 3.0](https://creativecommons.org/licenses/by/3.0/legalcode.en) and [BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode.en).

A nameplate can use a named player's requested seasons or a common historical research period solely to select an archive picture. This hint cannot supply a measurement, satisfy a statistical card request or establish a club. In the same article, measured cards and orders supply the picture for companion nameplates. A disagreement leaves the silhouette. Pooled and multi-season profiles use an in-period uniform only if all selected seasons have the same single club, independently established. Conflicting or incomplete affiliations call for a reviewed neutral image or silhouette. Undated identities may use a dated archive photo, with the uniform and date confined to its credits.

## Verify locally

```sh
python tools/prepare_portraits.py coverage
python tools/prepare_portraits.py coverage --archive "$BASEBALL_ARCHIVE"  # optional, DuckDB
python -m pytest -q tests/test_portraits.py tests/test_visuals.py
node --test tests/client.test.cjs
python -m tools.visual_smoke  # loopback fixture, free port 8765 and Chromium
# With separate authorization to collect roster facts, in a new private directory:
umask 077
work=$(mktemp -d)
python tools/portrait_population.py "$work/roster" --collect 2026-12-22
python tools/portrait_population.py "$work/roster"  # offline rerun; --missing is local-only
```

Roster tooling keeps projected facts and source receipts **outside** the project. Do not commit or redistribute that directory. Respect [MLB terms](https://www.mlb.com/official-information/terms-of-use). The audit rejects wrong dates, club sets, duplicate IDs and inconsistent membership. No archive directory, conversation or dossier is used for public discovery.

## Acquire a missing player or variant on demand

Normal serving, lookup and the gallery need **no remote photos**. Discovery of an unknown image is an explicit operator action, not a free-running chat search. Use the `visual` extra (`uv sync --locked --extra visual --extra webui`), a private working directory and an independently established public MLBAM number/title. Respect [Wikimedia API etiquette](https://www.mediawiki.org/wiki/API:Etiquette) and [reuse guidance](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia). No MLB headshot scraping. Stop on refusals or rate limits.

```sh
umask 077
work=$(mktemp -d)
cache=$(mktemp -d)
# A known match verifies/reuses local files. A miss proposes a candidate for review.
python tools/prepare_portraits.py resolve "$work" 657277 'Logan Webb' --team SF --season 2021 --cache "$cache"
# Request a particular Commons photo from that biography for a fresh review:
python tools/prepare_portraits.py preview "$work" 'Logan Webb' --refresh \
  --photo 'File:Logan Webb 20210928 (cropped).jpg'
```

For a new subject omit `--photo` to try the infobox; `preview --wiki` can evaluate the public project seeds. `resolve` team/season options describe the desired **cache match**, not proof about a proposed file. Use a fresh work directory for another candidate for the same person. Check the photo itself, caption, date, original and license history, artist, MLB profile and actual subject. A matching biography link is necessary but not sufficient. Reject uncertain identity, disputed material, video frames, special restrictions, noncommercial/no-derivatives/fair-use or missing credits. Do not equate upload date, an opponent name, a category or current roster membership with the depicted club. For a changed Flickr license require documented free-license review of the Commons version.

Create an offline approval only after review: `approved.json` maps each six-digit ID to `[thumbnailSha256, left, top, squareSide, context]` in **thumbnail pixels**, using the digest in the candidate JSON checked against the inspected bytes. Example context: `{"team":"SF","capture":"2021-09-28","context":"Giants City Connect uniform per Commons description; Commons original date."}`. Omit unverified fields; set `neutral:true` only after review, never together with a club. For the example Webb revision the crop is `110, 0, 227`. Do not publish candidates, working images or approval files.

```sh
# Choose one target. Private overlays do not alter packaged assets.
python tools/prepare_portraits.py install "$work" "$work/approved.json" --cache "$cache" --lazy
# Without --lazy also store the reviewed derivative immediately.
export BASEBALL_PORTRAIT_CACHE="$cache"
export BASEBALL_PORTRAIT_RESTORE=1   # optional, permits a pinned Wikimedia media GET
python -m ballagent serve           # normal local credentials still required
```

The private cache must be operator-owned, mode 0700, absolute, not a symlink and outside the checkout. Restart after installing pins. On the **local** profile the server merges only approved public metadata, not arbitrary review fields. The anonymous fallback renders without waiting. A same-origin image GET for a registered but missing derivative can restore it from the allowlisted, pinned Wikimedia thumbnail on a separate thread. **No question, player directory, model-generated URL or credentials** go to Wikimedia; like any such download, the file requested is observable by that host. One fetch at a time, bounded queue, at most one attempt per image and 30 per server lifetime. No redirects or retry loops. Missing tooling, mismatched hashes, encoder drift or network failures leave the fallback; provider stop signals disable further recovery. The preview-only server ignores the overlay. Unknown IDs cannot trigger automatic internet discovery or bypass review.

For release maintenance, `install` without `--cache` appends reviewed derivatives to the bundled catalog; inspect the images and attribution diff before committing. Reruns are idempotent. `migrate` is only for the prior single-photo format and verifies old derivatives first. Prefer Git for restoring release files; `python tools/prepare_portraits.py restore 657277` verifies existing files and only downloads a missing pinned thumbnail. Use `--cache` for private entries. The snapshot used Pillow 12.2.0 / libwebp 1.6.0. Both thumbnail and encoded output must match their pins; never silently substitute an image.
