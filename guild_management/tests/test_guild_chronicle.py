from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
import tempfile
import unittest

from build_dashboard import publish_dashboard


class GalleryInspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards = []
        self.maps = {}
        self.story_open = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "details" and values.get("id") == "story":
            self.story_open = "open" in values
        if tag == "a" and "data-slug" in values:
            self.cards.append(values)
        if tag == "button" and "data-area" in values:
            self.maps[values["data-area"]] = values["data-image"]


class GuildChronicleTests(unittest.TestCase):
    def test_resource_navigation_and_chapter_two_media_on_a_clean_build(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            publish_dashboard(output)
            route = "/resources/guild-chronicle/"
            chapters = output / route.strip("/")
            library = (output / "resources/index.html").read_text()
            self.assertIn(f'href="{route}"', library)

            index = (chapters / "index.html").read_text()
            reserved, featured = re.findall(r"<li\b[^>]*>(.*?)</li>", index, re.DOTALL)
            self.assertIn("Chapter 1", reserved)
            self.assertIn("Reserved", reserved)
            self.assertNotIn("<a ", reserved)
            self.assertIn(f'href="{route}chapter-2/"', featured)

            chapter = (chapters / "chapter-2/index.html").read_text()
            self.assertIn('href="/resources/" aria-current="page"', chapter)
            self.assertIn(f'href="{route}"', chapter)
            self.assertIn("Read 3 Point’s story", chapter)
            gallery = GalleryInspector()
            gallery.feed(chapter)
            self.assertTrue(gallery.story_open, "The chapter should open with the story expanded")
            counts = Counter(card["data-section"] for card in gallery.cards)
            self.assertEqual(counts, {"left": 22, "right": 22, "riders": 4})
            self.assertEqual(len({card["data-slug"] for card in gallery.cards}), 48)
            self.assertEqual(set(gallery.maps), set(counts))
            for attribute in ("href", "data-avatar"):
                images = {card[attribute] for card in gallery.cards}
                self.assertEqual(len(images), 48)
                for image in images:
                    self.assertTrue((output / image.lstrip("/")).is_file(), image)
            for image in gallery.maps.values():
                self.assertTrue((output / image.lstrip("/")).is_file(), image)
