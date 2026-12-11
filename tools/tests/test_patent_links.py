import json
import sys
import unittest
from pathlib import Path
from lxml import html

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from build_patents import item


class PatentLinkTests(unittest.TestCase):
    def test_public_titles_open_the_corresponding_application(self):
        rows = {p["filed_no"]: p for p in json.loads(
            (ROOT / "tools/patents_data.json").read_text(encoding="utf-8"))["patents"]}
        for number, expected_id in [("10-2023-0105821", "1020230105821"),
                                    ("10-2023-0103257", "1020230103257")]:
            with self.subTest(number=number):
                data = rows[number]
                el = html.fromstring(item(data, 1))
                links = el.xpath(".//a[@href]")
                self.assertEqual(len(links), 1)
                link = links[0]
                self.assertEqual(link.get("href"), "https://www.kipris.or.kr/khome/detail/"
                                 "newWindow.do?right=kpat&applno=" + expected_id)
                for label in (data["title_en"], data["title"], "KIPRIS"):
                    self.assertIn(label, link.text_content())
                self.assertEqual(link.get("target"), "_blank")
                self.assertIn("noopener", link.get("rel", "").split())

    def test_unpublished_application_keeps_its_title_without_a_link(self):
        data = dict(title="Unpublished invention", inventors="Inventor", assignee="Owner",
                    status="filed", filed_no="10-2026-0110254", filed_on="2026.06.17", year="2026")
        el = html.fromstring(item(data, 1))
        self.assertEqual(el.xpath(".//h4")[0].text_content(), data["title"])
        self.assertFalse(el.xpath(".//a"))
