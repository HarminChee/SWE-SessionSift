"""Offline checks for the relative links and artwork on the repository pages."""

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINKS = re.compile(r'(?:(?:href|src)="([^"]+)"|\[[^\]\n]*\]\(([^)\s]+)\))')


def anchors(page: Path) -> set[str]:
    source = page.read_text(encoding="utf-8")
    result = set(re.findall(r'<a name="([^"]+)"', source))
    for title in re.findall(r"^#+ (.+)$", source, re.M):
        title = re.sub(r"<[^>]+>", "", title).strip().lower()
        result.add(re.sub(r"[^\w -]", "", title).replace(" ", "-"))
    return result


class DocumentationTests(unittest.TestCase):
    def test_local_links_and_sections(self):
        for page in (ROOT / "README.md", ROOT / "CONTRIBUTING.md", *ROOT.glob("docs/*.md")):
            for html, markdown in LINKS.findall(page.read_text(encoding="utf-8")):
                link = urlsplit(html or markdown)
                if link.scheme or link.netloc:
                    continue
                with self.subTest(page=page.name, target=link.geturl()):
                    target = (page.parent / unquote(link.path)).resolve() if link.path else page
                    self.assertTrue(target.is_relative_to(ROOT))
                    self.assertTrue(target.exists(), f"Missing local target {target}")
                    if link.fragment and target.suffix == ".md":
                        self.assertIn(unquote(link.fragment), anchors(target))

    def test_scalable_artwork(self):
        for asset in ROOT.glob("docs/assets/**/*.svg"):
            with self.subTest(asset=asset.name):
                root = ET.parse(asset).getroot()
                self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertIn("viewBox", root.attrib)
