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
        # Two views of the app sent no language (their script never ran): counted as unknown, so the languages add up to the app's page views.
        self.assertEqual((r['api'],r['limited'],r['languages']),({'/api/predict':1},{'/api/mesh':1},{'en':1,'--':2}))
        self.assertEqual(sum(r['languages'].values()),r['pages']['/'])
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
        self.assertNotIn('203.0.113.7',dump);self.assertNotIn('605.1.15',dump)  # only the browser family is kept

    def test_bots_are_counted_apart(self):
        # Link previews fetch the page without running its script.
        agents=('','curl/8.0','Googlebot/2.1','Python-urllib/3.12','facebookexternalhit/1.1','WhatsApp/2.23.20.0','Chrome-Lighthouse')
        for agent in agents:self.store.page('/','192.0.2.1',agent)
        self.store.add('api','/api/predict',user_agent='curl/8.0')
        r=self.store.report(1)
        self.assertEqual((r['summary']['page_views'],r['summary']['visitors'],r['summary']['bots'],r['summary']['api_calls']),(0,0,len(agents),1))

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

    def test_user_agents_are_read_coarsely(self):
        for ua,expected in [('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1',('mobile','Safari','iOS')),
                            ('Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 CriOS/140.0 Mobile/15E148 Safari/604.1',('tablet','Chrome','iOS')),
                            ('Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36',('mobile','Chrome','Android')),
                            ('Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 Chrome/140.0 Safari/537.36',('tablet','Chrome','Android')),
                            ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36 Edg/140.0',('desktop','Edge','Windows')),
                            ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) Gecko/20100101 Firefox/140.0',('desktop','Firefox','macOS')),
                            ('Mozilla/5.0 (X11; Linux x86_64) Something',('desktop','other','Linux'))]:
            self.assertEqual(analytics.agent(ua),expected,ua)

    def test_sources_and_campaigns(self):
        self.assertEqual(analytics.source('','chuck.example'),'direct')
        self.assertIsNone(analytics.source('https://chuck.example/?x','chuck.example:443'))
        self.assertEqual(analytics.source('https://www.google.co.jp/search?q=secret','chuck.example'),'google.co.jp')
        self.assertEqual(analytics.source('android-app://com.slack/','chuck.example'),'other')
        self.assertEqual(analytics.campaign('ref=Pamphlet-2026'),'pamphlet-2026')
        self.assertEqual(analytics.campaign('utm_source=x&utm_medium=qr'),'x')
        self.assertIsNone(analytics.campaign('ref=<script>'))
        self.store.page('/','192.0.2.1',BROWSER,'https://www.google.com/search?q=hf','chuck.example','ref=pamphlet')
        self.store.page('/catalog.html','192.0.2.1',BROWSER,'https://chuck.example/','chuck.example','')
        r=self.store.report(1)
        self.assertEqual((r['sources'],r['campaigns']),({'google.com':1},{'pamphlet':1}))
        self.assertEqual(r['page_hours'],{'4-12':2})  # Friday 12:00 JST
        self.assertEqual((r['devices'],r['browsers'],r['systems']),({'desktop':1},{'Safari':1},{'macOS':1}))
        dump='\n'.join(sqlite3.connect(self.db).iterdump())
        self.assertNotIn('q=hf',dump)

    def test_calculation_outcomes_and_previous_period(self):
        self.store.calculation('/api/predict',200,1.5);self.store.calculation('/api/predict',200,0.5)
        self.store.calculation('/api/predict',400,0.1);self.store.calculation('/api/mesh',409,0)
        self.store.calculation('/api/mesh',409,3,cancelled=True);self.store.calculation('/api/mesh',503,1)
        r=self.store.report(1)
        self.assertEqual((r['api'],r['api_ms'],r['invalid'],r['cancelled'],r['busy'],r['failed']),
                         ({'/api/predict':3,'/api/mesh':3},{'/api/predict':2000},{'/api/predict':1},{'/api/mesh':1},{'/api/mesh':1},{'/api/mesh':1}))
        self.assertEqual((r['summary']['api_calls'],r['summary']['api_failed'],r['summary']['api_busy']),(6,1,1))
        self.assertEqual(r['api_hours'],{'4-12':6})
        self.now=datetime(2026,12,5,3,0,tzinfo=timezone.utc)
        self.store.page('/','192.0.2.1',BROWSER)
        r=self.store.report(1)
        self.assertEqual((r['previous_start'],r['previous']['api_calls'],r['summary']['api_calls'],r['summary']['page_views']),('2026-12-04',6,0,1))
        lines=self.store.csv(2).splitlines()
        self.assertEqual(lines[0],'day,kind,key,count')
        self.assertIn('2026-12-04,api_ms,/api/predict,2000',lines);self.assertIn('2026-12-05,visitors,,1',lines)

    def test_returning_visits(self):
        self.store.add('return','new',user_agent=BROWSER);self.store.add('return','returning',user_agent=BROWSER);self.store.add('return','new',user_agent='curl/8')
        self.assertEqual(self.store.report(1)['returns'],{'new':1,'returning':1})

    def test_errors_never_reach_the_request(self):
        broken=analytics.Analytics(lambda:sqlite3.connect('/nonexistent/dir/x.sqlite3'))
        broken.page('/','192.0.2.1',BROWSER)


if __name__=='__main__':unittest.main()
