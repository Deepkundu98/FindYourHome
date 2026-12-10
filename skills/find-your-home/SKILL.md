---
name: find-your-home
description: Use to find flats by room size and amenities, to add a new city to Find Your Home, or to verify a housing society's real bedroom sizes from builder brochures and RERA plans. Triggers on "find me a flat", "smallest bedroom", "add Bangalore to Find Your Home", "add Bangalore to flat finder", "verify <society>", "research this society", or a Find Your Home GitHub issue titled "Research: ...".
---

# Find Your Home

Find Your Home (https://flat-finder.pages.dev, repo `Deepkundu98/FindYourHome`) puts every housing society in a city on one map. Portal data covers every society; **verified rows** (bedroom sides read from builder brochures or RERA plans) are what make the room filter trustworthy. This skill does three jobs. Pick the one the user asked for.

Work from a clone of the repo: `gh repo clone Deepkundu98/FindYourHome && cd FindYourHome`.

## Rules (all jobs)

- **Never estimate a number.** If a size is not printed, leave it out and say what is missing.
- **Every number keeps its source URL and page** (or slide, or HRERA document name).
- **Primary source beats portal.** Builder brochure or HRERA approved plan > portal floor plan image > portal text. If they disagree, keep the primary value and mention the other.
- **Sanity-check plans against the project's real unit sizes.** Portals sometimes attach another project's plan (one listed "4 BHK 1,133 sq ft" for a project whose smallest unit is 1,890).
- **Report captchas and blocked sites** instead of working around them. Never use anyone's logged-in session or cookies.
- **Crawl politely:** one request per second, cached, resumable (the pipeline already does this).

## Job 1: search

```bash
npx github:Deepkundu98/FindYourHome --city gurgaon --bhk 3,4 --min-bedroom "11'3x12'3" --min-sqft 1620 --amenity squash --likely
```

Explain the verdicts: **match** (every bedroom read and passes), **likely** (rooms read so far pass, not all read), societies with no room data are "not checked yet" and are never shown as matches. Offer Job 3 for the most promising "not checked yet" societies.

## Job 2: add a city

1. Add the city to `data/cities.json`: `name`, Magicbricks city slug (`magicbricks`, as in `magicbricks.com/residential-projects-in-<slug>-nprid`), `bbox` as [south, west, north, east], `center` [lng, lat], `zoom`.
2. Run the pipeline (python 3.9+, no dependencies):
   ```bash
   cd pipeline
   python3 mb_crawl.py list <city>       # list pages, a few minutes
   python3 mb_crawl.py projects <city>   # every project page, ~1 hour for 3,000 projects
   python3 osm_fetch.py <city>           # OSM outlines; retries Overpass mirrors
   python3 build_city.py <city>          # writes web/public/data/<city>.json, -shapes.geojson, cities.json
   ```
3. Check the printed counts: `not_located` should be small, and `other` kinds should be under 1%. Open `cd web && npm run dev` then `http://localhost:5173/?city=<city>` and confirm societies sit on the right neighbourhoods.
4. Run tests: `cd pipeline && uv run --with pytest pytest` and `cd web && npx vitest run --root .. cli web/src`.
5. Open a pull request with the new data files. Do not commit `pipeline/cache/` or `osm_buildings.geojson`.

## Job 2a: read every floor plan, brochure and RERA filing with local OCR (free)

On a Mac (uses the built-in Vision framework, no upload):
```bash
cd pipeline
OCR="uv run --with pyobjc-framework-Vision --with pyobjc-framework-Quartz python"
$OCR plan_ocr.py <city>       # Magicbricks floor plan images (needs jev_reader.py run first for the cross-check, optional)
$OCR brochure_ocr.py <city>   # brochure PDFs: quick scan for plan pages, then 300 dpi tiled OCR
$OCR hrera.py <city>          # Haryana only for now: matches HRERA filings, reads approved building plans
python3 build_city.py <city>
```
Spot-check a few results by eye (open the plan, compare the bedrooms). Pairing bugs show up as tiny "bedrooms".

## Job 2c: read the UP RERA filings of Noida, Greater Noida and Ghaziabad

```bash
cd pipeline
python3 uprera.py <city>      # noida | greater-noida | ghaziabad -> data/verified/<city>-uprera.json
python3 build_city.py <city>
```

`uprera.py` reads the authority's own project registry (`up-rera.in/frm_allprojectdistrictwise.aspx?districtname=`, one list per district: Gautam Buddha Nagar, Ghaziabad and Hapur cover the three cities) and then each promoter's filing (`www.up-rera.in/Frm_View_Project_Details.aspx?id=<numeric registration id>`). Each filing lists the documents filed with the authority: the sanctioned layout and building plans (the approved plans) and the floor plans of all types (the unit brochures), plus the permit, the plot area and the unit table with carpet areas. Documents are linked, never copied.

The site needs no login but its certificate chain is incomplete, so the fetch runs with an unverified TLS context. The registry is a plain GET; the filing page takes about eight seconds to render, so the pages are fetched by four workers behind a rate limiter that still keeps the site to one request per second.

Registrations issued in the new format (`UPRERAPRJ403668/11/2025`) are not in the filing page the authority publishes; those projects keep their registry entry and say that no filing documents are published for them.

## Job 2d: read room sizes out of plans and brochures with a vision model

```bash
cd pipeline
uv run --with pymupdf --with pillow --with numpy --with scipy python brochure_ocr.py <city> --source rera      # the plans filed with the UP RERA
uv run --with pymupdf --with pillow --with numpy --with scipy python brochure_ocr.py <city> --source brochure  # builder brochures
python3 build_city.py <city>
```

A plan is a drawing: the room sizes are printed inside the rooms, in type too small for anything but a careful eye. `brochure_ocr.py` reads them with a vision model on OpenRouter (`vision_client.py`, model `deepseek/deepseek-v4-flash-vision-exp`, key `OPENROUTER_KEY` in `~/.claude/.env`). It runs on any platform: PyMuPDF does what poppler used to do.

The rules that keep this honest, and that any other reader here must follow too:

- **The code finds the flats, the model reads them.** The model cannot be trusted to point at a flat: asked where the flats were on a real sheet, it answered with a tidy 3x2 grid that was not where the flats were. `flat_finder.py` finds them from the ink of the drawing instead, and each is cut out and read on its own, so one flat's rooms are never mixed with the next one's.
- **A cut-out that is not one flat is not read.** A flat drawn small on a big sheet has labels a few pixels tall, and a dimension printed in eight pixels is not read, it is guessed: two guesses agree on the same invention. So a cut-out too small to hold legible labels is skipped, and so is a cut-out much wider than it is tall, which is a row of flats drawn side by side rather than one home.
- **Two reads, made differently, must agree.** Every flat is read twice: once as it is drawn, once as black on white. A dimension crossed by a line is ambiguous in grey and clear in black and white, so the two renderings genuinely disagree when one of them misreads a digit. A size is published only where both reads report it, and the smaller of the two is published, so a room is never overstated. A one-digit difference (3050 read as 3000) is tolerated; anything larger is a disagreement and the room is not published at all.
- **The model reads, the code judges.** The model returns room labels and the size strings it can see. `plan_reader.py` decides what counts as a bedroom, rejects an impossible size (a bedroom under 8 ft wide) and rejects a read that does not describe a flat at all (six bedrooms of exactly one size, two kitchens, more bedrooms than the flat's printed type).
- **A machine read is never a match.** These readings are "likely", the tier every other machine read gets. Only a person gets "match".
- **Every answer is cached on disk** by the hash of the prompt and the image, so an interrupted run continues where it stopped and a repeated run costs nothing.

Check a few readings by eye before publishing them: open the plan, magnify the room, and compare. The plan is a raster scan, so a dimension crossed by a line is genuinely ambiguous at the source, and that is why the second read is made in black and white.

The run is resumable: a document that has been read is never read again, and the readings are written out as they finish.

## Job 2e: import what is new in a city

```bash
cd pipeline
python3 incremental.py <city>              # gurgaon | noida | greater-noida | ghaziabad
python3 incremental.py --all              # the four built cities, one after another
python3 incremental.py <city> --with-osm   # also ask OpenStreetMap for building footprints again
python3 incremental.py <city> --read-plans # and read the plans of the new documents (spends tokens)
```

Builders launch projects and the authority registers them, so a city changes. This command pulls only
what is new: the portal's list pages are read again and the projects they name are merged into the
index, the project pages that are not on disk yet are downloaded, the city is rebuilt, the authority's
registry is read again so a registration made since the last run is picked up, and the city is rebuilt
with the new filings.

The rules of an incremental run:

- **The lists only grow.** A project the portal stops listing stays in the data, a building is never dropped and a filing already read is never fetched again. A project page that came back without a location is fetched once more.
- **A blocked page is not data.** A list page with no project cards, or a project page with no state in it, is thrown away and the cached copy is kept, so a captcha cannot empty the index.
- **No tokens without being asked.** The import asks no vision model. Reading plans costs money, so it is a separate flag.
- **Say what was added.** The command prints the before and after counts; report them, and report a blocked or captcha'd portal as such.

## Job 2b: read every floor plan image in a city with Jev (fast, cheap)

`python3 pipeline/jev_reader.py <city>` sends each Magicbricks floor plan image to Jev (TypeSafe, key `JEV_KEY` in `~/.claude/.env`, images need the `TypeSafe-Danger-Zone-Images: true` header). Jev answers typed questions only, so sizes are asked as multiple choice (narrowest bedroom side, 3-inch steps) and as yes/no ladders ("every bedroom's long side is at least 12'?", "at least 130 sq ft?"). Only confident answers count (choice confidence 0.75, yes 0.75, no 0.3); the result is a cautious lower bound, never an overstatement. Images that are 3D renders without printed sizes are skipped. Spot-check a sample by eye before publishing, then rebuild with `build_city.py`. Hand checks (Job 3) always outrank AI reads.

## Job 3: verify a society

1. **Find the primary sources.** Search for the builder brochure PDF (developer site, then mirrors) and the state RERA filing (Haryana: haryanarera.gov.in, Uttar Pradesh: up-rera.in, Karnataka: rera.karnataka.gov.in, Maharashtra: maharera.maharashtra.gov.in). The Magicbricks `brochure_url` in the city JSON is a good start. Firecrawl works well for finding and fetching these.
2. **Read the floor plans.** Download each file into its own new folder. Render pages with `pdftoppm -r 150 file.pdf page` (300 dpi when labels are small) and read the room labels with vision. Fall back to `tesseract` OCR.
3. **Record every bedroom of each unit type exactly as printed**, in `data/verified/<city>.json`:
   ```json
   {
     "name": "Pioneer Araya", "match": ["Pioneer Araya"], "sector": "62",
     "amenities": { "squash": { "value": "yes", "source": "<brochure url>", "page": "12" } },
     "unit_types": [
       { "label": "4 BHK 4,279", "bhk": 4, "super_sqft": 4279,
         "bedrooms": ["12'10\"x16'4\"", "12'2\"x14'11\"", "12'2\"x14'11\"", "16'0\"x19'5\""],
         "confidence": "primary", "source": "<brochure url>", "page": "18" }
     ]
   }
   ```
   - Sides as printed: feet-inches `12'10"x16'4"` or millimetres `3350x3750`.
   - List every bedroom. If the plan only says the unlisted ones are larger (e.g. "master larger"), add `"others_larger": true`. If you only know the smallest room, add `"smallest_only": true`. Both of these give "likely", not "match".
   - `match` holds names as they appear on Magicbricks; `sector` must match the portal locality (leave it null if the portal uses a road name).
   - Label areas honestly: `super_sqft` vs `carpet_sqft`.
4. Rebuild and check: `python3 pipeline/build_city.py <city>` must report the society as verified, then open `/?city=<city>&open=<society id>` and confirm the card shows your rows with page links.
5. Open a pull request. If it came from a "Research: <society>" issue, reference the issue.

## Output to the user

Say what changed and whether it worked: societies verified (with pass or fail against the user's criteria), what could not be read and why, and links (`https://flat-finder.pages.dev/?city=<city>&open=<id>`).
