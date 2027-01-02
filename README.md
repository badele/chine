# Chine

Chine (fr. _chiner_: to hunt for treasures) collection metadata — vinyls, CDs,
magazines — from many sources, exported for DVinyl.

Three steps: **fetch** items from a source into a local cache, **show** them,
**export** them for a collection manager.

<img src="screenshot.png" alt="Science & Vie issues imported into DVinyl, with their covers" width="600">

## Install

```bash
nix develop                    # or direnv allow: python, uv, just, openssl...
just install                   # uv sync --extra dev
uv run chine --help            # or just run --help (loads DISCOGS_TOKEN... from .env)
```

## 1. Fetch

```bash
chine sources                                          # the sources, and the token each one needs

chine fetch discogs collection jesuislibre             # a whole collection (discogs.com/user/<user>/collection)
chine fetch discogs item 972537                        # items by their id (discogs.com/release/<id>)
chine fetch discogs barcode 3259130002563              # items by barcode, first match
chine fetch discogs barcode --file barcodes.txt        # one code per line (a scanner app export)

chine fetch sciencevie item 1913-1920/0001             # a Science & Vie issue (or the URL of its page)
chine fetch sciencevie collection 1913-1920/0001       # this issue and the next ones of its group
chine fetch sciencevie collection 1913-1920/0001 --all-groups   # ... and of all the following groups
```

Fetching always stores the full item (barcode, tracklist, country, notes). A
collection is read page by page, then each item is fetched at the pace the
source allows (its announced quota is followed, with a margin), saved every 25
items; items already complete in the cache are skipped, so an interrupted run
resumes. A Science & Vie run follows the cached issues without a request: run it
again to resume, or to get the new issues. `fetch ... item` also answers from
the cache; `--refresh` fetches again. Each item is shown as it comes, on stderr:
`fetch | <title>`, `skip  | <title>` (from the cache), or `fail  | <title>` (the
full item could not be fetched, its summary is kept).

```bash
chine fetch discogs collection jesuislibre --summary   # the listing only: fast, no barcode or tracklist
chine fetch discogs collection jesuislibre --refresh   # fetch every item again
chine fetch discogs barcode 3259130002563 --all        # every match of the code, not only the first
```

The cache is a folder, `~/.local/share/chine/` (`--cache`, `$CHINE_CACHE`), one
JSON file per source: editable by hand before an export, and `rm discogs.json`
starts that source again.

## 2. Show

```bash
chine show                                             # every cached item: title, creators, year, media...
chine fields                                           # the fields each source fills (for --fields)

chine show --source discogs --category music           # a selection
chine show --fields key,title,year,label,catalog_number,barcode    # the columns of your choice
chine show --source sciencevie --fields all            # every field filled, empty columns left out
chine show --fields title,month,extra.cover_title      # one key of extra (chine fields lists them)
chine show --fields title,notes --one-line             # one line per item (long values wrap by default)
chine show --source sciencevie --fields volume,month,extra.cover_title --tsv > sv.tsv
                                                       # the same fields, as TSV (--source: without it,
                                                       # the items of other sources give empty rows)
```

## 3. Export

```bash
chine exporters                                        # the targets
chine export dvinyl -o collection.tsv                  # DVinyl, tab-separated, one file per category (collection-music.tsv...)
chine export dvinyl --source discogs -o vinyls.tsv     # only the items of one source
```

### Import into DVinyl

1. _Admin panel → Imports → Import CSV générique_, then choose the `.tsv` file:
   its columns already carry DVinyl's field names.
2. Enable _image download_, so DVinyl keeps the covers locally.

### Magazines (Science & Vie)

DVinyl has no magazine module: create one once, with _/create-plugin_.

| Setting              | Value            |
| -------------------- | ---------------- |
| Creator label        | « Magazine »     |
| Options              | year, comments   |
| Field « Numéro »     | number           |
| Field « Pages »      | number           |
| Field « Mois »       | text (« avril ») |
| Field « Couverture » | text             |

Then import `collection-magazine.tsv` into it: its columns match these fields.

## Sources

| Source       | Category | Access                                                                                                  |
| ------------ | -------- | ------------------------------------------------------------------------------------------------------- |
| `discogs`    | music    | API, `DISCOGS_TOKEN` required (a private collection needs its owner's token)                            |
| `sciencevie` | magazine | HTML pages of [blary.eu](https://www.blary.eu/science_et_vie/): table of contents, cover, CBZ/PDF links |

## Docker

The compose file runs chine, and a DVinyl to try the exports on.

```bash
docker compose up -d                                   # DVinyl :3099 (secrets: just compose-env)
just docker fetch discogs collection jesuislibre       # chine in its container (rebuilt if needed)
just docker export dvinyl -o collection.tsv            # written to ./exports/
```

## Environment

Variables in `.env` (from `.env.example`, ignored by git):

| Variable           | Use                                                                          |
| ------------------ | ---------------------------------------------------------------------------- |
| `DISCOGS_TOKEN`    | Discogs personal access token, 40 characters (how to get it: `.env.example`) |
| `CHINE_USER_AGENT` | User-Agent of the HTTP client                                                |
| `CHINE_CACHE`      | cache folder                                                                 |

## Development

```bash
just test                     # offline tests
just precommit-install        # checks at each commit
just precommit-ci             # the GitHub CI, locally (nix develop .#ci): lint, security, format, test
```

How it works and how to add a source or an exporter: [AGENTS.md](AGENTS.md).

## About

Built with AI:

<img src="build-with-ai.png" alt="Build with AI: spec human, code AI, review human" width="546">
