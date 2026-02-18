# VS-Battle-TCG scraper prototype

Python prototype to scrape a VS Battles Wiki profile URL and convert it into a deterministic JSON payload for card generation.

## What it does

- Fetches a profile by URL via the MediaWiki API
- Parses character template fields from wikitext
- Normalizes profile fields while **ignoring uncertainty qualifiers** (`likely`, `possibly`, `at least`) and keeping the listed tier/rank value
- Resolves the profile's primary image file URL and includes it in generated cards
- Emits one or more character card variants based on profile keys/forms

## Usage

```bash
python scraper.py "https://vsbattles.fandom.com/wiki/Saitama" -o output/saitama_cards.json
```

## Output shape

The generated JSON includes:

- `source`: source URL/title/image metadata
- `normalized_profile`: parsed profile fields
- `cards`: generated character variants with stats and ability/resistance/weakness tags

## Running tests

```bash
python -m unittest discover -s tests
```
