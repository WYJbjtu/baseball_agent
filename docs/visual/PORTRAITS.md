# Portraits · editorial asset register

The machine-readable **[attribution register](../../ballagent/ui/assets/players.json)** is part of the distribution. Every 240 × 240 [portrait](../../ballagent/ui/assets/portraits) is a square crop, resize and WebP conversion of the credited Wikimedia Commons work, distributed under **that image's own license**. Each MLBAM entry identifies its title, creator(s), Commons source and license link, including version, modification notice and review date. Keep those credits with copies, including in screenshot publications. No claim to endorsement, trademarks, publicity rights or blanket photographic rights. A uniform belongs to the image, **not** necessarily to the season or team being analyzed. Portraits are only editorial identifiers, not evidence or model inputs.

## Snapshot · 2026-12-22 UTC

- 117 distinct photos (1,466,442 encoded bytes): 32 [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), 7 [BY 4.0](https://creativecommons.org/licenses/by/4.0/), 58 [BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/), 1 [BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/), 19 [BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Attribute all images. Adaptations here retain the original license, including ShareAlike where required. Commons upload revision time (`version`) is not a capture date. For source history, further credits and any earlier cropping see `source`.
- 41 of 44 project [Wiki identities](../../ballagent/wiki_assets/players.json) (93.2%). No suitable selected image yet for Devin Williams, Luis Gil or Julio Rodríguez. No fake photos, MLB headshot scraping or remote image fallthrough.
- 92 of 2,563 distinct pitcher IDs (3.59%) in the operator's 2015–2023 pitch archive, **50/50** among those with the most retained rows. Includes all game types, including pitchers with short stints and position players who pitched; rank by valid rows, then lower numeric ID. Not the entire MLB population, PostgreSQL dictionary or an estimate of current-roster coverage. Populations overlap. Coverage uses the same year, name and positive-ID guards as `knowledge_data.archive_records`. No private partition, ranking or directory export. The local identity pool is never sent to an image service.
- Public card lookup is by exact **MLBAM number**, not a name, team, Retrosheet ID or photo filename. Where available, names and aliases come from the project's Wiki; otherwise the public biography title identifies the reviewed person. The small file only indexes illustrated players. Keep analysis periods, affiliations, performance and sample sizes out of it.

## Use and restore

No runtime dependency or request to Commons. From the project root:

```sh
python tools/prepare_portraits.py coverage
# Optional, local only; requires DuckDB and operator-supplied trusted partitions:
python tools/prepare_portraits.py coverage --archive "$BASEBALL_ARCHIVE"
python -m pytest -q tests/test_portraits.py
```

Prefer restoring published images from Git. For optional maintenance, use a separate environment with `python -m pip install Pillow requests beautifulsoup4` (snapshot used Pillow 12.2.0 / libwebp 1.6.0, requests 2.34.2, beautifulsoup4 4.14.3). `python tools/prepare_portraits.py restore 657277` checks the file and, **only if absent**, requests the listed Wikimedia thumbnail and reproduces the approved crop. Omit IDs to check all. Both the input and encoded output must match SHA-256; changed thumbnails and encoder drift require review, not silent substitution.

## Add or replace a photo

This is an operator-run maintenance command, not a new research provider. Respect Wikimedia's [API etiquette](https://www.mediawiki.org/wiki/API:Etiquette) and [media reuse guidance](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia). Use a private working directory **outside the checkout**. Never publish this review cache. Names here are public biography titles, not private dictionary search terms.

```sh
umask 077
work=$(mktemp -d)
# Example: re-evaluate an already published photo.
python tools/prepare_portraits.py preview "$work" 'Logan Webb' --refresh \
  --photo 'File:Logan Webb 20210928 (cropped).jpg'
# For new candidates omit --refresh and --photo (defaults to the infobox).
# Alternatively: python tools/prepare_portraits.py preview "$work" --wiki
```

Preview only proposes candidates. It checks a single canonical MLB profile link and a Commons image on the same biography; Wiki lookups also require the expected ID. This is **not** proof of identity or rights. Review `<id>.json` and `<id>.img` together: check the actual subject, MLBAM link, caption and Commons description, photographer, attribution, license history, flags, rights and crop. Exclude uncertain, disputed, video-derived, noncommercial, no-derivatives, fair-use and special-attribution material. Where an upstream Flickr license changed, rely only on documented free-license review of the Commons upload, not the current Flickr page. Use a different candidate or leave the ID absent on doubt. `--refresh` rechecks published titles; use a new work directory for replacements. A missing entry is safe. Refusals and rate limits stop the operation; do not bypass them.

For approved candidates only, make `$work/approved.json` a JSON object mapping each six-digit ID to `["thumbnailSha256 from that reviewed file", left, top, squareSide]` in **thumbnail pixels**, e.g. `110, 0, 227` for this revision of Webb. This explicitly binds the crop to reviewed bytes. Install is offline:

```sh
python tools/prepare_portraits.py install "$work" "$work/approved.json"
python -m pytest -q tests/test_portraits.py
```

Compare the result visually, inspect attribution diffs, and remove any reported obsolete derivatives from the checkout only after review. Reused originals across identities are rejected, filenames are content-addressed and rerunning a reviewed set does not add copies. Keep private, unreviewed and local-use-only material outside both the public index and the web root. Update snapshot counts after additions or withdrawals. The API-provided `originalSha1` identifies the upstream revision; it is **not** a verification claim about downloaded full-size originals. The thumbnails and final derivatives, not full originals, were hashed locally.
