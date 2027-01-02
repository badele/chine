# AGENTS.md

Guide for agents (and humans) working on this repository.

## Architecture

```
source (site or API) ──fetch──► Item (common model) ──► cache (<source>.json) ──► exporter (DVinyl)
```

chine fetches what the user already knows: a collection, an id, a barcode / ISBN.
**Not a search engine**, on purpose: do not add a free text search.

Three parts that only meet through `Item`: a new site is one module in
`sources/`, a new target one module in `exporters/`, and neither knows about the
other. The cache sits in between: fetch once (slow, rate-limited), export as
often as needed.

## Command line: three steps

| Step      | Command                                                                                  | Code                                                                                                        |
| --------- | ---------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| 1. fetch  | `chine fetch <source> collection <name>` / `item <id>...` / `barcode <code>...`          | `cli.cmd_fetch_*`: listing or lookup, then `collect.complete()` (summaries → full items), then `Cache.save` |
| 2. show   | `chine show [--source] [--category] [--fields a,b,extra.<key>\|all] [--one-line\|--tsv]` | `cli.cmd_show`, `table.py` (default fields, rich table fitting the terminal, or TSV on stdout)              |
| 3. export | `chine export <exporter>`                                                                | `cli.cmd_export`, `exporters/`                                                                              |

Helpers outside the three steps: `sources`, `fields` (the fields each source
fills), `exporters`. `fetch` always stores full items; only
`collection --summary` stores summaries. A collection is streamed and saved
every 25 items. The README shows the commands, not their output.

## Fetching

One engine: `HttpClient` (`fetch/http.py`, httpx), for APIs and plain HTML
pages. An HTML source parses `self.http.get(url).text` with BeautifulSoup
(`sources/sciencevie.py`).

- `HttpClient` keeps an interval per host, follows the quota an API announces in
  its answers (below), retries 429/5xx (`Retry-After`, seconds or HTTP date,
  else 15/30/60 s for a 429, 2/4/8 s for a 5xx).
- **Rate limit** (`fetch/ratelimit.py`), for every source, with or without a
  token. After each answer, `read_quota` reads the announced quota:
  `X-Discogs-Ratelimit*`, `X-RateLimit-Limit/-Remaining/-Used/-Reset` (reset in
  seconds or Unix time), `RateLimit-*` (IETF, `w=` window). `plan` turns it
  into:
  - an interval = window / limit × `MARGIN` (1.2: room for another app on the
    same IP), when the window is known (`w=` header, or `Source.quota_window`);
  - a pause when `QUOTA_LOW` (5) or fewer requests are left: until the announced
    reset, else until enough came back in a moving window (one every
    window/limit s). No quota in the answers: `Source.interval` stays, the
    site's documented limit. Limits are read, never hard-coded per mode (token
    or not): the answers tell.
- **No browser engine** (removed: no source needs it). A site behind an anti-bot
  wall (Cloudflare, DataDome) would bring it back; until then, a blocked answer
  is an HTTP error.

## Cache

A folder (`--cache` / `$CHINE_CACHE`, default `~/.local/share/chine/`) with one
JSON file per source, `<source>.json` =
`{"source:id": {...item, "fetched_at"}}`, sorted and indented: readable, fixable
by hand before an export, versionable with git; deleting `discogs.json` starts
Discogs again. Each file is written whole at each save, atomically (temporary
file + `os.replace`), and only the files of the sources saved: two runs on two
sources never write the same file. Enough for a few thousand items per source.
Keep the `Cache` interface (`save`, `get`, `items`, `delete`) if the storage
changes.

## Design decisions

- **API first, no HTML scraping when a free API exists**: structured data,
  stable, the way the site intends to be read. HTML parsing (BeautifulSoup) only
  for a site without a free API (Science & Vie on blary.eu).
- **httpx, not urllib**: timeouts, redirects, connection pool, and
  `MockTransport` for offline tests, for one small dependency.
- **JSON files, not SQLite, one per source**: the volumes are small, a human can
  read and fix them, and a long run on one source never rewrites another
  source's data.
- **DVinyl**: tab-separated (TSV: its import detects the delimiter), columns
  named after DVinyl's own fields (v4.0.1, `plugins/<module>/index.ts`,
  `core/csvMapping.ts`), so its mapping screen pre-fills them; one file per
  module.
- **Covers are URLs**: DVinyl downloads them (enable image download).
- English for code, comments and docs.

## Code style

The simplest code that works, readable almost without its comments
(`sources/discogs.py` is the reference).

- **Names say it**: `release`, `track`, `label`, never `r`, `t`, `f`; a function
  named after what it returns (`only_digits`, `_artists`, `_track`).
- **No vague method names**: a method is a verb + what it acts on, in the
  project's vocabulary (`Item`, collection, barcode): `get_item`,
  `get_collection`, `lookup_barcode`, not `get`, `collection`, `process`,
  `handle`, `run`, `data`. Test: read the call alone, `source.get_item(id)` says
  what comes back, `source.get(id)` does not. This matters most for the contract
  of `Source` and `Exporter`: callers see only that name. A short generic name
  is fine only where the object already says it (`cache.get(key)`,
  `http.get(url)`: the usual dict / HTTP meaning).
- **One line of comment above a function** when its name is not enough (what it
  returns, the shape of the answer it reads); none when the name says it all. No
  comment repeating the code; a comment says _why_
  (`quota_window = 60.0  # the announced limit is per minute`).
- **Check preconditions once, at start**: a required token is checked in
  `__init__` (`SourceError` with how to get it), not before each request; no
  code path for a mode the API refuses (no anonymous Discogs).
- **Small helpers over nested expressions**: a comprehension or an expression
  that needs reading twice becomes a named function (`_track()` instead of a
  nested `join`).
- **No duplication**: a repeated expression (`re.sub(r"\D", ...)`, the artist
  list) gets a name.
- **Public methods first, private helpers after**; the contract methods of
  `Source` (`get_item`, `lookup_barcode`, `get_collection`) read as one line
  each where possible.
- **Short calls**: helpers take keyword arguments
  (`self._get_json(path, what, page=page)`) rather than dicts built at each
  call; constants for repeated URLs and messages (`API`, `GET_A_TOKEN`);
  `host = urlsplit(API).hostname`, never the host written twice.
- **No code for what another layer does**: pacing and quotas live in
  `fetch/ratelimit.py`, retries in `HttpClient`; a source only turns answers
  into `Item`s.
- **Tests as simple as the code**: one test per behavior, a small factory when
  several cases share a setup; no test for a mode the code no longer has.
- Ruff formats (line length 120) and sorts the imports: run
  `uv run ruff check --fix` and `uv run ruff format`, or let the pre-commit
  hooks do it. Prettier formats the Markdown (tables, lists) without rewrapping
  the lines (`.prettierrc.yaml`).

## Layout

```
src/chine/
  model.py          Item, Category: the common model, the only contract between sources and exporters
  cache.py          one JSON file per source (atomic writes)
  collect.py        complete(): summaries (partial) -> full items via source.get_item(), cache-aware
  fetch/            HttpClient (polite httpx), ratelimit.py (announced quotas)
  sources/          one module per site, registered in sources/__init__.py
  exporters/        one module per target, registered in exporters/__init__.py
  cli.py            argparse commands: fetch, show, export (+ sources, fields, exporters)
  table.py          items as a rich table fitting the terminal (long values wrap, or --one-line), or TSV
tests/              offline only: payloads shaped like the real answers, trimmed pages (tests/pages/), httpx.MockTransport
Dockerfile          python slim + chine (uv sync --frozen)
compose.yaml        chine (profile cli, `docker compose run`), a DVinyl test instance
.env.example        variables of compose.yaml; `just compose-env` writes .env with random secrets
```

## Adding a source

1. **Look for a free API first** (documented API, public JSON endpoints, the
   JSON an app loads, `window.__NUXT__`...). When one exists, use it and do not
   offer HTML scraping for that site. Parse HTML only when there is none.
2. Test with `curl -sD - -o page.html <url>`: the headers (a quota is followed
   by `HttpClient`, nothing to code), and whether the page is plain HTML. An
   anti-bot wall (403 with `captcha-delivery.com`, `cf-mitigated`, « Just a
   moment ») has no support today: say so instead of working around it.
3. `src/chine/sources/<site>.py`: subclass `Source`, set `name`, `categories`,
   `host` (`urlsplit(API).hostname`), `interval` (starting pace, the documented
   limit), `quota_window` if the API announces a limit without its window, `env`
   (tokens), `fields` and `extra_keys` (what its items fill, shown by
   `chine fields`; the parse tests check it with `assert_fields_declared`).
   Implement `get_item` (one request, the full item), and `lookup_barcode` /
   `get_collection` when the site has them. They return what the site gives:
   full items, or summaries (`partial=True`) that `chine.collect.complete()`
   turns into full items through `get_item()`, reusing the cache; never fetch
   details inside a listing method.
4. Keep the mapping in **pure functions** (`parse_release(payload) -> Item`),
   tested in `tests/test_sources.py` with a payload copied from a real answer
   (trimmed), or a trimmed page in `tests/pages/`.
5. Register it in `SOURCES`; document it in the README table.

Rules: every request goes through `self.http`, never a client of its own (the
pace, quotas and retries live there); keep `interval` at or above the site's
documented limit (2 s for a personal site announcing none); never write quota
logic in a source (`fetch/ratelimit.py` knows the headers: add a family there);
a missing token is a `SourceError` with the way to get one.

## Adding an exporter

1. Read the target's import code, not only its docs: field names, list
   separators, one import per module or not, how images are referenced.
2. `src/chine/exporters/<target>.py`: subclass `Exporter`, implement
   `export(items, output, **options)`; a file target uses `write_csv`
   (`delimiter="\t"` for TSV). The CLI passes no options yet.
3. Test the rows in `tests/test_exporters.py`; register it in `EXPORTERS`;
   README table.

## Source notes

**Discogs** (`sources/discogs.py`, API only, never the website)

- Rate limit per source IP: 60 requests/min with a token, moving average over 60
  s, announced in every answer (`X-Discogs-Ratelimit` / `-Used` / `-Remaining`),
  429 over it. Followed by `HttpClient` like any quota; the window is not in the
  headers, hence `quota_window = 60`. The home IP may be shared (DVinyl on k3s
  calls Discogs too): the pause on `-Remaining` covers it.
- `DISCOGS_TOKEN`: personal access token, 40 characters (a 32-character value is
  a Consumer Secret or another service's key). **Required for every request**:
  since late 2026 the API answers 401 to anonymous ones (releases, collections,
  artists, search); `Discogs()` checks it at start (`SourceError`), so no
  request is ever anonymous. A private collection is readable with its owner's
  token only.
- A 401 is diagnosed through `/oauth/identity` (`_why_refused()`): token
  refused, or valid token of another account than the collection owner.
- `get_collection` = listing pages (100 summaries each), then `get_item()` per
  release through `collect.complete()`: about 1.2 s per item (250 items: ~5
  min).

**Science & Vie** (`sources/sciencevie.py`,
https://www.blary.eu/science_et_vie/, HTML, no API)

- An issue id is `<group>/<number>` (`1913-1920/0001`): the page is empty
  without its group. The user may pass the URL of the page instead
  (`issue_id_of`).
- Each page links to the next issue (`td.droite a`), from the last issue of a
  group to the first of the next: `get_collection(start)` follows it within the
  group of `start`, through all groups with `all_groups=True` (`--all-groups`).
  Each page is a full item: no `partial`, no second request. About 1240 issues:
  ~40 min at 2 s.
- `Item.extra["next"]` keeps the next issue id, so the CLI passes the cache to
  `get_collection`: the chain is followed through the cached issues without a
  request; only the missing ones are fetched, and the last one (no `next` yet, a
  new issue may follow). `--refresh` passes no cache.
- A few « next » arrows of the site are wrong (n° 903 → `1993-1996/0892`,
  missing): the walk then reads the issue numbered after the previous one in the
  arrow's group (`_next_issue`).
- Table of contents in `p.liste`, two formats: old issues a list of « • »
  articles; recent ones grouped in sections (a coloured `p.liste` with a
  `style`, written `== ACTUS ==` in `Item.notes`). Small capitals are split in
  `<span class="sc">`: `get_text()` glues them back (« FORUM »).
- `year` and `month` from the `h3` (« avril 1913 – 148 pages », read with
  `get_text(" ")`: a `<br />` follows the year on some issues); `series` «
  Science et Vie » (« … hors-série », « … spécial »), `volume` the issue number.
  Category `magazine`: DVinyl has no such module, the user creates a custom one
  (labels: `exporters/dvinyl.py` docstring, README).
- `Item.extra["cover_title"]` (`cover_title_of`), from the table of contents,
  first match:
  1. the cover story, marked since 1997: « • EN COUVERTURE : X » / « • À LA UNE
     : X »; the first article of an « == À LA UNE == » section, after its theme
     when it has one (« == À LA UNE : Algorithmes == » → « Algorithmes : X », n°
     1198); else the theme alone;
  2. else the main file, marked since 1993: « • DOSSIER : X », « • DOSSIER VIRUS
     : X », or the title of a « == DOSSIER : Anthropologie : X == » section
     without its discipline. None before 1993: the bold articles of older issues
     are not the cover (checked on n° 808). DVinyl: the `couverture` column;
     `chine show --fields extra.cover_title` to check them.
- `Item.extra` also holds the `cbz` / `pdf` download links, for the issues over
  50 years old only. Hors-séries (`h…` groups) and spéciaux (`s…`) probably form
  their own chain: not checked.

## Status

Verified: offline tests (`just test`), all pre-commit groups, a real Discogs
collection (249 items) up to the rate-limit fix, Science & Vie runs and their
DVinyl import (custom « Magazines » module), the DVinyl columns against DVinyl
4.0.1 source.

Not verified yet:

- the Discogs collection run to its end with the adaptive pacing;
- the Docker image (`docker compose build chine` never run);
- a whole Science & Vie run, and the hors-série / spécial chains;
- the GitHub workflow on a real push.

Ideas, not started: a browser engine for sites behind an anti-bot wall, more
sources (TMDB, IGDB, BoardGameGeek...).

## Working rules

- Secrets: in `.env` (ignored) or the environment, never in a tracked file;
  check a token by its length only (`printf %s "$X" | wc -c`), never print it,
  even partly.
- No commit on `main` (hook `no-commit-to-branch`): work on a branch.
- A tool a `just` recipe calls goes in the devshell (`flake.nix`): `default` for
  the recipes, `hookTools` when a pre-commit hook needs it too (then `.#ci` has
  it). No workaround in the recipe for a missing tool: a clear « run it in nix
  develop » error.
- Space requests out on any site; respect each API's documented limit.

## Common model

Add a field to `Item` only when two sources or two exporters need it;
source-specific values go in `Item.extra`. `Item.from_dict` ignores unknown
keys, so old caches stay readable.

## Checks

```bash
just test
just precommit-ci          # what GitHub runs, in devShells.ci (lint, security, format, test)
```

A new pre-commit hook gets an `alias` (its CI group: lint, security, format,
test, or local when the CI must not run it); a tool it calls goes in `hookTools`
of `flake.nix`, so `devShells.ci` has it. Ruff rules: `[tool.ruff]` in
`pyproject.toml`.

An exporter is tried against the compose instance (`docker compose up -d`):
DVinyl on http://localhost:3099. Image tags stay pinned, at least two weeks old.

Dependencies: `[tool.uv] exclude-newer = "14 days"` keeps packages at least two
weeks old (supply chain); do not remove it.
