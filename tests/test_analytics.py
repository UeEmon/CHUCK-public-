from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import analytics

BROWSER='Mozilla/5.0 (Macintosh) Safari/605.1.15'


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'a.sqlite3'
        self.now=datetime(2026,12,4,3,0,tzinfo=timezone.utc)
        self.store=analytics.Analytics(lambda:sqlite3.connect(self.db),retention_days=30,clock=lambda:self.now)

    def test_counts_are_grouped_by_jst_day(self):
        self.store.page('/','198.51.100.1',BROWSER)
        self.store.page('/index.html','198.51.100.1',BROWSER)
        self.store.page('/catalog.html','198.51.100.2',BROWSER)
        self.store.add('api','/api/predict');self.store.add('limited','/api/mesh');self.store.add('lang','en',user_agent=BROWSER)
        self.now=datetime(2026,12,4,16,0,tzinfo=timezone.utc) # 01:00 JST on the 5th
        self.store.page('/','198.51.100.1',BROWSER)
        r=self.store.report(2)
        self.assertEqual([d['day'] for d in r['days']],['2026-12-04','2026-12-05'])
        first,second=r['days']
        self.assertEqual((first['page_views'],first['visitors'],first['api_calls'],first['api_limited']),(3,2,1,1))
        self.assertEqual((second['page_views'],second['visitors']),(1,1))
        self.assertEqual(r['pages'],{'/':3,'/catalog.html':1})
        self.assertEqual((r['api'],r['limited'],r['languages']),({'/api/predict':1},{'/api/mesh':1},{'en':1}))
        self.assertEqual(r['summary']['visitors'],3)
        today=self.store.report(1)  # 「本日」
        self.assertEqual(([d['day'] for d in today['days']],today['summary']['page_views'],today['summary']['visitors']),(['2026-12-05'],1,1))

    def test_addresses_are_not_stored_and_hashes_change_daily(self):
        self.store.page('/','203.0.113.7',BROWSER)
        first=self.store.visitor(self.store.today(),'203.0.113.7',BROWSER)
        self.now=datetime(2026,12,5,3,0,tzinfo=timezone.utc)
        self.assertNotEqual(self.store.visitor(self.store.today(),'203.0.113.7',BROWSER),first)
        c=sqlite3.connect(self.db);self.addCleanup(c.close)
        dump='\n'.join(c.iterdump())
        self.assertNotIn('203.0.113.7',dump);self.assertNotIn('Safari',dump)

    def test_bots_are_counted_apart(self):
        for agent in ('','curl/8.0','Googlebot/2.1','Python-urllib/3.12'):self.store.page('/','192.0.2.1',agent)
        self.store.add('api','/api/predict',user_agent='curl/8.0')
        r=self.store.report(1)
        self.assertEqual((r['summary']['page_views'],r['summary']['visitors'],r['summary']['bots'],r['summary']['api_calls']),(0,0,4,1))

    def test_old_days_are_deleted(self):
        self.now=datetime(2026,10,1,3,0,tzinfo=timezone.utc)
        self.store.page('/','192.0.2.1',BROWSER)
        self.now=datetime(2026,12,4,3,0,tzinfo=timezone.utc)
        self.store.page('/','192.0.2.1',BROWSER)
        c=sqlite3.connect(self.db);self.addCleanup(c.close)
        self.assertEqual(c.execute('SELECT DISTINCT day FROM analytics_counts').fetchall(),[('2026-12-04',)])
        self.assertEqual(c.execute('SELECT DISTINCT day FROM analytics_visitors').fetchall(),[('2026-12-04',)])

    def test_countries_count_each_visitor_once_a_day(self):
        self.store.country=lambda address:{'198.51.100.1':'JP','198.51.100.2':'US'}.get(address,'--')
        for address in ('198.51.100.1','198.51.100.1','198.51.100.2','192.0.2.9'):self.store.page('/',address,BROWSER)
        self.store.page('/','198.51.100.1','Googlebot/2.1')
        self.assertEqual(self.store.report(1)['countries'],{'JP':1,'US':1,'--':1})
        dump='\n'.join(sqlite3.connect(self.db).iterdump())
        self.assertNotIn('198.51.100',dump)

    def test_features(self):
        self.store.add('feature','coverage',user_agent=BROWSER);self.store.add('feature','coverage',user_agent=BROWSER)
        self.store.add('feature','mesh',user_agent='curl/8')
        self.assertEqual(self.store.report(1)['features'],{'coverage':2})

    def test_language_switches(self):
        for value in ('ja>en','ja>en','en>ko'):self.store.add('switch',value,user_agent=BROWSER)
        self.assertEqual(self.store.report(1)['switches'],{'ja>en':2,'en>ko':1})
        self.assertIn('ja>en',analytics.SWITCHES);self.assertNotIn('ja>ja',analytics.SWITCHES)

    def test_errors_never_reach_the_request(self):
        broken=analytics.Analytics(lambda:sqlite3.connect('/nonexistent/dir/x.sqlite3'))
        broken.page('/','192.0.2.1',BROWSER)


if __name__=='__main__':unittest.main()
