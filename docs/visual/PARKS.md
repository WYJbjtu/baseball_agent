# Ballpark atlas · 2025 regular season

`ballagent/ui/assets/parks.json` covers the 30 primary MLB home venues as of **September 28, 2025**. It is a local, dated reference, not a schedule or a claim that every home game was played at the primary venue. The atlas does not infer a player's club. Use dated affiliations from the Wiki or a scoped result.

## Use in an answer

The same plans work in the gallery and in Composer-selected `park` profiles or `board` backgrounds. An edition key such as `BOS@2025` resolves through the local club/venue join, never through an image URL. The park name, year and schematic disclaimer remain visible. Unavailable editions drop the profile; tactical overlays fall back to a generic field. A question naming an explicit four-digit season other than 2025 cannot silently receive a 2025 background. Ambiguous references and relative dates still require editorial judgment. The team panel is a dated reference, not proof of a present-day home.

Fenway’s green left-field segment and the water strokes beyond Oracle’s right-field wall are illustrative details, not new coordinates or height data. Position markers, runner routes, throw arrows, areas and callouts are independent layers. See [drawing vocabulary](PRESENTATION.md).

## What the drawing means

- Join `teams[].id` (MLBAM team number) → `teams[].venue` → `parks[].id` (MLBAM venue number), **within the same season**. `code` and the `team` back-reference match `ballagent.teams.CLUBS`. `franchise` is a project key anchored to the MLB team number, not a Retrosheet code or a claim about historical franchise continuity. `color` and `accent` are editorial approximations; the short code is a text identifier, not a logo.
- `dimensions` gives **148 of 150** nominal distances in feet, ordered LF line, left-center, center, right-center, RF line. A gap may be a named pocket rather than the power alley. The reference doesn't give the two Tampa gaps: they stay `null`, not copied from the Yankees. The guides below take priority where labels or dates conflict. Source metadata can lag construction; these are reported figures, not independently measured distances.
- `wall` is an original, piecewise linear drawing. For each `[angle, depth]`, `x = depth × sin(angle)`, `y = depth × cos(angle)` in feet, using **degrees**, oriented from home toward center. LF is −45°, RF +45°. `landmarkAngles` maps the five distances to schematic locations on this path. `foul` continues in Cartesian `[x,y]` feet from the RF end past the backstop toward LF; close the polygon at the LF end. Positive x is toward first base, positive y toward center. Invert y for a screen with the origin at home plate.
- `bearing` is the venue reference's approximate center-field azimuth in degrees clockwise from north, rounded to the nearest degree. With center straight up, rotate a north arrow by `-bearing`. A reported 0 is not evidence of a precise geodetic alignment.
- **All 30 plans are schematic.** The chosen gap angles, bends, rail widths, foul area and any seating or warning-track artwork are illustrative, not surveyed. Heights, elevation and obstructions are not encoded. Do not use the outlines to decide whether a ball would have cleared the fence, calibrate image coordinates, infer defensive coverage, or classify a real play. Place measured points only after validating the source frame and units, and distinguish them from the drawing.

## Provenance and scope

[MLB 2025 team and venue reference](https://statsapi.mlb.com/api/v1/teams?sportId=1&season=2025&hydrate=venue(fieldInfo,location)) for identifiers, primary locations, field information and headings. Each park has a specific `venueSource` and a `source` pointing to a guide or article when applicable. [2024 reference](https://statsapi.mlb.com/api/v1/teams?sportId=1&season=2024&hydrate=venue(fieldInfo,location)) for the two `priorHome` exceptions. The latter are identity records **only**: never use Tampa's 2025 plan for Tropicana Field or West Sacramento's for the Oakland Coliseum.

Selected editorial checks:

- [Boston](https://www.mlb.com/redsox/ballpark/information/guide) distinguishes the 390 ft center mark from the deeper 420 ft Triangle. [San Francisco](https://www.mlb.com/giants/ballpark/information/guide) distinguishes the alleys from the 415 ft pocket. [Pittsburgh](https://www.mlb.com/pirates/ballpark/features) puts the left power alley at 389 ft and a separate notch at 410 ft.
- [Philadelphia](https://www.mlb.com/phillies/ballpark/information/guide) uses power alleys apart from Monty's Angle. [Houston](https://www.mlb.com/astros/ballpark/information/facts-and-figures) reports a 366–399 ft left-center range; the first depth labels that gap. [Citi Field](https://www.mlb.com/mets/ballpark/information/guide) distinguishes the gaps from left and right field.
- [Detroit](https://www.mlb.com/news/tigers-changing-outfield-dimensions-at-comerica-park) and [Toronto](https://www.mlb.com/news/rogers-centre-s-new-outfield-dimensions-announced) changed in 2023. [Baltimore](https://www.mlb.com/news/orioles-camden-yards-left-field-wall-modifications) changed again for 2025. The [Athletics](https://www.mlb.com/news/athletics-west-sacramento-ballpark-frequently-asked-questions) and [Rays](https://www.mlb.com/news/rays-2025-steinbrenner-field) moved for the reference season. Do not extend this edition to other seasons merely because a venue name still matches.

The shareable files contain selected reference facts, project-written notes, colors and original diagrams. **No league artwork, official color files, map tracings, source pages or raw API dumps** are bundled. Names and marks identify their respective owners; no affiliation is implied. The links are citations, not a license to redistribute publisher material. Review [MLB terms](https://www.mlb.com/official-information/terms-of-use) before acquiring or reusing source material.

## Update and verify

The reviewed input is `tools/prepare_parks.py`. Run from the project root with Python 3.11+; building is offline, deterministic and skips unchanged output.

```sh
python -m tools.prepare_parks --check
# Optional: review a permitted, operator-supplied single-season team reference.
# Keep that JSON outside the project. This command only prints differences.
python -m tools.prepare_parks --compare /path/outside/project/teams.json
# After reviewing and editing the inputs:
python -m tools.prepare_parks
python -m pytest -q tests/test_parks.py
```

The comparison expects the `teams` array in the linked reference's shape, with venue `fieldInfo` and `location` included. Differences from per-club guides are expected. Verify proposed changes against dated club notices; don't import them blindly. Add or change individual `park()` rows and source notes, leaving unavailable distances null. Check the resulting drawing at narrow and wide sizes. For another season **retain this edition** under its date, update the reference date, club names, team–venue joins and venue history, and select by explicit season in the client before exposing multiple editions. An unsupported season should fall back to a generic field, not silently use these dimensions.
