#!/usr/bin/env python3
"""VS Battles wiki profile scraper and card JSON generator.

This module fetches a VS Battles character page via MediaWiki API,
parses key profile fields from the character template wikitext,
and emits a deterministic JSON payload for downstream card generation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass, asdict
from typing import Any
from urllib.parse import quote, unquote, urlencode, urlparse
from urllib.request import Request, urlopen


STAT_FIELDS = {
    "tier": ["tier"],
    "attack_potency": ["attack potency", "attackpotency"],
    "speed": ["speed"],
    "lifting_strength": ["lifting strength", "liftingstrength"],
    "striking_strength": ["striking strength", "strikingstrength"],
    "durability": ["durability"],
    "stamina": ["stamina"],
    "range": ["range"],
    "intelligence": ["intelligence"],
    "powers_and_abilities": ["powers and abilities", "powersandabilities"],
    "resistances": ["resistances"],
    "weaknesses": ["weaknesses"],
    "key": ["key", "keys"],
    "name": ["name"],
    "origin": ["origin"],
}

UNCERTAIN_PREFIXES = (
    "at least",
    "possibly",
    "likely",
    "possibly far higher",
    "likely far higher",
)


@dataclass
class CardVariant:
    name: str
    key: str
    image_url: str | None
    stats: dict[str, str]
    ability_tags: list[str]
    resistance_tags: list[str]
    weakness_tags: list[str]


@dataclass
class ParsedProfile:
    source_url: str
    page_title: str
    canonical_url: str
    image_file: str | None
    image_url: str | None
    raw_fields: dict[str, str]
    normalized_fields: dict[str, str]
    variants: list[CardVariant]


class VSBattlesScraper:
    def __init__(self, timeout_seconds: int = 30) -> None:
        self.timeout_seconds = timeout_seconds

    def fetch_profile(self, url: str) -> dict[str, Any]:
        base_url, title = self._extract_wiki_base_and_title(url)
        api_url = f"{base_url}/api.php"

        parse_params = {
            "action": "parse",
            "page": title,
            "prop": "wikitext|images|displaytitle",
            "format": "json",
            "formatversion": 2,
            "redirects": 1,
        }
        parse_data = self._get_json(api_url, parse_params)
        parse_obj = parse_data["parse"]

        image_file = self._pick_primary_image(parse_obj.get("images", []))
        image_url = self._resolve_image_url(api_url, image_file) if image_file else None

        return {
            "source_url": url,
            "base_url": base_url,
            "title": parse_obj.get("title", title),
            "display_title": parse_obj.get("displaytitle", parse_obj.get("title", title)),
            "canonical_url": f"{base_url}/wiki/{quote(parse_obj.get('title', title).replace(' ', '_'))}",
            "wikitext": parse_obj.get("wikitext", ""),
            "image_file": image_file,
            "image_url": image_url,
        }

    def parse_profile(self, fetched: dict[str, Any]) -> ParsedProfile:
        wikitext = fetched["wikitext"]
        template = extract_first_template(wikitext)
        fields = parse_template_fields(template)

        normalized: dict[str, str] = {}
        for out_key, aliases in STAT_FIELDS.items():
            value = first_matching_field(fields, aliases)
            if value:
                normalized[out_key] = normalize_value(value)

        abilities = split_tags(normalized.get("powers_and_abilities", ""))
        resistances = split_tags(normalized.get("resistances", ""))
        weaknesses = split_tags(normalized.get("weaknesses", ""))

        key_text = normalized.get("key") or "Base"
        keys = split_keys(key_text)
        variants: list[CardVariant] = []

        for key in keys:
            variant_name = f"{normalized.get('name', fetched['title'])} ({key})" if key != "Base" else normalized.get("name", fetched["title"])
            variants.append(
                CardVariant(
                    name=variant_name,
                    key=key,
                    image_url=fetched.get("image_url"),
                    stats={
                        k: normalized[k]
                        for k in (
                            "tier",
                            "attack_potency",
                            "speed",
                            "lifting_strength",
                            "striking_strength",
                            "durability",
                            "stamina",
                            "range",
                            "intelligence",
                        )
                        if k in normalized
                    },
                    ability_tags=abilities,
                    resistance_tags=resistances,
                    weakness_tags=weaknesses,
                )
            )

        return ParsedProfile(
            source_url=fetched["source_url"],
            page_title=fetched["title"],
            canonical_url=fetched["canonical_url"],
            image_file=fetched.get("image_file"),
            image_url=fetched.get("image_url"),
            raw_fields=fields,
            normalized_fields=normalized,
            variants=variants,
        )

    def generate_cards(self, parsed: ParsedProfile) -> dict[str, Any]:
        return {
            "source": {
                "url": parsed.source_url,
                "page_title": parsed.page_title,
                "canonical_url": parsed.canonical_url,
                "image_file": parsed.image_file,
                "image_url": parsed.image_url,
            },
            "parser_policy": {
                "uncertainty_handling": "Ignore uncertainty qualifiers and keep listed tier/rank value",
                "profile_uniqueness": "One profile draft pick may create multiple key-based card variants",
            },
            "normalized_profile": parsed.normalized_fields,
            "cards": [asdict(v) for v in parsed.variants],
        }

    def _get_json(self, api_url: str, params: dict[str, Any]) -> dict[str, Any]:
        query = urlencode(params)
        req = Request(f"{api_url}?{query}", headers={"User-Agent": "VS-Battle-TCG-Scraper/0.1"})
        with urlopen(req, timeout=self.timeout_seconds) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def _extract_wiki_base_and_title(url: str) -> tuple[str, str]:
        parsed = urlparse(url)
        path = parsed.path.strip("/")
        if not path.startswith("wiki/"):
            raise ValueError(f"Expected a /wiki/<Page> URL, got: {url}")
        title = unquote(path.split("/", 1)[1]).replace("_", " ")
        base = f"{parsed.scheme}://{parsed.netloc}"
        return base, title

    @staticmethod
    def _pick_primary_image(images: list[str]) -> str | None:
        for name in images:
            if name.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                return name
        return images[0] if images else None

    def _resolve_image_url(self, api_url: str, image_file: str) -> str | None:
        params = {
            "action": "query",
            "titles": f"File:{image_file}",
            "prop": "imageinfo",
            "iiprop": "url",
            "format": "json",
            "formatversion": 2,
        }
        data = self._get_json(api_url, params)
        pages = data.get("query", {}).get("pages", [])
        if not pages:
            return None
        info = pages[0].get("imageinfo", [])
        if not info:
            return None
        return info[0].get("url")


def extract_first_template(wikitext: str) -> str:
    start = wikitext.find("{{")
    if start == -1:
        return ""
    depth = 0
    for idx in range(start, len(wikitext) - 1):
        pair = wikitext[idx : idx + 2]
        if pair == "{{":
            depth += 1
        elif pair == "}}":
            depth -= 1
            if depth == 0:
                return wikitext[start : idx + 2]
    return wikitext[start:]


def parse_template_fields(template_text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in template_text.splitlines():
        line = line.strip()
        if not line.startswith("|") or "=" not in line:
            continue
        key, value = line[1:].split("=", 1)
        fields[key.strip().lower()] = cleanup_markup(value.strip())
    return fields


def first_matching_field(fields: dict[str, str], aliases: list[str]) -> str | None:
    for alias in aliases:
        if alias in fields:
            return fields[alias]
    for key, value in fields.items():
        if any(alias in key for alias in aliases):
            return value
    return None


def normalize_value(value: str) -> str:
    cleaned = cleanup_markup(value)
    lowered = cleaned.lower()
    for prefix in UNCERTAIN_PREFIXES:
        if lowered.startswith(prefix):
            cleaned = cleaned[len(prefix) :].lstrip(" ,-")
            lowered = cleaned.lower()
    return re.sub(r"\s+", " ", cleaned).strip()


def cleanup_markup(value: str) -> str:
    text = value
    text = re.sub(r"<!--.*?-->", "", text)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = text.replace("'''", "").replace("''", "")
    text = text.replace("<br>", ", ").replace("<br/>", ", ").replace("<br />", ", ")
    return text.strip()


def split_tags(value: str) -> list[str]:
    if not value:
        return []
    chunks = re.split(r",|;|\n", value)
    tags = [c.strip() for c in chunks if c.strip()]
    deduped: list[str] = []
    seen = set()
    for tag in tags:
        low = tag.lower()
        if low not in seen:
            seen.add(low)
            deduped.append(tag)
    return deduped


def split_keys(value: str) -> list[str]:
    if not value:
        return ["Base"]
    keys = [k.strip() for k in re.split(r"\||;|\n", value) if k.strip()]
    return keys or ["Base"]


def run_cli() -> int:
    parser = argparse.ArgumentParser(description="Scrape a VS Battles profile URL and emit card JSON")
    parser.add_argument("url", help="Profile URL, e.g. https://vsbattles.fandom.com/wiki/Saitama")
    parser.add_argument("-o", "--output", default="output/saitama_cards.json", help="Output JSON path")
    parser.add_argument(
        "--wikitext-file",
        help="Optional local wikitext file for offline parsing tests; skips remote fetching if provided",
    )
    args = parser.parse_args()

    scraper = VSBattlesScraper()
    if args.wikitext_file:
        with open(args.wikitext_file, "r", encoding="utf-8") as f:
            local_wikitext = f.read()
        fetched = {
            "source_url": args.url,
            "base_url": "",
            "title": urlparse(args.url).path.split("/")[-1].replace("_", " "),
            "display_title": urlparse(args.url).path.split("/")[-1].replace("_", " "),
            "canonical_url": args.url,
            "wikitext": local_wikitext,
            "image_file": None,
            "image_url": None,
        }
    else:
        fetched = scraper.fetch_profile(args.url)
    parsed = scraper.parse_profile(fetched)
    cards = scraper.generate_cards(parsed)

    output_path = args.output
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(cards, f, indent=2, ensure_ascii=False)

    print(f"Wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())
