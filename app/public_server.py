"""Public deployment entry point: the upstream server with public restrictions.

Everything the upstream app does stays in server.py so upstream changes merge
cleanly. This module only wraps it:

* Shared presets, AI settings, antenna OCR and the position gateway are
  admin-only. Admin requests carry X-Chuck-Admin, set by the reverse proxy on
  the password-protected admin site and stripped on the public site.
* The shared history list is hidden; each browser keeps its own list of result
  IDs (static/public.js). Results stay readable by their random ID.
* Calculations are rate limited per client and old results are pruned. The
  budget, window and costs come from the environment and can be changed on the
  admin site (RateSettings).
* GitHub Sponsors reports sponsorships to a webhook kept in a ledger
  (donations.py); sponsors may send antenna catalogs, reviewed on the admin site.
* Page views, calculations and UI languages are counted per day without cookies
  or stored addresses (analytics.py) and shown on the admin site.
* Visitors can send bug reports and feature requests, filed as GitHub Issues
  with a token only the server holds (feedback.py).
* Search engines get a description, hreflang links and structured data on the
  app page, robots.txt and sitemap.xml; the admin site is kept out (seo.py).
"""
import base64
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import io
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlparse

import analytics
import analytics_report
import donations
import feedback
import geoip
import public_data
import seo
import server

ADMIN_HEADER='X-Chuck-Admin'
CALCULATIONS=('/api/predict','/api/coverage','/api/coverage-matrix','/api/diversity','/api/mesh','/api/annual','/api/power','/api/sites','/api/coverage-stations')
# Coverage runs one VOACAP area calculation over up to 181×181 points, a coverage matrix one per frequency (24 maps each), diversity up to 8, a power search 10, an annual outlook 12, a site search up to 20, a mesh up to 56 and a coverage of several stations up to 4 matrices, so they cost more.
COST={'/api/predict':1,'/api/coverage':5,'/api/coverage-matrix':20,'/api/diversity':3,'/api/power':4,'/api/annual':4,'/api/sites':5,'/api/mesh':8,'/api/coverage-stations':60}
ADMIN_GET=('/api/ai-settings','/api/antenna-imports','/api/positions','/api/watches')
ADMIN_POST=('/api/ai-settings','/api/position-stations','/api/presets','/api/antenna-imports','/api/antenna-patterns','/api/watches')
WEBHOOK='/api/sponsors/webhook'
BEACONS={'/api/analytics/language':('lang','language',analytics.LANGUAGES),'/api/analytics/feature':('feature','feature',analytics.FEATURES),
         '/api/analytics/language-switch':('switch','switch',analytics.SWITCHES),
         '/api/analytics/visit':('return','visit',analytics.RETURNS)}


def admin_secret():
    value=os.environ.get('CHUCK_ADMIN_SECRET','')
    return value if len(value)>=32 else ''


def link_env(name):
    # Only links a visitor can safely follow are shown on the public site.
    value=os.environ.get(name,'').strip()
    parsed=urlparse(value)
    if parsed.scheme=='https' and parsed.hostname:return value
    if parsed.scheme=='mailto' and '@' in parsed.path:return value
    return ''


def int_env(name,default):
    try:return max(0,int(os.environ.get(name,default)))
    except ValueError:return default


def monthly_goal():
    # The fixed part (domain and so on) plus whatever the host reported recently, such as the Oracle bill.
    return round(int_env('CHUCK_MONTHLY_COST_USD',0)+sum(c['usd'] for c in DONATIONS.running_costs()),2)


class RateLimiter:
    """Sliding-window budget of calculation cost per client."""
    def __init__(self,budget,window_seconds,clock=time.monotonic):
        self.budget=budget;self.window=window_seconds;self.clock=clock
        self.spent={};self.lock=threading.Lock()

    def configure(self,budget,window_seconds):
        with self.lock:self.budget=budget;self.window=window_seconds

    def take(self,client,cost):
        now=self.clock()
        with self.lock:
            entries=self.spent.setdefault(client,deque())
            while entries and entries[0][0]<=now-self.window:entries.popleft()
            if sum(c for _,c in entries)+cost>self.budget:
                retry=int(entries[0][0]+self.window-now)+1 if entries else int(self.window)
                return retry
            entries.append((now,cost))
            if len(self.spent)>10000:
                for key in [k for k,v in self.spent.items() if not v]:del self.spent[key]
            return 0


LIMITER=RateLimiter(int_env('CHUCK_RATE_BUDGET',60),int_env('CHUCK_RATE_WINDOW_SECONDS',3600))
UPLOAD_LIMITER=RateLimiter(10,3600)
# Bug reports and requests: a few per client and hour; feedback.py adds a daily cap for the whole site.
FEEDBACK_LIMITER=RateLimiter(3,3600)
# One app load reports its language and each tab opened once; the limit keeps the counts hard to inflate.
BEACON_LIMITER=RateLimiter(300,3600)
RATE_DEFAULTS=dict(budget=LIMITER.budget,window_seconds=LIMITER.window,cost=dict(COST))
MAX_BUDGET=100000
WINDOW_RANGE=(60,7*86400)
MAX_COST=1000


def bounded_int(value,low,high,message):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or value!=int(value) or not low<=value<=high:raise ValueError(message)
    return int(value)


class RateSettings:
    """Calculation budget set on the admin site; it overrides the environment defaults until reset."""
    def __init__(self,connection):
        self.connect=connection

    def connection(self):
        c=self.connect()
        with c:c.execute('CREATE TABLE IF NOT EXISTS rate_settings (id INTEGER PRIMARY KEY CHECK (id=1), budget INTEGER NOT NULL, window_seconds INTEGER NOT NULL, cost TEXT NOT NULL, updated TEXT NOT NULL)')
        return c

    def current(self):
        with self.connection() as c:row=c.execute('SELECT budget,window_seconds,cost,updated FROM rate_settings WHERE id=1').fetchone()
        if not row:return dict(RATE_DEFAULTS,cost=dict(RATE_DEFAULTS['cost']),updated=None)
        # Calculations added after the row was saved keep their default cost.
        return dict(budget=row[0],window_seconds=row[1],cost=dict(RATE_DEFAULTS['cost'],**{k:v for k,v in json.loads(row[2]).items() if k in COST}),updated=row[3])

    def save(self,data):
        budget=bounded_int(data.get('budget'),0,MAX_BUDGET,f'上限は0〜{MAX_BUDGET}の整数で指定してください')
        window=bounded_int(data.get('window_seconds'),*WINDOW_RANGE,'時間枠は1分〜7日で指定してください')
        cost=data.get('cost')
        if not isinstance(cost,dict) or set(cost)!=set(COST):raise ValueError('すべての計算の消費ポイントを指定してください')
        cost={k:bounded_int(v,1,MAX_COST,f'消費ポイントは1〜{MAX_COST}の整数で指定してください') for k,v in cost.items()}
        with self.connection() as c:
            c.execute('INSERT OR REPLACE INTO rate_settings VALUES (1,?,?,?,?)',(budget,window,json.dumps(cost),datetime.now(timezone.utc).isoformat()))
        return self.apply()

    def reset(self):
        with self.connection() as c:c.execute('DELETE FROM rate_settings')
        return self.apply()

    def apply(self):
        settings=self.current()
        LIMITER.configure(settings['budget'],settings['window_seconds'])
        COST.update(settings['cost'])
        return settings
RETENTION_DAYS=int_env('CHUCK_RESULT_RETENTION_DAYS',30)
MAX_RESULTS=int_env('CHUCK_MAX_RESULTS',20000)


def references_positions(value):
    """True when a request asks the server to resolve live gateway positions."""
    return bool(position_refs(value))


def position_refs(value):
    """Every live position reference in a request, as given (not validated)."""
    found=[]
    if isinstance(value,dict):
        for k,v in value.items():
            if k in ('position_ref','tx_position','rx_position'):found.append(v)
            else:found+=position_refs(v)
    elif isinstance(value,list):
        for v in value:found+=position_refs(v)
    return found


def published_refs(snapshot):
    """Mobile stations the administrator chose to show on the public site."""
    return {(p['position_ref']['source'],p['position_ref']['id']) for p in snapshot['presets'] if p.get('kind')=='mobile' and p.get('public')}


def only_published(refs,published):
    return all(isinstance(r,dict) and (r.get('source'),r.get('id')) in published for r in refs)


PUBLIC_POSITION_FIELDS=('source','id','name','kind','lat','lon','course_deg','speed_knots','heading_deg','observed_at','expires_at','stale','prediction_compatible')


class PublicPositions:
    """Latest positions of published mobile stations, cached briefly so visitors' polling does not reach the gateway each time."""

    def __init__(self,fetch,ttl=5,clock=time.monotonic):
        self.fetch,self.ttl,self.clock=fetch,ttl,clock
        self.lock=threading.Lock()
        self.cached=None;self.at=-1e9

    def snapshot(self,published):
        with self.lock:
            if self.cached is None or self.clock()-self.at>=self.ttl:
                self.cached=self.fetch();self.at=self.clock()
            data=self.cached
        rows=[{k:p.get(k) for k in PUBLIC_POSITION_FIELDS} for p in data['positions'] if (p['source'],p['id']) in published]
        return dict(positions=rows,stations=[],protocols=[],server_time=data.get('server_time'),max_age_seconds=data.get('max_age_seconds'),ingest_enabled=False)


_upstream_save=server.save


def save(result,kind='point'):
    saved=_upstream_save(result,kind)
    cutoff=(datetime.now(timezone.utc)-timedelta(days=RETENTION_DAYS)).isoformat()
    with server.connection() as c:
        c.execute('DELETE FROM predictions WHERE created<?',(cutoff,))
        c.execute('DELETE FROM predictions WHERE id NOT IN (SELECT id FROM predictions ORDER BY created DESC LIMIT ?)',(MAX_RESULTS,))
    return saved


server.save=save
DONATIONS=donations.DonationStore(server.connection)
PUBLIC_POSITIONS=PublicPositions(lambda:server.POSITIONS.snapshot())
RATE_SETTINGS=RateSettings(server.connection)
FEEDBACK=feedback.Feedback()
COUNTRIES=geoip.Countries()
COUNTRY_TABLE={}
ANALYTICS=analytics.Analytics(server.connection,int_env('CHUCK_ANALYTICS_RETENTION_DAYS',400),country=COUNTRIES.lookup)
REPORTS=analytics_report.Reports(ANALYTICS,server.connection)


def load_countries():
    """Take the IP-to-country table from the public-data container when its edition changed."""
    try:
        raw,edition,fetched_at=public_data.country_table()
        if edition!=COUNTRY_TABLE.get('edition'):
            COUNTRIES.load(raw);COUNTRY_TABLE.update(edition=edition,fetched_at=fetched_at)
        COUNTRY_TABLE['error']=None
    except Exception as e:
        COUNTRY_TABLE['error']=str(e) if isinstance(e,public_data.PublicDataError) else '国別の表を読み込めませんでした'
        print('geoip:',type(e).__name__,e,flush=True)


def country_loop():
    while True:
        load_countries()
        time.sleep(6*3600 if COUNTRIES.loaded else 600)


def webhook_secret():
    value=os.environ.get('GITHUB_SPONSORS_WEBHOOK_SECRET','')
    return value if len(value)>=16 else ''


def catalog_url():
    # Without an external form, catalogs go to the built-in page once donations are recorded.
    return link_env('CHUCK_CONTACT_URL') or ('/catalog.html' if webhook_secret() else '')


def defense_ministry(antenna):
    # The public site does not list Japan Ministry of Defense (JMSDF) equipment.
    ref=antenna.get('reference') or {}
    return ref.get('operator')=='JMSDF' or any(urlparse(u).hostname in ('mod.go.jp','www.mod.go.jp') for u in ref.get('sources',[]))


DEFENSE_WORDS=re.compile('海上自衛隊|自衛隊|海自|防衛省|JMSDF')


def without_defense_wording(antenna):
    # Other public references stay, minus sentences that mention the JMSDF.
    ref=antenna.get('reference')
    if not ref or not DEFENSE_WORDS.search(ref.get('notes','')):return antenna
    notes=''.join(s for s in re.findall(r'[^。]*。?',ref['notes']) if s and not DEFENSE_WORDS.search(s))
    return dict(antenna,reference=dict(ref,notes=notes))


def public_presets(snapshot):
    # Mobile presets follow live gateway positions; only those the administrator published are listed.
    return dict(snapshot,presets=[p for p in snapshot['presets'] if p.get('kind')!='mobile' or p.get('public')],
                antennas=[without_defense_wording(a) for a in snapshot['antennas'] if not defense_ministry(a)],editable=False)


class PublicHandler(server.Handler):
    def is_admin(self):
        expected=admin_secret()
        return bool(expected) and secrets.compare_digest(self.headers.get(ADMIN_HEADER,'').encode(),expected.encode())

    def client(self):
        # The reverse proxy replaces X-Forwarded-For with the real client address.
        forwarded=self.headers.get('X-Forwarded-For','').split(',')[0].strip()
        return forwarded or self.client_address[0]

    def user_agent(self):
        return self.headers.get('User-Agent','')[:512]

    def count_page(self,path):
        ANALYTICS.page(path,self.client(),self.user_agent(),self.headers.get('Referer','')[:1024],self.headers.get('Host',''),urlparse(self.path).query[:1024])

    def json(self,code,obj):
        # Remembered so that the analytics can tell a calculation stopped by the visitor from a busy server.
        self.cancelled=code==409 and isinstance(obj,dict) and obj.get('cancelled') is True
        return super().json(code,obj)

    def send_response(self,code,message=None):
        # Remembered so that the analytics can tell a calculation's outcome.
        self.status=code
        super().send_response(code,message)

    def beacon(self,path):
        # Sent by public.js: the UI language once per app load, each change of it, and each tab the first time it is opened.
        # Visitors only, from the site itself, and only known values.
        kind,field,allowed=BEACONS[path]
        if self.is_admin():return self.send(204,b'')
        if not self.same_origin():return self.json(403,{'error':'同一オリジンの画面から送ってください'})
        body=self.read_body(256)
        try:value=json.loads(body or b'').get(field)
        except (ValueError,UnicodeError,AttributeError):value=None
        if value not in allowed:return self.json(400,{'error':'送信内容が不正です'})
        if not BEACON_LIMITER.take(self.client(),1):ANALYTICS.add(kind,value,user_agent=self.user_agent())
        return self.send(204,b'')

    def denied(self):
        return self.json(403,{'error':'公開版では管理者だけが使用できる機能です'})

    def do_GET(self):
        path=urlparse(self.path).path
        admin=self.is_admin()
        if path=='/api/public-config':
            return self.json(200,dict(public=True,admin=admin,rate_budget=LIMITER.budget,rate_window_seconds=LIMITER.window,
                                      retention_days=RETENTION_DAYS,cost=COST,
                                      donation_url=link_env('CHUCK_DONATION_URL'),contact_url=catalog_url(),donations=bool(webhook_secret()),
                                      feedback=FEEDBACK.enabled()))
        if path.startswith('/api/support/'):return self.support_get(path)
        if path=='/api/feedback/form':
            # A fresh signed token per form load; the report must come back with it a few seconds later.
            return self.json(200,dict(enabled=FEEDBACK.enabled(),token=FEEDBACK.form_token() if FEEDBACK.enabled() else None))
        if path.startswith('/api/admin/'):return self.admin_get(path) if admin else self.denied()
        if path=='/robots.txt':return self.send(200,seo.robots(self.site_url(),admin),'text/plain; charset=utf-8')
        if path=='/sitemap.xml' and not admin:return self.send(200,seo.sitemap(self.site_url()),'application/xml; charset=utf-8')
        # Admins get public.js too: it adds the links to the admin pages and otherwise leaves them alone.
        if path in ('/','/index.html'):
            if not admin:self.count_page(path)
            return self.index()
        if admin:return super().do_GET()
        if path in analytics.PAGES:self.count_page(path)
        if any(path==p or path.startswith(p+'/') for p in ADMIN_GET):return self.denied()
        if path=='/api/history':return self.json(200,[])
        if path=='/api/public-positions':
            try:return self.json(200,PUBLIC_POSITIONS.snapshot(published_refs(server.PRESETS.snapshot())))
            except Exception as e:
                print('public positions:',type(e).__name__,e,flush=True)
                return self.json(503,{'error':'移動局の位置を取得できません'})
        if path=='/api/presets':
            try:return self.json(200,public_presets(server.PRESETS.snapshot()))
            except Exception:
                __import__('traceback').print_exc()
                return self.json(500,{'error':'読み込みに失敗しました。サーバーログを確認してください。'})
        return super().do_GET()

    def index(self):
        html=(server.BASE/'static'/'index.html').read_text(encoding='utf-8')
        tag='<script src="app.js"></script>'
        if tag not in html:return self.json(500,{'error':'index.htmlの構成が想定と異なります'})
        html=html.replace(tag,tag+'<script src="public.js"></script>',1)
        # Translations for the public layer must load before i18n.js builds its tables.
        messages='<script src="i18n-messages.js"></script>'
        html=html.replace(messages,messages+'<script src="public-messages.js"></script>',1)
        self.send(200,seo.apply(html,self.site_url(),seo.language(parse_qs(urlparse(self.path).query))),'text/html; charset=utf-8')

    def site_url(self):
        return seo.site_url(self.headers.get('Host',''))

    def end_headers(self):
        # The admin site sits behind a password, but say so in case a link to it leaks.
        if getattr(self,'headers',None) is not None and self.is_admin():self.send_header('X-Robots-Tag','noindex, nofollow')
        super().end_headers()

    def same_origin(self):
        host=self.headers.get('Host','')
        return self.headers.get('Origin') in ('http://'+host,'https://'+host)

    def read_body(self,limit):
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:length=0
        return self.rfile.read(length) if 0<length<=limit else None

    def support_get(self,path):
        if path=='/api/support/summary':return self.json(200,DONATIONS.summary(monthly_goal()))
        return self.json(404,{'error':'見つかりません'})

    def admin_get(self,path):
        if path=='/api/admin/donations':
            return self.json(200,dict(DONATIONS.ledger(),fixed_cost_usd=int_env('CHUCK_MONTHLY_COST_USD',0),running_costs=DONATIONS.running_costs(),goal_usd=monthly_goal()))
        if path=='/api/admin/rate-limit':return self.json(200,dict(RATE_SETTINGS.current(),defaults=RATE_DEFAULTS))
        if path=='/api/admin/analytics-report':return self.json(200,REPORTS.status())
        if path=='/api/admin/analytics-report.pdf':
            query=parse_qs(urlparse(self.path).query)
            kind=query.get('kind',['daily'])[0];day=REPORTS.end(kind,query.get('day',[''])[0])
            if not day:return self.json(400,{'error':'日付はYYYY-MM-DDで指定してください'})
            document,_=REPORTS.pdf(kind,day)
            return self.send(200,document,'application/pdf',f'chuck-analytics-{kind}-{day.isoformat()}.pdf')
        if path=='/api/admin/analytics.csv':
            try:days=int(parse_qs(urlparse(self.path).query).get('days',['30'])[0])
            except ValueError:return self.json(400,{'error':'期間は日数で指定してください'})
            return self.send(200,'\ufeff'+ANALYTICS.csv(days),'text/csv; charset=utf-8',f'chuck-analytics-{ANALYTICS.today()}-{max(1,min(analytics.MAX_DAYS,days))}d.csv')
        if path=='/api/admin/analytics':
            try:days=int(parse_qs(urlparse(self.path).query).get('days',['30'])[0])
            except ValueError:return self.json(400,{'error':'期間は日数で指定してください'})
            return self.json(200,dict(ANALYTICS.report(days),country_table=dict(COUNTRY_TABLE,loaded=COUNTRIES.loaded)))
        if path=='/api/admin/catalog-requests':return self.json(200,DONATIONS.catalogs())
        match=re.fullmatch(r'/api/admin/catalog-requests/([0-9a-f]{32})/file',path)
        row=DONATIONS.catalog_file(match.group(1)) if match else None
        if not row:return self.json(404,{'error':'見つかりません'})
        filename,kind,content=row
        extension={'application/pdf':'pdf','image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[kind]
        return self.send(200,content,kind,f'catalog-{match.group(1)[:8]}.{extension}')

    def sponsors_webhook(self):
        secret=webhook_secret()
        if not secret:return self.json(503,{'error':'GITHUB_SPONSORS_WEBHOOK_SECRET is not set'})
        body=self.read_body(262144)
        if body is None:return self.json(400,{'error':'invalid size'})
        try:
            donations.verify(body,self.headers.get('X-Hub-Signature-256'),secret)
            event=json.loads(body)
        except (donations.SignatureError,ValueError,UnicodeError) as e:return self.json(400,{'error':str(e)})
        kind=self.headers.get('X-GitHub-Event')
        if kind=='ping':return self.json(200,{'received':'ping'})
        if kind!='sponsorship':return self.json(200,{'received':'ignored'})
        return self.json(200,{'received':DONATIONS.handle(self.headers.get('X-GitHub-Delivery'),event)})

    def send_catalog(self):
        if not self.same_origin():return self.json(403,{'error':'同一オリジンの画面から送ってください'})
        if UPLOAD_LIMITER.take(self.client(),1):return self.json(429,{'error':'送信回数の上限に達しました。時間をおいて送ってください'})
        body=self.read_body(12*1024*1024)
        if body is None:return self.json(400,{'error':'資料は8MBまでのPDFまたは画像を送ってください'})
        try:
            data=json.loads(body)
            if not isinstance(data,dict) or data.get('consent') is not True:raise ValueError('登録が確約されないことへの同意が必要です')
            content=base64.b64decode(data.get('content') or '',validate=True)
            identifier=DONATIONS.add_catalog(str(data.get('login','')).strip().lstrip('@'),data.get('contact'),data.get('note'),data.get('filename'),content)
        except (ValueError,UnicodeError,TypeError,base64.binascii.Error) as e:return self.json(400,{'error':str(e) or '送信内容が不正です'})
        return self.json(201,{'id':identifier})

    def send_feedback(self):
        if not self.same_origin():return self.json(403,{'error':'同一オリジンの画面から送ってください'})
        if not FEEDBACK.enabled():return self.json(503,{'error':'フォームからの送信は現在受け付けていません'})
        body=self.read_body(32768)
        try:report=FEEDBACK.validate(json.loads(body or b''))
        except (ValueError,UnicodeError) as e:return self.json(400,{'error':str(e) if isinstance(e,feedback.FeedbackError) else '送信内容が不正です'})
        # Only well-formed reports count against the per-client limit.
        if FEEDBACK_LIMITER.take(self.client(),1):return self.json(429,{'error':'送信回数の上限に達しました。時間をおいて送ってください'})
        try:return self.json(201,FEEDBACK.file(report,self.user_agent()))
        except feedback.FeedbackError as e:return self.json(400,{'error':str(e)})
        except feedback.DeliveryError as e:return self.json(503,{'error':str(e)})

    def admin_post(self,path):
        if not self.same_origin():return self.json(403,{'error':'同一オリジンの画面から操作してください'})
        body=self.read_body(16384)
        try:
            data=json.loads(body or b'')
            if not isinstance(data,dict):raise ValueError('JSONオブジェクトが必要です')
            if path=='/api/admin/rate-limit':
                return self.json(200,dict(RATE_SETTINGS.reset() if data.get('reset') is True else RATE_SETTINGS.save(data),defaults=RATE_DEFAULTS))
            if path=='/api/admin/analytics-report/send':
                # A test mail of one report; it does not count as that period's scheduled mail.
                kind=str(data.get('kind') or 'daily');day=REPORTS.end(kind,str(data.get('day') or ''))
                if not day:raise ValueError('日付はYYYY-MM-DDで指定してください')
                error=REPORTS.run(kind,day.isoformat(),test=True)
                return self.json(502 if error else 200,{'error':error} if error else {'sent':day.isoformat(),'kind':kind})
            if path=='/api/admin/running-cost':DONATIONS.set_running_cost(data.get('source'),data.get('usd'));return self.json(200,{'goal_usd':monthly_goal()})
            match=re.fullmatch(r'/api/admin/catalog-requests/([0-9a-f]{32})',path)
            if match:DONATIONS.update_catalog(match.group(1),data);return self.json(200,{'ok':True})
            match=re.fullmatch(r'/api/admin/supporters/([A-Za-z0-9-]{1,39})',path)
            if match:DONATIONS.hide_supporter(match.group(1),data.get('hidden'));return self.json(200,{'ok':True})
        except LookupError as e:return self.json(404,{'error':str(e)})
        except (ValueError,UnicodeError) as e:return self.json(400,{'error':str(e)})
        return self.json(404,{'error':'見つかりません'})

    def do_POST(self):
        path=urlparse(self.path).path
        if path==WEBHOOK:return self.sponsors_webhook()
        if path=='/api/support/catalog':return self.send_catalog()
        if path=='/api/feedback':return self.send_feedback()
        if path in BEACONS:return self.beacon(path)
        if path.startswith('/api/admin/'):return self.admin_post(path) if self.is_admin() else self.denied()
        if self.is_admin():
            if path not in CALCULATIONS:return super().do_POST()
            # Calculations from the admin site are kept apart: they are not visitors' use, but are shown for reference.
            try:return super().do_POST()
            finally:ANALYTICS.add('admin_api',path)
        if any(path==p or path.startswith(p+'/') for p in ADMIN_POST):return self.denied()
        if path in CALCULATIONS:
            try:length=int(self.headers.get('Content-Length','0'))
            except ValueError:length=0
            if not 0<length<=16384:return self.json(400,{'error':'リクエストサイズが不正です'})
            body=self.rfile.read(length)
            try:data=json.loads(body)
            except (ValueError,UnicodeError):return self.json(400,{'error':'JSONが不正です'})
            refs=position_refs(data)
            if refs and not only_published(refs,published_refs(server.PRESETS.snapshot())):
                return self.json(400,{'error':'公開版では管理者が公開した移動局だけを使用できます'})
            retry=LIMITER.take(self.client(),COST[path])
            if retry:
                ANALYTICS.add('limited',path,events=[('api_hour',analytics.slot(ANALYTICS.clock()),1)])
                return self.json(429,{'error':f'計算回数の上限に達しました。約{(retry+59)//60}分後に再実行してください。'})
            self.rfile=io.BytesIO(body)
            started=time.monotonic();self.status=None;self.cancelled=False
            try:return super().do_POST()
            finally:ANALYTICS.calculation(path,self.status or 500,time.monotonic()-started,self.cancelled)
        return super().do_POST()


if __name__=='__main__':
    server.connection().close()
    RATE_SETTINGS.apply()
    server.start_watcher()
    threading.Thread(target=country_loop,daemon=True).start()
    threading.Thread(target=REPORTS.loop,daemon=True).start()
    if not admin_secret():print('CHUCK_ADMIN_SECRET is unset or shorter than 32 characters: admin functions are disabled',flush=True)
    print('CHUCK public mode: http://localhost:18082',flush=True)
    ThreadingHTTPServer(('0.0.0.0',8000),PublicHandler).serve_forever()
