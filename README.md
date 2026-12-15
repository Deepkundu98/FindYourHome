# Find Your Home

Every housing society in a city on one night map. Set the smallest bedroom you can live with, size, BHK, amenities and budget, and watch the societies that fit light up. Every number links to where it came from.

Four cities are live. Gurugram is the deepest: its societies carry room sizes read from builder brochures and HRERA plans. Noida, Greater Noida and Ghaziabad are built the same way and are fully searchable. Their societies also carry their own UP RERA filing: the registration, the promoter, the sanctioned layout and building plans (the approved plans) and the floor plans of all types that the promoter filed with the authority. Those plans are now read for room sizes as well, by a vision model that reads every flat twice and publishes only what both reads agree on.

| City | Societies on the map | Homes for sale | Homes for rent | RERA filings read | Room sizes read from plans |
|---|---|---|---|---|---|
| Gurugram | 2,563 | 22,039 | 7,371 | HRERA, on request | 11 read by hand, 503 societies read from plans (3,549 bedroom sizes) |
| Noida | 1,306 | 10,021 | 3,943 | 322 UP RERA projects, 1,962 approved plans and floor plans | 174 societies read from plans (623 bedroom sizes) |
| Greater Noida | 1,207 | 8,578 | 1,943 | 289 UP RERA projects, 1,218 approved plans and floor plans | 133 societies read from plans (440 bedroom sizes) |
| Ghaziabad | 2,398 | 7,440 | 1,283 | 310 UP RERA projects, 1,367 approved plans and floor plans | 50 societies read from plans (183 bedroom sizes) |

Projects come from Magicbricks and building outlines from OpenStreetMap. Bengaluru and Mumbai are configured but not yet crawled.

## What the colours mean

- **Bright**: matches your search.
- **Amber**: likely. The rooms we have read pass, but not every bedroom has been read yet.
- **Faint outline**: not checked yet. We have no room sizes for it, so it is neither a pass nor a fail.
- **Dark**: does not match.

Building shapes come from OpenStreetMap where they are mapped. Where they are not, towers are drawn from the listed tower count and say "approximate shape" on the card. Shapes are visual only; data numbers are never estimated.

## How bedroom sizes are read

Four sources, most trusted first. Each unit on a card says which one it came from.

1. **Checked by hand**: rooms read from builder brochures or HRERA plans by a person, page cited (`data/verified/<city>.json`).
2. **OCR of a floor plan image**: macOS's built-in text recognition reads every printed size on the plan; code pairs each size with its own room label and takes the smallest bedroom. Free and local (`pipeline/plan_ocr.py`). Where Jev also read the plan, the two must agree within 2 inches.
3. **OCR of brochures and HRERA filings**: the same reading on brochure pages and HRERA "approved building plans" (`pipeline/brochure_ocr.py`, `pipeline/hrera.py`). A page can hold two unit plans, so these are never "complete": a failing room still fails, passing rooms only make a society "likely".
4. **Jev (TypeSafe)**: a fast typed-decision model that answers multiple-choice and yes/no questions about the plan image (`pipeline/jev_reader.py`). Used as a cross-check and a fallback. In spot checks it overstated a room about 1 time in 10, so a Jev-only reading is never more than "likely".
5. **A vision model on the plan itself** (`pipeline/plan_reader.py`): the room sizes are printed inside the rooms of a drawing, so they are read twice, in two different renderings, and only what both reads agree on is published. See "Reading the plans with a vision model" below.

Bedrooms under 8 ft wide are dropped as mis-pairings. Plans that are 3D renders without printed sizes are skipped.

Only Gurugram has plans read by a person, so only its societies can be "verified". Everywhere else a reading is a machine reading and stops at "likely". In a city with no verified rows, the smallest-bedroom filter falls back to a cautious lower bound fitted on Gurugram's verified unit types (a housing-geometry relation, and a lower bound never overstates a room). The card and the about-prices note say where the estimate came from.

## The Uttar Pradesh filings

For Noida, Greater Noida and Ghaziabad the authority's own registry and every promoter's filing are read (`pipeline/uprera.py`). Each card then shows the UP RERA registration number, the promoter, the registration date, the plot area, the permits and the unit table the promoter filed (carpet area per BHK), with links to the approved plans and the unit brochures filed with the authority. The documents are only linked, never copied.

Two things are worth knowing about the site. It serves an incomplete certificate chain, so the fetch runs with an unverified TLS context. And registrations in the new format (`UPRERAPRJ403668/11/2025`) have no filing page published yet, so those projects keep their registry entry and say that no filing documents are published for them. In all, 921 of the 929 Uttar Pradesh societies that carry a RERA number were matched to their filing; the remaining eight are registrations the authority does not publish for these districts.

## Reading the plans with a vision model

A filed plan is a drawing, not a table: the room sizes are printed inside the rooms, in type too small for anything but a careful eye. `pipeline/brochure_ocr.py` reads them with a vision model on OpenRouter (`pipeline/vision_client.py`, model `deepseek/deepseek-v4-flash-vision-exp`, key in `~/.claude/.env`).

The rules that keep this honest:

- **The code finds the flats, the model reads them.** The model cannot be trusted to point at a flat: asked where the flats were on a real sheet, it answered with a tidy 3x2 grid that was not where the flats were. The flats are found instead from the ink of the drawing, and each one is cut out and read on its own, so one flat's rooms are never mixed with the next one's.
- **A cut-out that is not one flat is not read.** A flat drawn small on a big sheet has labels a few pixels tall, and a dimension printed in eight pixels is not read, it is guessed: two guesses agree on the same invention. So a cut-out too small to hold legible labels is skipped, and so is a cut-out much wider than it is tall, which is a row of flats drawn side by side rather than one home.
- **Two reads, made differently, must agree.** Every flat is read twice: once as it is drawn, once as black on white. A dimension crossed by a line is ambiguous in grey and clear in black and white, so the two renderings genuinely disagree when one of them misreads a digit. A size is published only where both reads report it, and the smaller of the two is the one published, so a room is never overstated. A one-digit difference (3050 read as 3000) is tolerated; anything larger is a disagreement and the room is not published.
- **The model reads, the code judges.** The model returns room labels and the size strings it can see. The code decides what counts as a bedroom, rejects an impossible size, and rejects a read that does not describe a flat at all (six bedrooms of exactly one size, two kitchens, more bedrooms than the flat's printed type).
- **A machine read is never a match.** These readings are "likely", the tier every other machine read gets. Only a person gets "match".
- **Every answer is cached on disk** by the hash of the prompt and the image, so an interrupted run continues where it stopped and a repeated run costs nothing.

The run is polite and resumable: one document at a time, one second between requests to the authority, and the readings are written out as they finish.

```bash
uv run --with pymupdf --with pillow --with numpy --with scipy python brochure_ocr.py noida greater-noida ghaziabad --source rera
uv run --with pymupdf --with pillow --with numpy --with scipy python brochure_ocr.py gurgaon noida greater-noida ghaziabad --source brochure
```

`run_reader.py` is the same thing with the loop built in: it keeps going until there is nothing left to read and then rebuilds the cities, so a run that is interrupted can simply be started again.

## Buy or rent

Every society shows buy prices and monthly rents per BHK: medians, ranges and counts of live Magicbricks listings (22,039 homes for sale and 7,371 for rent in Gurugram; every city is measured the same way). Where a society has no listings, the site shows **our estimate, marked "~"**, with the working shown:

- rent from price (or price from rent) using the rental yield measured on 960 society and BHK pairs that have both (about 2.5% of the price per year, correlation between log price and log rent 0.91), using the locality's own yield where it has at least 4 pairs;
- when there are no listings at all, unit size x the project's price per sq ft, then rent via yield.

The yield is fitted per city, so Gurugram and Noida each use their own market.

Cards also show resident ratings by category, review snippets, the 5-year price per sq ft trend, and links to Google Maps (with Google reviews) and directions.

## Commute to work

Open any society and a **Commute to work** box shows how far it is from the offices people in these cities work at. The five nearest offices are listed first; a dropdown reaches every other. Pick your office once and the choice is remembered, so every society you open after that shows its distance to your office. Each row links to Google Maps directions and to the office's point on OpenStreetMap.

The offices are a curated seed in `data/offices.json`: company campuses (Infosys, HCL, Adobe, American Express, Ericsson, Genpact and others) and the business parks they sit in (DLF Cyber City, Udyog Vihar, Logix Cyber Park). Every point is an OpenStreetMap feature and links back to it. Distances are straight-line (haversine), never a road estimate, and the note under the box says so. Nothing is estimated.

Each office names the city it is in and the metro that city belongs to, and `pipeline/offices.py` rejects a row whose metro disagrees with `data/cities.json`. The app shows the offices of the metro the open city is in, so this keeps a published office from being one the site quietly leaves out.

To add or move an office, edit `data/offices.json` and publish it:

```bash
cd pipeline && python offices.py
```

## Download the data

- `/data/<city>-societies.csv`: one row per society (location, type, listings, buy and rent medians and estimates per BHK, ratings, amenities, the RERA registration and promoter, links to the approved plans and floor plans, links).
- `/data/<city>-units.csv`: one row per unit type, with bedroom sizes and sources.
- "Export these results" on the site downloads whatever your filters currently match.

## Use it inside Claude (connector)

Find Your Home is an MCP server at `https://flat-finder.pages.dev/mcp`. In Claude, add a custom connector with that URL, then ask things like "3 BHK in Gurgaon under ₹80k rent, every bedroom at least 11 by 12, park within 500 m". Tools: `search_societies` (any sector, budget, size, amenity, distance; up to 200 results per call), `breakdown` (group by sector, BHK, amenity, metro distance or rent band), `list_localities`, `get_society` (with reviews and rating categories), `compare_societies`. Listing prices that look like typos are flagged with a reason and not used for filtering.

## Search from a terminal

```bash
npx github:Deepkundu98/FindYourHome --bhk 3,4 --min-bedroom "11'3x12'3" --min-sqft 1620 --amenity squash --likely
npx github:Deepkundu98/FindYourHome --bhk 3 --max-rent 80k --amenity pool
```

## Use it with Claude Code

`skills/find-your-home/SKILL.md` is a Claude Code skill, named `find-your-home`. Copy it into `~/.claude/skills/find-your-home/` and ask Claude to "add Bangalore to Find Your Home", "verify Ireo Skyon", or "find me a 3 BHK with every bedroom at least 11 by 12 feet". It follows the same rules as this repo: primary sources first, never estimate, every number keeps its page.

## Run it

```bash
# data
cd pipeline
python3 mb_crawl.py list gurgaon && python3 mb_crawl.py projects gurgaon   # polite, cached, resumable
python3 osm_fetch.py gurgaon
python3 uprera.py noida            # UP RERA filings: noida | greater-noida | ghaziabad
python3 build_city.py gurgaon                                               # -> web/public/data/
python3 offices.py                                                          # validate data/offices.json -> web/public/data/offices.json

# room sizes out of plans and brochures, read by a vision model (resumable; rebuilds when done)
uv run --with pymupdf --with pillow --with numpy --with scipy python run_reader.py rera noida greater-noida ghaziabad
uv run --with pymupdf --with pillow --with numpy --with scipy python run_reader.py brochure gurgaon noida greater-noida ghaziabad

# site
cd ../web && npm install && npm run dev
```

Tests: `cd pipeline && uv run --with pytest pytest` and `cd web && npx vitest run --root .. cli web/src`.

Cities live in `data/cities.json`. Gurugram, Noida, Greater Noida and Ghaziabad are built; Bengaluru and Mumbai are configured and need the pipeline run (see the skill, Job 2).

## Import what is new

A city changes: builders launch new projects and the authority registers new ones. One command pulls
only what is new and leaves everything else alone:

```bash
cd pipeline
python3 incremental.py noida            # gurgaon | noida | greater-noida | ghaziabad
python3 incremental.py --all            # the four built cities, one after another
```

It runs six steps: the portal's list pages are read again and the projects they name are merged into
the index, the project pages that are not on disk yet are downloaded, OpenStreetMap is asked again for
the building footprints (only with `--with-osm`), the city is rebuilt, the authority's registry is
read again so a registration made since the last run is picked up, and the city is rebuilt again with
the new filings. It prints what the run added:

```
  portal projects         1383 -> 1387   (+4)
  societies on the map    1306 -> 1310   (+4)
  RERA matched             322 -> 324   (+2)
```

Every list only grows. A project the portal stops listing stays in the data, a building is never
dropped and a filing already read is never fetched again. A page that comes back blocked or with a
captcha is thrown away and the cached copy is kept, so a blocked run cannot damage the data.

The command asks no vision model and spends no tokens. Reading the plans of the new documents is a
separate, deliberate step, because it costs money:

```bash
python3 incremental.py noida --read-plans   # reads the new plans, then rebuilds
```

Press `/` to search for a society. The Streets button switches to a street map with road and sector names.

Useful links: `?city=gurgaon`, `?map=streets` or `?map=light`, `?preset=example` loads the example search, `?open=<society id>` opens one society, `?nointro` skips the globe fly-in.

## Add verified research

Verified rows live in `data/verified/<city>.json`. Each unit type lists its bedrooms exactly as printed (`12'10"x16'4"` or millimetres `3350x3750`) with the source URL and page. Open a pull request, or use "Research this society" on any card to request one.

## Sources

Magicbricks project pages (listing facts, live sale and rent listings, resident ratings and reviews), OpenStreetMap contributors (outlines, ODbL), Esri World Imagery (basemap), OpenFreeMap (roads and city buildings), state RERA filings (HRERA Gurugram, UP RERA) and builder brochures (verified rows).
