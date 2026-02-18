import unittest

from scraper import cleanup_markup, normalize_value, parse_template_fields, split_keys, split_tags, VSBattlesScraper


SAMPLE_TEMPLATE = """
{{Character
|name = [[Saitama]]
|key = Hero Association Arc | Monster Association Arc
|tier = Likely 5-A
|attack potency = At least 5-A, likely higher
|speed = Massively FTL+
|durability = At least 5-A
|stamina = Very High
|range = Standard Melee Range
|intelligence = Average
|powers and abilities = [[Superhuman Physical Characteristics]], [[Statistics Amplification]], [[Resistance to Pain Manipulation]]
|resistances = [[Pain Manipulation]], [[Mind Manipulation]]
|weaknesses = Overconfident
}}
"""


class ScraperHelpersTests(unittest.TestCase):
    def test_parse_template_fields(self):
        fields = parse_template_fields(SAMPLE_TEMPLATE)
        self.assertEqual(fields["name"], "Saitama")
        self.assertIn("Monster Association Arc", fields["key"])

    def test_uncertain_text_is_trimmed(self):
        self.assertEqual(normalize_value("Likely 5-A"), "5-A")
        self.assertEqual(normalize_value("At least 5-A, likely higher"), "5-A, likely higher")

    def test_markup_cleanup(self):
        self.assertEqual(cleanup_markup("[[Mind Manipulation]]"), "Mind Manipulation")

    def test_key_and_tag_splitting(self):
        self.assertEqual(split_keys("Key 1 | Key 2"), ["Key 1", "Key 2"])
        self.assertEqual(split_tags("A, B; C"), ["A", "B", "C"])

    def test_parse_profile_generates_variants(self):
        scraper = VSBattlesScraper()
        fetched = {
            "source_url": "https://vsbattles.fandom.com/wiki/Saitama",
            "title": "Saitama",
            "canonical_url": "https://vsbattles.fandom.com/wiki/Saitama",
            "wikitext": SAMPLE_TEMPLATE,
            "image_file": "Saitama.png",
            "image_url": "https://example.com/Saitama.png",
        }
        parsed = scraper.parse_profile(fetched)
        self.assertEqual(len(parsed.variants), 2)
        self.assertEqual(parsed.normalized_fields["tier"], "5-A")
        self.assertEqual(parsed.variants[0].image_url, "https://example.com/Saitama.png")


if __name__ == "__main__":
    unittest.main()
