"""Verify publication highlights and news announcements against the paper-level JCR records."""
import json
import math
import re
import statistics
import unittest
from collections import Counter
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parents[2]


class PublicationMetricTests(unittest.TestCase):
    def test_news_ranks_match_the_papers_they_cover(self):
        papers = json.loads((ROOT / 'tools/jcr_data.json').read_bytes())['papers']
        index = json.loads((ROOT / 'tools/post_index.json').read_bytes())['news2']
        headlines = {int(row['seq']): row['title'] for row in index}
        for paper in papers:
            for news_id in paper.get('news_ids', []):
                with self.subTest(news_id=news_id, paper=paper['title']):
                    doc = html.parse(str(ROOT / f'board/news/{news_id}.html'))
                    title = doc.xpath('string(//article//h3)')
                    self.assertEqual(title, headlines[news_id])
                    self.assertIn(paper['quartile'], title)
                    body = doc.xpath('//*[@class="post_body"]')[0].text_content()
                    english, korean = body.split('한국어', 1)
                    top = math.ceil(100 * paper['rank'] / paper['total'])
                    # Only ranks within the top decile have whole-percentage badges.
                    expected = {str(top)} if top <= 10 else set()
                    for text, label in [(title, 'Top'), (english, 'Top'), (korean, '상위')]:
                        self.assertEqual(set(re.findall(label + r'\s*(\d+)\s*%', text, re.I)), expected)
                    for quartile in re.findall(r'\bQ[1-4]\b', body):
                        self.assertEqual(quartile, paper['quartile'])

    def test_highlights_and_filters(self):
        ranks = json.loads((ROOT / 'tools/jcr_data.json').read_bytes())['papers']
        indexed = [r for r in ranks if r['edition'] in ('SCIE', 'SSCI')]
        works = json.loads((ROOT / 'tools/fwci_data.json').read_bytes())['works']
        for page in sorted((ROOT / 'publications').rglob('index.html')):
            with self.subTest(page=page):
                doc = html.parse(str(page))
                pubs = doc.xpath('//li[@class="pub"]')
                titles = [p.find('.//h4').text_content() for p in pubs]
                self.assertEqual(len(titles), len(set(titles)))
                self.assertCountEqual(titles, [r['title'] for r in works])
                self.assertEqual({p.find('.//h4').text_content(): p.get('data-cat') for p in pubs},
                                 {r['title']: r['cat'] for r in works})
                journals = [p for p in pubs if p.get('data-cat') == 'international-journals']
                self.assertEqual(len(journals), len(ranks))
                for p in journals:
                    with self.subTest(title=p.find('.//h4').text_content()):
                        (rank,) = [r for r in ranks if p.find('.//h4').text_content().lower().startswith(r['title'].lower())
                                   and str(r['year']) == p.get('data-year')]
                        expected = []
                        if rank['edition']:
                            expected = [rank['edition'], rank['quartile']]
                            if 10 * rank['rank'] <= rank['total']:
                                expected.append(f"Top {math.ceil(100 * rank['rank'] / rank['total'])}%")
                        self.assertEqual(p.xpath('.//p[@class="pub_m"]/span/text()'), expected)
                q1 = sum(r['quartile'] == 'Q1' for r in indexed)
                top = sum(20 * r['rank'] <= r['total'] for r in indexed)
                intl = [p for p in pubs if p.get('data-cat') == 'international-conference']
                chi = sum('CHI Conference' in p.xpath('string(.//*[@class="venue"])') for p in intl)
                vals = [r['fwci'] for r in works if r['fwci'] is not None]
                expected = [str(len(pubs)), f'{100*q1/len(indexed):.0f}%', f'{100*top/len(indexed):.0f}%',
                            f'{100*chi/len(intl):.0f}%', f'{statistics.mean(vals):.1f}']
                self.assertEqual(doc.xpath('//*[@class="pubhi_num"]/text()'), expected)
                for label, count in [('Q1 Journal Publications', q1), ('Top 5% Journal Publications', top)]:
                    detail = doc.xpath('//p[@class="pubhi_lab" and text()=$label]/following-sibling::p[1]/text()',
                                       label=label)
                    self.assertEqual(detail, [f'{count} of {len(indexed)} SSCI/SCIE-indexed journal articles'])
                (abstract,) = doc.xpath('//li[.//a[contains(@href, "S0022-510X(23)00842-0")]]')
                self.assertEqual(abstract.get('data-cat'), 'abstracts')
                self.assertFalse(abstract.xpath('.//p[@class="pub_m"]/span'))
                for attr in ('data-year', 'data-cat'):
                    for key, count in Counter(p.get(attr) for p in pubs).items():
                        (label,) = doc.xpath('//button[@data-val=$key]/text()', key=key)
                        self.assertTrue(label.endswith(f'({count})'))

    def test_ile_rank_uses_same_year_in_news_and_publications(self):
        (ile,) = [r for r in json.loads((ROOT / 'tools/jcr_data.json').read_bytes())['papers']
                  if r['journal'] == 'Interactive Learning Environments']
        top = math.ceil(100 * ile['rank'] / ile['total'])
        news = html.parse(str(ROOT / 'board/news/155.html'))
        self.assertIn(f'Top {top}%', news.xpath('string(//h3)'))
        body = ' '.join(news.xpath('//*[@class="post_body"]')[0].text_content().split())
        self.assertIn(f'Top {top}%', body)
        self.assertIn(f'상위 {top}%', body)
        self.assertIn(f"{ile['total']}종 중 공동 {ile['rank']}위", body)
        self.assertIn(f"{ile['jcr']} JCR", body)
        for page in (ROOT / 'publications').rglob('index.html'):
            doc = html.parse(str(page))
            badge = doc.xpath('//li[.//*[@class="venue" and text()=$journal]]//span[@class="bdg bdg-top"]',
                              journal=ile['journal'])[0]
            self.assertEqual(badge.text, f'Top {top}%')
            self.assertIn(f"{ile['rank']}/{ile['total']}", badge.get('title', ''))
            self.assertIn(str(ile['jcr']), badge.get('title', ''))
