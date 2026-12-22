# Data, portraits & type

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

This is independent editorial and research software. Team, venue and player names identify the subjects, not sponsors or endorsements. Access, local analysis, provider processing and public redistribution are different decisions. No blanket license is asserted over third-party material.

## Data

- **Retrosheet**: [Data Use Notice](https://www.retrosheet.org/notice.txt) permits transfer with the prominent statement above. This repository contains only the reviewed 2017, 2023 and 2026 [Daily Logs](https://www.retrosheet.org/downloads/csvdownloads.html) column projections, not upstream archives. Each Parquet carries the notice and ZIP digest. To rebuild with the same reviewed files, place `{year}csvs.zip` outside the repository and run `python tools/project_retrosheet.py /absolute/archive-directory` in a scratch checkout. [Input pins and selected columns](tools/project_retrosheet.py) · [output hashes and runtime conditions](ballagent/retrosheet.py). Compare resulting digests before use; Parquet encoders can differ (original projection: PyArrow 24). Review a changed edition separately. No accuracy warranty; historical appearances aren't roster rights. Keep the notice with derivatives.
- **Statcast / Baseball Savant**: [field definitions](https://baseballsavant.mlb.com/csv-docs) · [terms](https://www.mlb.com/official-information/terms-of-use). Only a handful of independently calculated, rounded summary statistics, counts and illustrative examples are included, not the operator's pitch dataset. [Reproduction](tools/prepare_visual_examples.py) requires a lawfully held archive with corresponding retention filters and competition mapping. No pitch rows, private dictionary, raw trajectories, production DB, API dumps, publisher prose or credentials are distributed. The [SQL field catalog](ballagent/knowledge_assets/pg_catalog.json) lists names and types only. The [setup guide](docs/DEVELOPER_SETUP.md) describes private preparation, processing permissions and the archive contract.
- **Wiki and search**: project-authored editorial summaries, structured facts, glossary, formulas, bilingual labels, schema descriptions and reference URLs, not copies of the linked articles. See `ballagent/{wiki_assets,knowledge_assets,search_assets}` and [edition scopes](docs/knowledge/BASEBALL_WIKI.md). Discovery terms and translations aren't evidence. External links do not confer rights to import, republish or send bodies to a model. Reviewed local records remain distinct from current publisher visits.
- **Parks & clubs**: [dated 2025 reference, accuracy and sources](docs/visual/PARKS.md) · [catalog](ballagent/ui/assets/parks.json). Original wall and foul-ground drawings; team initials, editorial colors and reported dimensions only, no logo pack or surveyed geometry. [Supplementary affiliations](ballagent/ui/assets/season-clubs.json) link the relevant MLB profiles. Wiki spans and these dates are display context, not a filter on measured outcomes.

## Art and photographs

[The portrait register](ballagent/ui/assets/players.json) is the complete per-image attribution and license record for the [117 derivatives](ballagent/ui/assets/portraits). Match filenames by `file`; preserve creator, source, license URL, version and crop notice. Each crop/resize/WebP conversion is provided under its respective original CC BY or CC BY-SA license, **not** as public domain. [Coverage, releases and maintenance](docs/visual/PORTRAITS.md). Photos may show different uniforms from the period under discussion; they are not evidence of affiliation. Separate rights such as publicity and trademark rights may apply.

The [screenshots](docs/screenshots) show the same local artwork. The photos in the player comparison and bilingual answer are cropped from [Max Fried, Jeffrey Hyde](https://commons.wikimedia.org/wiki/File:Max_Fried_July_16,_2019_%28cropped%29.jpg) and [Blake Snell, Keith Allison](https://commons.wikimedia.org/wiki/File:Blake_Snell,_Wilson_Ramos_%2841371609524%29_%28cropped%29.jpg), both [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/). The lookup uses a crop of [Logan Webb, Ganbaruby](https://commons.wikimedia.org/wiki/File:Logan_Webb_20210928_%28cropped%29.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Those images retain their respective licenses. No other portraits are used in these screenshots.

The masthead baseball, fictional city-ballpark engraving, anonymous player silhouette, field/plate templates and tactical drawings were created for this project. They do not claim to depict a photographed person, actual play or surveyed venue.

## Bundled type

Latin WOFF2 subsets obtained unmodified from the following [Fontsource](https://fontsource.org/) releases under SIL Open Font License 1.1. Keep all three [license notices](ballagent/ui/assets/fonts) with the font files.

- `@fontsource-variable/newsreader@5.3.1`, standard roman and italic, © 2020 The Newsreader Project Authors.
- `@fontsource-variable/source-sans-3@5.3.2`, weight variable, © 2023 Adobe, with Reserved Font Name ‘Source’.
- `@fontsource/barlow-condensed@5.3.1`, weight 600, © 2017 The Barlow Project Authors.

Chinese, Japanese and Korean glyphs use system fonts. No CDN, font API or image hotlinks are needed.
