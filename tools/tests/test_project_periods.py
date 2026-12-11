from pathlib import Path
import unittest

from lxml import html

ROOT = Path(__file__).resolve().parents[2]
# Project periods from the funding agencies' public records.
PERIODS = {
    # e나라도움, 신명:무감서다, 실적(정산)보고서 / 정산보고서 검증결과
    # 보조사업 ID 20210715000001038337, 수행기관 이스트허그(EASThug)
    '166': ('2021.06.01', '2021.12.12'),
    # 서울시교육청 에듀파인, 계약번호 2022B100005310320010
    '169': ('2022.05.02', '2022.09.30'),
    # 한국생산기술연구원, 2024년 수의계약 현황, 7쪽 450번
    '175': ('2024.12.19', '2025.04.30'),
}


class ProjectPeriodTests(unittest.TestCase):
    def test_verified_periods_on_details_and_lists(self):
        lists = [html.parse(str(ROOT / p)) for p in (
            'research/index.html', 'research/2/index.html', 'research/3/index.html')]
        for project, (start, end) in PERIODS.items():
            with self.subTest(project=project):
                page = html.parse(str(ROOT / 'research/project' / (project + '.html')))
                period = f'{start} ~ {end}'
                body = page.xpath('//*[@class="post_body"]')[0]
                self.assertIn(' / ' + period + ' / ', body.xpath('./p[1]')[0].text_content())
                self.assertEqual(body.xpath('./p[strong="Period:"]')[0].text_content(),
                                 'Period: ' + period)
                for name in ('@name="description"', '@property="og:description"'):
                    self.assertEqual(page.xpath('//meta[' + name + ']/@content'), ['Period: ' + period])
                for listing in lists:
                    dates = listing.xpath('//article[.//h4/a[@href=$a or @href=$b]]/div/time/text()',
                                          a=f'project/{project}.html', b=f'../project/{project}.html')
                    self.assertEqual(dates, [f'{start[:7]} – {end[:7]}'])

    def test_months_in_faculty_project_history(self):
        history = html.parse(str(ROOT / 'members/index.html'))
        for project, name in {
            '166': 'Arts & Technology Grant',
            '169': 'AI-based Education Research Grant',
            '175': 'Visualization of Digital Twin Pilot Model and Synthetic Data Collection Services',
        }.items():
            with self.subTest(project=project):
                (item,) = history.xpath('//li[starts-with(., $year) and contains(., $name) and not(.//li)]',
                                       year=PERIODS[project][0][:4], name=name)
                start, end = PERIODS[project]
                self.assertTrue(item.text_content().startswith(f'{start[:7]}. ~ {end[:7]}.,'))
