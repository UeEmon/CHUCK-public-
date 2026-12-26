import json
import os
import re
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
SECRET='s'*40


class PublicModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        os.environ['DATA_DIR']=cls.tmp.name
        os.environ['CHUCK_ADMIN_SECRET']=SECRET
        # Other tests reload server; import a fresh pair so public_server patches this one.
        for module in ('server','public_server'):sys.modules.pop(module,None)
        import server, public_server
        server.DB=Path(cls.tmp.name)/'public.sqlite3'
        cls.server,cls.public=server,public_server
        # Uploads are passed to a public-data container, which checks and saves them (on premises: no downloads).
        import public_data,public_data_server
        cls.store=tempfile.TemporaryDirectory()
        cls.fetcher=public_data_server.Fetcher(cls.store.name,public_data_server.sources(giro_enabled=False))
        cls.patches=[unittest.mock.patch.object(public_data_server,'FETCHER',cls.fetcher),
                     unittest.mock.patch.dict(os.environ,{'HF_PUBLIC_DATA_SOURCE':'file','HF_PUBLIC_DATA_TOKEN':'t'*40})]
        for patch in cls.patches:patch.start()
        cls.container=server.ThreadingHTTPServer(('127.0.0.1',0),public_data_server.Handler)
        threading.Thread(target=cls.container.serve_forever,daemon=True).start()
        os.environ['HF_PUBLIC_DATA_URL']=f'http://127.0.0.1:{cls.container.server_port}'
        public_data.LINK.clear()
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),public_server.PublicHandler)
        threading.Thread(target=cls.http.serve_forever,daemon=True).start()
        cls.url=f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.tmp.cleanup()
        cls.container.shutdown();cls.container.server_close();cls.store.cleanup()
        for patch in cls.patches:patch.stop()
        os.environ.pop('HF_PUBLIC_DATA_URL',None)

    def request(self,path,data=None,admin=False):
        headers={'Content-Type':'application/json','Origin':self.url}
        if admin:headers['X-Chuck-Admin']=SECRET
        req=urllib.request.Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
        try:
            with urllib.request.urlopen(req) as r:return r.status,r.read()
        except urllib.error.HTTPError as e:return e.code,e.read()

    def test_config_reports_admin_only_with_secret(self):
        self.assertFalse(json.loads(self.request('/api/public-config')[1])['admin'])
        self.assertTrue(json.loads(self.request('/api/public-config',admin=True)[1])['admin'])
        req=urllib.request.Request(self.url+'/api/public-config',headers={'X-Chuck-Admin':'wrong'})
        with urllib.request.urlopen(req) as r:self.assertFalse(json.load(r)['admin'])

    def test_antenna_request_links_accept_only_safe_schemes(self):
        for value,expected in [('https://example.com/donate','https://example.com/donate'),('mailto:chuck@example.com','mailto:chuck@example.com'),
                               ('javascript:alert(1)',''),('http://example.com',''),('','')]:
            os.environ['CHUCK_DONATION_URL']=value
            self.assertEqual(json.loads(self.request('/api/public-config')[1])['donation_url'],expected,value)
        os.environ.pop('CHUCK_DONATION_URL',None)

    def test_admin_functions_are_closed_to_visitors(self):
        for path in ('/api/ai-settings','/api/antenna-imports','/api/antenna-imports/'+'0'*32,'/api/positions'):
            self.assertEqual(self.request(path)[0],403,path)
        for path in ('/api/ai-settings','/api/position-stations','/api/presets','/api/antenna-imports','/api/antenna-patterns','/api/antenna-patterns/'+'0'*32+'/delete'):
            self.assertEqual(self.request(path,{})[0],403,path)
        self.assertNotEqual(self.request('/api/ai-settings',admin=True)[0],403)

    def test_chuck_does_not_import_or_export_public_data_files(self):
        # Link files and NOAA files are imported and downloaded on the public-data container's own admin page only.
        rows=[{'time-tag':'2026-10','predicted_ssn':87.5,'predicted_f10.7':130}]
        for admin in (False,True):
            self.assertEqual(self.request('/api/space-weather/upload',rows,admin=admin)[0],404)
            self.assertEqual(self.request('/api/public-data/export',admin=admin)[0],404)
        self.assertIsNone(self.fetcher.meta('predicted'))
        self.assertNotIn('space-weather-form',self.request('/limits-admin.html',admin=True)[1].decode())
        # CHUCK still reads what the container holds over the API.
        self.fetcher.import_file(json.dumps(rows).encode())
        self.assertEqual(self.server.SPACE_WEATHER.feed('predicted',force=True)['origin'],'upload')
        self.assertFalse((Path(self.tmp.name)/'space-weather').exists())

    def test_shared_history_is_hidden(self):
        self.server.save(dict(parameters={}),'point')
        self.assertEqual(json.loads(self.request('/api/history')[1]),[])
        self.assertGreaterEqual(len(json.loads(self.request('/api/history',admin=True)[1])),1)

    def test_presets_are_read_only_without_mobile_stations(self):
        status,body=self.request('/api/presets');catalog=json.loads(body)
        self.assertEqual(status,200);self.assertFalse(catalog['editable'])
        self.assertTrue(catalog['presets']);self.assertTrue(all(p['kind']!='mobile' for p in catalog['presets']))
        ids={a['id'] for a in catalog['antennas']}
        self.assertNotIn('reference-jmsdf-nat201',ids);self.assertIn('reference-usn-as2537c',ids)
        self.assertNotRegex(json.dumps(catalog['antennas'],ensure_ascii=False),'海自|自衛隊|JMSDF|防衛')
        p3=next(a for a in catalog['antennas'] if a['id']=='reference-air-p3-longwire')
        self.assertIn('2本を1本の全長として合算しない。',p3['reference']['notes'])
        # The filter still holds if a defense ministry reference comes back from upstream.
        mod=dict(id='m',reference=dict(operator='X',sources=['https://www.mod.go.jp/a.pdf']))
        note=dict(id='n',reference=dict(operator='Y',notes='残す。海自の記述。',sources=[]))
        filtered=self.public.public_presets(dict(presets=[],antennas=[mod,note]))['antennas']
        self.assertEqual([(a['id'],a['reference']['notes']) for a in filtered],[('n','残す。')])

    def test_index_loads_public_layer(self):
        status,body=self.request('/')
        self.assertEqual(status,200);self.assertIn(b'<script src="app.js"></script><script src="public.js"></script>',body)
        self.assertEqual(self.request('/public.js')[0],200)
        # The admin site loads it too, for the links to the admin pages.
        self.assertIn(b'<script src="public.js"></script>',self.request('/',admin=True)[1])

    def test_app_page_carries_search_metadata(self):
        base='https://127.0.0.1:%d'%self.http.server_port
        body=self.request('/')[1].decode()
        self.assertIn('<html lang="ja"',body);self.assertIn('<meta name="description" content="CHUCKは無料',body)
        self.assertIn(f'<link rel="canonical" href="{base}/">',body)
        for code in ('ja','en','fr','es','it','pt','de','ko','x-default'):self.assertIn(f'hreflang="{code}"',body)
        data=json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',body).group(1))
        self.assertEqual((data['@type'],data['url']),('WebApplication',base+'/'))
        english=self.request('/?lang=en')[1].decode()
        self.assertIn('<html lang="en"',english);self.assertIn(f'<link rel="canonical" href="{base}/?lang=en">',english)
        self.assertIn('content="CHUCK is a free web app',english)
        # An unknown language falls back to the Japanese page; no verification tag until one is configured.
        self.assertIn(f'<link rel="canonical" href="{base}/">',self.request('/?lang=xx')[1].decode())
        self.assertNotIn('google-site-verification',body)
        with unittest.mock.patch.dict(os.environ,{'CHUCK_GOOGLE_SITE_VERIFICATION':'abc_123-X','CHUCK_SITE_URL':'https://chuck.example/'}):
            body=self.request('/')[1].decode()
        self.assertIn('<meta name="google-site-verification" content="abc_123-X">',body)
        self.assertIn('<link rel="canonical" href="https://chuck.example/">',body)

    def test_robots_and_sitemap(self):
        base='https://127.0.0.1:%d'%self.http.server_port
        status,robots=self.request('/robots.txt')
        self.assertEqual(status,200);robots=robots.decode()
        self.assertIn('Disallow: /api/',robots);self.assertIn('Disallow: /analytics-admin.html',robots)
        self.assertIn(f'Sitemap: {base}/sitemap.xml',robots)
        # The admin site keeps every page out of search results.
        self.assertEqual(self.request('/robots.txt',admin=True)[1],b'User-agent: *\nDisallow: /\n')
        status,sitemap=self.request('/sitemap.xml')
        self.assertEqual(status,200)
        import xml.etree.ElementTree as ET
        root=ET.fromstring(sitemap)
        locs=[e.text for e in root.iter('{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
        self.assertEqual(locs[:2],[base+'/',base+'/?lang=en']);self.assertIn(base+'/data-licenses.html',locs)
        self.assertEqual(len(locs),9)

    def test_admin_site_is_noindex(self):
        req=urllib.request.Request(self.url+'/',headers={'X-Chuck-Admin':SECRET})
        with urllib.request.urlopen(req) as r:self.assertEqual(r.headers['X-Robots-Tag'],'noindex, nofollow')
        with urllib.request.urlopen(self.url+'/') as r:self.assertIsNone(r.headers['X-Robots-Tag'])

    def test_live_positions_are_rejected(self):
        p=dict(tx_lat=35.3,tx_lon=139.67,rx_lat=13.45,rx_lon=144.75,year=2026,month=10)
        self.assertEqual(self.request('/api/predict',dict(p,rx_position=dict(source='a',id='b')))[0],400)
        sites=[dict(name='RX',position_ref=dict(source='a',id='b'))]
        self.assertEqual(self.request('/api/diversity',dict(p,rx_sites=sites))[0],400)
        self.assertEqual(self.request('/api/mesh',dict(p,mesh_sites=[dict(name='A',lat=1,lon=2),*sites]))[0],400)

    def test_calculations_are_rate_limited(self):
        previous=self.public.LIMITER
        self.public.LIMITER=self.public.RateLimiter(0,60)
        try:
            status,body=self.request('/api/predict',dict(tx_lat=35.3,tx_lon=139.67,rx_lat=13.45,rx_lon=144.75))
            self.assertEqual(status,429,body)
            # A mesh is the most expensive calculation and must never bypass the budget.
            status,body=self.request('/api/mesh',dict(mesh_sites=[dict(name='A',lat=35.3,lon=139.67),dict(name='B',lat=13.45,lon=144.75)]))
            self.assertEqual(status,429,body)
        finally:
            self.public.LIMITER=previous

    def test_effective_ssn_is_open_to_visitors_and_rate_limited(self):
        from unittest.mock import patch
        snapshot=dict(value=42.5,used_count=2,stations=[],error=None,note='fixture')
        with patch.object(self.server.EFFECTIVE_SSN,'snapshot',return_value=snapshot):
            status,body=self.request('/api/effective-ssn')
            self.assertEqual(status,200,body)
            self.assertEqual(json.loads(body)['value'],42.5)
            previous=self.public.LIMITER
            self.public.LIMITER=self.public.RateLimiter(0,60)
            try:
                status,body=self.request('/api/predict',dict(tx_lat=35.3,tx_lon=139.67,rx_lat=13.45,rx_lon=144.75,ssn_source='effective'))
                self.assertEqual(status,429,body)
            finally:
                self.public.LIMITER=previous

    def test_rate_limiter_window(self):
        now=[0.0]
        limiter=self.public.RateLimiter(5,60,clock=lambda:now[0])
        self.assertEqual(limiter.take('a',5),0)
        self.assertGreater(limiter.take('a',1),0)
        self.assertEqual(limiter.take('b',1),0)
        now[0]=61
        self.assertEqual(limiter.take('a',5),0)

    def test_admin_sets_rate_limit(self):
        public=self.public
        try:
            self.assertEqual(self.request('/api/admin/rate-limit')[0],403)
            status,body=self.request('/api/admin/rate-limit',admin=True);current=json.loads(body)
            self.assertEqual(status,200);self.assertIsNone(current['updated'])
            self.assertEqual(current['defaults']['budget'],public.RATE_DEFAULTS['budget'])
            # Visitors cannot change the limit.
            self.assertEqual(self.request('/api/admin/rate-limit',dict(current,budget=999))[0],403)
            cost=dict(current['cost'],**{'/api/predict':2})
            status,body=self.request('/api/admin/rate-limit',dict(budget=3,window_seconds=600,cost=cost),admin=True)
            self.assertEqual(status,200,body);saved=json.loads(body)
            self.assertEqual((saved['budget'],saved['window_seconds'],saved['cost']['/api/predict']),(3,600,2))
            self.assertEqual((public.LIMITER.budget,public.LIMITER.window,public.COST['/api/predict']),(3,600,2))
            cfg=json.loads(self.request('/api/public-config')[1])
            self.assertEqual((cfg['rate_budget'],cfg['rate_window_seconds'],cfg['cost']['/api/predict']),(3,600,2))
            # The saved value survives a restart: a fresh limiter picks it up from the database.
            public.LIMITER.configure(60,3600);public.RATE_SETTINGS.apply()
            self.assertEqual((public.LIMITER.budget,public.LIMITER.window),(3,600))
            for bad in (dict(budget=-1),dict(budget=1.5),dict(budget='3'),dict(window_seconds=30),dict(cost={'/api/predict':1}),dict(cost=dict(cost,**{'/api/mesh':0}))):
                status,body=self.request('/api/admin/rate-limit',dict(dict(budget=3,window_seconds=600,cost=cost),**bad),admin=True)
                self.assertEqual(status,400,bad)
            status,body=self.request('/api/admin/rate-limit',dict(reset=True),admin=True)
            self.assertEqual(status,200,body);self.assertIsNone(json.loads(body)['updated'])
            self.assertEqual(public.LIMITER.budget,public.RATE_DEFAULTS['budget'])
            self.assertEqual(public.COST,public.RATE_DEFAULTS['cost'])
        finally:
            public.RATE_SETTINGS.reset()

    def test_limits_admin_page_is_translated(self):
        status,body=self.request('/limits-admin.html');body=body.decode()
        self.assertEqual(status,200)
        order=[body.index(s) for s in ('limits-admin.js','i18n-messages.js','support-messages.js','i18n.js')]
        self.assertEqual(order,sorted(order))
        static=Path(__file__).resolve().parents[1]/'app'/'static'
        source=(static/'support-messages.js').read_text(encoding='utf-8')
        entries=json.loads('{'+source.split('const messages={',1)[1].split('\n };',1)[0]+'}')
        script=(static/'limits-admin.js').read_text(encoding='utf-8')
        for word in ('カバー範囲（周波数×時刻）','1回の消費ポイント','既定値で動作しています','既定値に戻しました'):
            self.assertIn("'"+word+"'",script);self.assertIn(word,entries)
        self.assertEqual(set(self.public.COST),set(re.findall(r"'(/api/[a-z-]+)':",script.split('LABELS=',1)[1].split('};',1)[0])))

    def browser(self,path,data=None,admin=False,extra=None):
        headers={'Content-Type':'application/json','Origin':self.url,'User-Agent':'Mozilla/5.0 Firefox/140.0',**(extra or {})}
        if admin:headers['X-Chuck-Admin']=SECRET
        req=urllib.request.Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
        try:
            with urllib.request.urlopen(req) as r:return r.status,r.read()
        except urllib.error.HTTPError as e:return e.code,e.read()

    def test_access_analytics(self):
        report=lambda:json.loads(self.request('/api/admin/analytics?days=7',admin=True)[1])
        self.assertEqual(self.request('/api/admin/analytics')[0],403)
        self.assertEqual(self.request('/api/admin/analytics?days=x',admin=True)[0],400)
        before=report()
        for path in ('/','/catalog.html','/data-licenses.html'):self.assertEqual(self.browser(path)[0],200)
        self.browser('/',admin=True);self.browser('/limits-admin.html')
        self.assertEqual(self.browser('/api/analytics/language',dict(language='fr'))[0],204)
        self.assertEqual(self.browser('/api/analytics/language',dict(language='xx'))[0],400)
        self.assertEqual(self.browser('/api/analytics/language',dict(language='fr'),admin=True)[0],204)
        self.assertEqual(self.browser('/api/analytics/feature',dict(feature='mesh'))[0],204)
        self.assertEqual(self.browser('/?ref=pamphlet',extra={'Referer':'https://www.bing.com/search?q=hf'})[0],200)
        self.assertEqual(self.browser('/api/analytics/visit',dict(visit='returning'))[0],204)
        self.assertEqual(self.browser('/api/analytics/visit',dict(visit='someone'))[0],400)
        self.assertEqual(self.browser('/api/analytics/feature',dict(feature='positions'))[0],400)
        self.assertEqual(self.browser('/api/analytics/language-switch',dict(switch='ja>de'))[0],204)
        for bad in ('ja>ja','ja>xx','ja'):self.assertEqual(self.browser('/api/analytics/language-switch',dict(switch=bad))[0],400,bad)
        previous=self.public.LIMITER;self.public.LIMITER=self.public.RateLimiter(0,60)
        try:self.assertEqual(self.browser('/api/predict',dict(tx_lat=35.3,tx_lon=139.67,rx_lat=13.45,rx_lon=144.75))[0],429)
        finally:self.public.LIMITER=previous
        self.assertEqual(self.browser('/api/predict',dict(tx_lat='north'))[0],400)
        for _ in range(50): # the calculation is counted just after the response is sent
            after=report()
            if after['invalid'].get('/api/predict',0)>before['invalid'].get('/api/predict',0):break
            time.sleep(.05)
        delta=lambda key:after['summary'][key]-before['summary'][key]
        self.assertEqual((delta('page_views'),after['pages'].get('/',0)-before['pages'].get('/',0)),(4,2))
        self.assertGreaterEqual(after['summary']['visitors'],1)
        self.assertEqual(after['languages'].get('fr',0)-before['languages'].get('fr',0),1)
        self.assertEqual(after['features'].get('mesh',0)-before['features'].get('mesh',0),1)
        self.assertEqual(after['sources'].get('bing.com',0)-before['sources'].get('bing.com',0),1)
        self.assertEqual(after['campaigns'].get('pamphlet',0)-before['campaigns'].get('pamphlet',0),1)
        self.assertEqual(after['returns'].get('returning',0)-before['returns'].get('returning',0),1)
        self.assertIn('previous',after)
        self.assertEqual(after['invalid'].get('/api/predict',0)-before['invalid'].get('/api/predict',0),1)
        status,body=self.request('/api/admin/analytics.csv?days=7',admin=True)
        self.assertEqual(status,200);self.assertTrue(body.decode('utf-8-sig').startswith('day,kind,key,count'))
        self.assertEqual(self.request('/api/admin/analytics.csv?days=7')[0],403)
        self.assertEqual(after['switches'].get('ja>de',0)-before['switches'].get('ja>de',0),1)
        self.assertIn('loaded',after['country_table'])
        self.assertGreaterEqual(sum(after['countries'].values()),1)
        self.assertEqual(after['limited'].get('/api/predict',0)-before['limited'].get('/api/predict',0),1)
        self.assertEqual(len(after['days']),7)
        # Only same-origin beacons are counted.
        req=urllib.request.Request(self.url+'/api/analytics/language',data=b'{"language":"ja"}',headers={'Content-Type':'application/json','Origin':'https://evil.example'})
        with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
        self.assertEqual(e.exception.code,403)

    def test_country_table_comes_from_the_public_data_container(self):
        import geoip,public_data_server
        store=tempfile.TemporaryDirectory();self.addCleanup(store.cleanup)
        table=public_data_server.CountryTable(store.name)
        with unittest.mock.patch.object(public_data_server,'COUNTRIES',table),\
             unittest.mock.patch.object(self.public,'COUNTRIES',geoip.Countries()),unittest.mock.patch.dict(self.public.COUNTRY_TABLE,clear=True):
            self.public.load_countries()
            self.assertFalse(self.public.COUNTRIES.loaded);self.assertTrue(self.public.COUNTRY_TABLE['error'])
            Path(store.name,'geoip-country.bin').write_bytes(geoip.build(b'1.0.0.0,1.255.255.255,JP\n2.0.0.0,255.255.255.255,US\n'))
            Path(store.name,'geoip-country.json').write_text(json.dumps({'edition':'2026-12','fetched_at':1.0}))
            self.public.load_countries()
            self.assertEqual((self.public.COUNTRIES.lookup('1.2.3.4'),self.public.COUNTRY_TABLE['edition'],self.public.COUNTRY_TABLE['error']),('JP','2026-12',None))
            report=json.loads(self.request('/api/admin/analytics?days=1',admin=True)[1])
            self.assertEqual((report['country_table']['loaded'],report['country_table']['edition']),(True,'2026-12'))

    def test_admin_calculations_are_counted_apart(self):
        report=lambda:json.loads(self.request('/api/admin/analytics?days=1',admin=True)[1])
        before=report()
        self.assertEqual(self.request('/api/predict',dict(tx_lat='north'),admin=True)[0],400)
        for _ in range(50): # counted just after the response is sent
            after=report()
            if after['admin_api'].get('/api/predict',0)>before['admin_api'].get('/api/predict',0):break
            time.sleep(.05)
        self.assertEqual(after['admin_api'].get('/api/predict',0)-before['admin_api'].get('/api/predict',0),1)
        self.assertEqual(after['summary']['api_calls'],before['summary']['api_calls'])
        self.assertEqual(after['invalid'].get('/api/predict',0),before['invalid'].get('/api/predict',0))

    def test_daily_report_endpoints(self):
        self.assertEqual(self.request('/api/admin/analytics-report.pdf')[0],403)
        status,body=self.request('/api/admin/analytics-report.pdf?day=2026-12-01',admin=True)
        self.assertEqual(status,200);self.assertTrue(body.startswith(b'%PDF'))
        self.assertEqual(self.request('/api/admin/analytics-report.pdf?day=12/01',admin=True)[0],400)
        self.assertEqual(self.request('/api/admin/analytics-report.pdf',admin=True)[0],200)
        for kind in ('weekly','monthly'):
            status,body=self.request(f'/api/admin/analytics-report.pdf?kind={kind}',admin=True)
            self.assertEqual(status,200);self.assertTrue(body.startswith(b'%PDF'))
        self.assertEqual(self.request('/api/admin/analytics-report.pdf?kind=yearly',admin=True)[0],400)
        with unittest.mock.patch.dict(os.environ,{'CHUCK_REPORT_TO':'','CHUCK_SMTP_HOST':''}):
            status,body=self.request('/api/admin/analytics-report',admin=True)
            self.assertEqual((status,json.loads(body)['configured']),(200,False))
            status,body=self.request('/api/admin/analytics-report/send',{},admin=True)
            self.assertEqual(status,502);self.assertIn('設定されていません',json.loads(body)['error'])
        self.assertEqual(self.request('/api/admin/analytics-report/send',{})[0],403)

    def test_analytics_admin_page_is_translated(self):
        status,body=self.request('/analytics-admin.html');body=body.decode()
        self.assertEqual(status,200)
        order=[body.index(s) for s in ('analytics-admin.js','i18n-messages.js','support-messages.js','i18n.js')]
        self.assertEqual(order,sorted(order))
        static=Path(__file__).resolve().parents[1]/'app'/'static'
        messages={}
        for name in ('i18n-messages.js','support-messages.js'):
            source=(static/name).read_text(encoding='utf-8')
            messages.update(json.loads(source.split('const HF_MESSAGES=',1)[1].strip().removesuffix(';')) if name=='i18n-messages.js' else
                            json.loads('{'+source.split('const messages={',1)[1].split('\n };',1)[0]+'}'))
        script=(static/'analytics-admin.js').read_text(encoding='utf-8')
        words=[w for w in re.findall(r"'([^'\n]*[ぁ-んァ-ヶ一-龯][^'\n]*)'",script) if w!='日本語']
        self.assertGreater(len(words),20)
        for word in words:self.assertIn(word,messages)
        self.assertIn('集計期間：{start}〜{end}（日本時間）。集計は{days}日間保存します（環境変数 CHUCK_ANALYTICS_RETENTION_DAYS）。',messages)
        self.assertEqual(set(self.public.COST),set(re.findall(r"'(/api/[a-z-]+)':",script.split('API=',1)[1].split('};',1)[0])))

    def test_old_results_are_pruned(self):
        with self.server.connection() as c:
            c.execute('INSERT INTO predictions VALUES (?,?,?,?)',('old'.ljust(32,'0'),'2000-01-01T00:00:00+00:00','point','{}'))
        self.server.save(dict(parameters={}),'point')
        with self.server.connection() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM predictions WHERE created<?',('2001',)).fetchone())

    def test_published_mobile_stations_are_shown_and_usable(self):
        from datetime import datetime,timedelta,timezone
        from unittest.mock import patch
        def save(preset):
            revision=json.loads(self.request('/api/presets',admin=True)[1])['revision']
            status,body=self.request('/api/presets',dict(revision=revision,action='save',collection='locations',preset=preset),admin=True)
            self.assertEqual(status,200,body)
        mobile=lambda key,public:dict(id='mob-'+key,name='移動局'+key,kind='mobile',region='移動局',lat=35,lon=140,position_ref=dict(source='gps',id=key),public=public)
        save(mobile('pub',True));save(mobile('priv',False))
        now=datetime.now(timezone.utc)
        row=lambda key:dict(source='gps',id=key,name=key,kind='vessel',lat=34.5,lon=139.5,course_deg=90.0,speed_knots=10.0,heading_deg=None,altitude_m=None,
                            observed_at=now.isoformat(),expires_at=(now+timedelta(minutes=10)).isoformat(),stale=False,prediction_compatible=True,protocol='json')
        snapshot=dict(positions=[row('pub'),row('priv')],stations=[{'secret':'x'}],server_time=now.isoformat(),max_age_seconds=900)
        previous=self.public.PUBLIC_POSITIONS,self.public.LIMITER
        self.public.PUBLIC_POSITIONS=self.public.PublicPositions(lambda:self.server.POSITIONS.snapshot())
        self.public.LIMITER=self.public.RateLimiter(1000,60)
        try:
            with patch.object(self.server.POSITIONS,'snapshot',return_value=snapshot):
                shown=[p for p in json.loads(self.request('/api/presets')[1])['presets'] if p['kind']=='mobile']
                self.assertEqual([p['id'] for p in shown],['mob-pub'])
                status,body=self.request('/api/public-positions');data=json.loads(body)
                self.assertEqual((status,[p['id'] for p in data['positions']],data['stations']),(200,['pub'],[]))
                self.assertNotIn('protocol',data['positions'][0])
                p=dict(tx_lat=35.3,tx_lon=139.67,rx_lat=13.45,rx_lon=144.75,year=2026,month=10)
                status,body=self.request('/api/predict',dict(p,rx_position=dict(source='gps',id='priv')))
                self.assertEqual(status,400);self.assertIn('管理者が公開した移動局',json.loads(body)['error'])
                sites=[dict(name='RX',position_ref=dict(source='gps',id='pub')),dict(name='RX2',position_ref=dict(source='gps',id='priv'))]
                self.assertEqual(self.request('/api/diversity',dict(p,rx_sites=sites))[0],400)
                status,body=self.request('/api/predict',dict(p,rx_position=dict(source='gps',id='pub')))
                self.assertNotIn('管理者が公開した移動局',body.decode())  # Past the public gate (the engine may be absent here).
            # The gateway being down only affects the published positions endpoint.
            self.public.PUBLIC_POSITIONS=self.public.PublicPositions(lambda:(_ for _ in ()).throw(OSError('down')))
            self.assertEqual(self.request('/api/public-positions')[0],503)
        finally:
            self.public.PUBLIC_POSITIONS,self.public.LIMITER=previous
            for key in ('pub','priv'):
                revision=json.loads(self.request('/api/presets',admin=True)[1])['revision']
                self.request('/api/presets',dict(revision=revision,action='delete',collection='locations',id='mob-'+key),admin=True)

    def test_public_positions_cache(self):
        calls=[];clock=[0.0]
        cache=self.public.PublicPositions(lambda:calls.append(1) or dict(positions=[]),ttl=5,clock=lambda:clock[0])
        cache.snapshot(set());cache.snapshot(set());clock[0]=6;cache.snapshot(set())
        self.assertEqual(len(calls),2)
        self.assertTrue(self.public.only_published([dict(source='a',id='b')],{('a','b')}))
        self.assertFalse(self.public.only_published([None],{('a','b')}))

    def test_position_reference_detection(self):
        self.assertTrue(self.public.references_positions({'rx_sites':[{'position_ref':{}}]}))
        self.assertTrue(self.public.references_positions({'tx_position':None}))
        self.assertFalse(self.public.references_positions({'rx_sites':[{'name':'RX'}]}))


if __name__=='__main__':
    unittest.main()
