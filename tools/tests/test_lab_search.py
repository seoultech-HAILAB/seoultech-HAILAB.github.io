import json
import unittest
from pathlib import Path
from urllib.parse import urldefrag

from lxml import html

ROOT = Path(__file__).resolve().parents[2]


class LabSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads((ROOT / "assets/search-index.json").read_bytes())

    def hits(self, query):
        return [r for r in self.index if query.casefold() in
                (r["t"] + " " + r.get("a", "")).casefold()]

    def test_recruitment_queries_open_the_requested_language(self):
        for query, path in [("Join Us", "about/join.html"), ("recruitment", "about/join.html"),
                            ("모집 안내", "about/join.ko.html"), ("연구실 지원", "about/join.ko.html")]:
            with self.subTest(query=query):
                self.assertEqual(self.hits(query)[0]["p"], path)

    def test_publication_search_links_to_each_paper_on_its_visible_page(self):
        works = json.loads((ROOT / "tools/fwci_data.json").read_bytes())["works"]
        records = {r["t"]: r for r in self.index if r["p"].startswith("publications/") and "#" in r["p"]}
        self.assertCountEqual(records, [work["title"] for work in works])
        for work in works:
            with self.subTest(title=work["title"]):
                result = records[work["title"]]
                path, anchor = urldefrag(result["p"])
                doc = html.parse(str(ROOT / path))
                rows = doc.xpath('//li[@class="pub"]')
                page = int(doc.xpath('//nav[@class="pager"]/@data-page')[0])
                visible = rows[(page-1)*10:page*10]
                (row,) = [item for item in visible if item.get("id") == anchor]
                self.assertEqual(row.find(".//h4").text_content(), work["title"])
                for author in row.xpath('string(.//p[@class="authors"])').split(","):
                    self.assertIn(result, self.hits(author.strip()))
                if work.get("doi"):
                    self.assertIn(result, self.hits("https://doi.org/" + work["doi"]))

    def test_patent_titles_and_numbers_reach_the_same_visible_record(self):
        data = json.loads((ROOT / "tools/patents_data.json").read_bytes())["patents"]
        for pat in data:
            with self.subTest(application=pat["filed_no"]):
                queries = [pat["title"], pat["title_en"]]
                for key, label in (("filed_no", "출원번호"), ("reg_no", "등록번호")):
                    if key in pat:
                        queries.extend([pat[key], pat[key].replace("-", ""), f"{label} {pat[key]}"])
                for query in queries:
                    hits = [r for r in self.hits(query) if r["pt"] == "Patent"]
                    self.assertEqual(len(hits), 1, query)
                    self.assertEqual(hits[0]["p"], self.hits(pat["filed_no"])[0]["p"])
                path, anchor = urldefrag(hits[0]["p"])
                doc = html.fromstring((ROOT / path).read_text(encoding="utf-8"))
                rows = doc.xpath('//ol[@class="patlist"]/li')
                n = int(doc.xpath('//nav[@class="pager"]/@data-page')[0])
                target = [r for r in rows[(n-1)*10:n*10] if r.get("id") == anchor]
                self.assertEqual(len(target), 1)
                self.assertIn(pat["title"], target[0].text_content())
