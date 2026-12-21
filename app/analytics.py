"""Self-hosted access analytics for the public site (shown on the admin site only).

Nothing leaves the server and no cookie is set. Only daily counts are kept:

* page views of the public HTML pages, calculations run (and refused by the
  limit) per API, and app loads per UI language;
* tabs (features) opened, once per tab and app load, and changes of display
  language (from which language to which);
* visitors per country: the country code of a new visitor of the day, looked
  up in memory (geoip.py); the address itself is not kept;
* for page views: the hour of the week (JST), where the visitor came from (the
  referring site's host name only, or 'direct') and the campaign name of a link
  (?ref= or ?utm_source=);
* for each new visitor of the day: device type, browser and OS family, read
  coarsely from the User-Agent (the User-Agent itself is not kept);
* first app load of the day per browser as new or returning (public.js keeps
  only the date of the last visit in the browser, no ID);
* for calculations: the hour of the week, failures and refusals while another
  calculation ran, and the total run time (for the average);
* unique visitors per day, counted by a hash of the client address and
  User-Agent with a random salt that changes every day (JST). The salt is
  only kept in memory and is never written, so a hash cannot be traced back
  to an address, nor linked across days.

Requests from the admin site are not counted. Page views from obvious bots are
only counted in total; calculations are counted whoever runs them. Rows older than the retention period are deleted.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import re
import secrets
import threading
from urllib.parse import parse_qs, urlparse

JST=timezone(timedelta(hours=9))
PAGES=('/','/catalog.html','/data-licenses.html','/feedback.html')
LANGUAGES=('ja','en','fr','es','it','pt','de','ko')
# The app's tabs (index.html data-tab) that visitors can open.
FEATURES=('prediction','coverage','propagation-chart','diversity','mesh','annual','power','sites','conditions-tab',
          'space-weather-view','location-presets','antenna-presets','history','guide','guide-calc')
# A change of display language in the app, as 'from>to'.
SWITCHES=tuple(f'{a}>{b}' for a in LANGUAGES for b in LANGUAGES if a!=b)
RETURNS=('new','returning')
KINDS=('page','api','limited','lang','bot','country','feature','switch','pv_hour','api_hour','source','campaign',
       'device','browser','os','return','failed','busy','api_ms','invalid','cancelled','admin_api')
HOST=re.compile(r'[a-z0-9.-]{1,80}')
CAMPAIGN=re.compile(r'[A-Za-z0-9_.-]{1,40}')
# Coarse families only, checked in order (Edge and Opera also say Chrome; Chrome also says Safari).
BROWSERS=(('Edge',r'Edg(e|A|iOS)?/'),('Opera',r'OPR/|Opera'),('Samsung Internet',r'SamsungBrowser'),('Firefox',r'Firefox/|FxiOS'),
          ('Chrome',r'Chrome/|CriOS'),('Safari',r'Safari/'))
SYSTEMS=(('iOS',r'iPhone|iPad|iPod'),('Android',r'Android'),('ChromeOS',r'CrOS'),('Windows',r'Windows'),('macOS',r'Mac OS X|Macintosh'),('Linux',r'Linux'))
BOTS=re.compile(r'bot|crawl|spider|slurp|curl|wget|python-|httpclient|go-http|java/|headless|scrapy|monitor|uptime|preview|facebookexternalhit|whatsapp|embedly|iframely|vkshare|lighthouse|ptst/|validator|fetcher|okhttp|axios|node-fetch|undici',re.I)
MAX_DAYS=400


def is_bot(user_agent):
    return not user_agent or bool(BOTS.search(user_agent))


def agent(user_agent):
    """(device, browser, OS) families of a User-Agent."""
    family=lambda table:next((name for name,pattern in table if re.search(pattern,user_agent)),'other')
    system=family(SYSTEMS)
    if re.search(r'iPad|Tablet',user_agent) or system=='Android' and 'Mobile' not in user_agent:device='tablet'
    elif re.search(r'Mobi|iPhone|iPod',user_agent):device='mobile'
    else:device='desktop'
    return device,family(BROWSERS),system


def source(referrer,own_host):
    """Where a page view came from: the referring host (without www.), 'direct', or None within the site."""
    if not referrer:return 'direct'
    try:
        parsed=urlparse(referrer);host=(parsed.hostname or '').lower()
    except ValueError:return 'other'
    if parsed.scheme not in ('http','https') or not HOST.fullmatch(host):return 'other'
    if host==(own_host or '').split(':')[0].lower():return None
    return host[4:] if host.startswith('www.') else host


def campaign(query):
    """The campaign name a link carries (?ref= or ?utm_source=), e.g. from the pamphlet's QR code."""
    values=parse_qs(query or '')
    for name in ('ref','utm_source'):
        value=(values.get(name) or [''])[0].strip()
        if CAMPAIGN.fullmatch(value):return value.lower()
    return None


def slot(moment):
    """Hour of the week in JST, as 'weekday-hour' (0 = Monday)."""
    local=moment.astimezone(JST)
    return f'{local.weekday()}-{local.hour:02d}'


class Analytics:
    def __init__(self,connection,retention_days=400,clock=lambda:datetime.now(timezone.utc),country=None):
        self.connect,self.retention,self.clock=connection,max(1,retention_days),clock
        self.country=country or (lambda address:'--')
        self.lock=threading.Lock();self.salt_day=None;self.salt=b''

    def connection(self):
        # Closed after each use (with ... as c,c: also commits), since an event is written on many requests.
        c=self.connect()
        with c:
            c.execute('CREATE TABLE IF NOT EXISTS analytics_counts (day TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, count INTEGER NOT NULL, PRIMARY KEY (day,kind,key))')
            c.execute('CREATE TABLE IF NOT EXISTS analytics_visitors (day TEXT NOT NULL, visitor TEXT NOT NULL, PRIMARY KEY (day,visitor))')
        return closing(c)

    def today(self):
        return self.clock().astimezone(JST).date().isoformat()

    def visitor(self,day,client,user_agent):
        with self.lock:
            if day!=self.salt_day:
                # A new day: forget yesterday's salt and drop rows past the retention period.
                self.salt_day,self.salt=day,secrets.token_bytes(32)
                self.prune(day)
            salt=self.salt
        return hashlib.sha256(salt+client.encode()+b'\0'+user_agent.encode()).hexdigest()[:32]

    def prune(self,day):
        cutoff=(datetime.fromisoformat(day)-timedelta(days=self.retention)).date().isoformat()
        with self.connection() as c,c:
            c.execute('DELETE FROM analytics_counts WHERE day<?',(cutoff,))
            c.execute('DELETE FROM analytics_visitors WHERE day<?',(cutoff,))

    @staticmethod
    def count(c,day,kind,key,amount=1):
        c.execute('INSERT INTO analytics_counts VALUES (?,?,?,?) ON CONFLICT (day,kind,key) DO UPDATE SET count=count+excluded.count',(day,kind,key,amount))

    def add(self,kind,key,client='',user_agent='',events=()):
        """Count one event (and any more as (kind, key, amount)). Analytics never breaks a request, so errors are only logged."""
        try:
            day=self.today()
            # Calculations count whoever runs them; what visitors do in the app leaves out bots.
            if kind in ('page','lang','feature','switch','return') and is_bot(user_agent):kind,key,events='bot',kind,()
            with self.connection() as c,c:
                self.count(c,day,kind,key)
                for extra in events:self.count(c,day,*extra)
        except Exception as e:
            print('analytics:',type(e).__name__,e,flush=True)

    def calculation(self,path,status,seconds,cancelled=False):
        """The outcome of a calculation that the limit let through: done, refused input (400), stopped by the visitor,
        busy with another calculation (409), or failed (any other status)."""
        events=[('api_hour',slot(self.clock()),1)]
        if status==200:events.append(('api_ms',path,max(0,round(seconds*1000))))
        elif status==400:events.append(('invalid',path,1))
        elif status==409:events.append(('cancelled' if cancelled else 'busy',path,1))
        else:events.append(('failed',path,1))
        self.add('api',path,events=events)

    def page(self,path,client,user_agent,referrer='',host='',query=''):
        path='/' if path=='/index.html' else path
        if is_bot(user_agent):return self.add('page',path,user_agent=user_agent)
        events=[('pv_hour',slot(self.clock()),1)]
        origin=source(referrer,host)
        if origin:events.append(('source',origin,1))
        name=campaign(query)
        if name:events.append(('campaign',name,1))
        self.add('page',path,user_agent=user_agent,events=events)
        try:
            day=self.today();visitor=self.visitor(day,client,user_agent)
            with self.connection() as c,c:
                if c.execute('INSERT OR IGNORE INTO analytics_visitors VALUES (?,?)',(day,visitor)).rowcount!=1:return
                # Each visitor of the day is counted once in their country and by device, browser and OS.
                device,browser,system=agent(user_agent)
                for kind,key in (('country',self.country(client)),('device',device),('browser',browser),('os',system)):self.count(c,day,kind,key)
        except Exception as e:
            print('analytics:',type(e).__name__,e,flush=True)

    def rows(self,start,end=None):
        """Raw daily counts and daily visitors from start (and before end), for the report and the CSV."""
        end=end or '9999'
        with self.connection() as c:
            counts=c.execute('SELECT day,kind,key,count FROM analytics_counts WHERE day>=? AND day<? ORDER BY day,kind,key',(start,end)).fetchall()
            visitors=dict(c.execute('SELECT day,COUNT(*) FROM analytics_visitors WHERE day>=? AND day<? GROUP BY day',(start,end)).fetchall())
        return counts,visitors

    def window(self,days,last=None):
        """The period of `days` days ending with `last` (a JST date, default today), and the period before it."""
        days=max(1,min(MAX_DAYS,days))
        end=datetime.fromisoformat(last or self.today())
        return days,end,(end-timedelta(days=days-1)).date().isoformat(),(end-timedelta(days=2*days-1)).date().isoformat()

    def summary(self,counts,visitors):
        field=dict(page='page_views',api='api_calls',limited='api_limited',bot='bots',failed='api_failed',busy='api_busy')
        total=dict(page_views=0,visitors=sum(visitors.values()),api_calls=0,api_limited=0,bots=0,api_failed=0,api_busy=0)
        for _,kind,_,count in counts:
            if kind in field:total[field[kind]]+=count
        return total

    def csv(self,days):
        """The raw daily counts of the period as CSV (day, kind, key, count), visitors included."""
        days,end,start,_=self.window(days)
        counts,visitors=self.rows(start)
        lines=['day,kind,key,count']+[f'{d},visitors,,{n}' for d,n in sorted(visitors.items())]+[f'{d},{k},{key},{n}' for d,k,key,n in counts]
        return '\n'.join(lines)+'\n'

    def report(self,days,last=None):
        days,end,start,previous=self.window(days,last)
        counts,visitors=self.rows(start,(end+timedelta(days=1)).date().isoformat())
        before=self.summary(*self.rows(previous,start))
        daily={(end-timedelta(days=i)).date().isoformat():dict(page_views=0,visitors=0,api_calls=0,api_limited=0,bots=0) for i in range(days-1,-1,-1)}
        totals={k:{} for k in KINDS}
        field=dict(page='page_views',api='api_calls',limited='api_limited',bot='bots')
        for day,kind,key,count in counts:
            if kind not in totals or day not in daily:continue
            totals[kind][key]=totals[kind].get(key,0)+count
            if kind in field:daily[day][field[kind]]+=count
        for day,n in visitors.items():
            if day in daily:daily[day]['visitors']=n
        # The language comes from the app's script after the page has loaded, so a view of the app whose script never ran
        # (left at once, no JavaScript, a link preview) has none: counted as unknown so that languages add up to the app's page views.
        missing=totals['page'].get('/',0)-sum(totals['lang'].values())
        if missing>0:totals['lang']['--']=missing
        rows=[dict(day=d,**v) for d,v in daily.items()]
        summary=self.summary([c for c in counts if c[0] in daily],{d:n for d,n in visitors.items() if d in daily})
        return dict(start=start,end=end.date().isoformat(),days=rows,summary=summary,previous=before,previous_start=previous,
                    pages=totals['page'],api=totals['api'],limited=totals['limited'],failed=totals['failed'],busy=totals['busy'],invalid=totals['invalid'],cancelled=totals['cancelled'],admin_api=totals['admin_api'],api_ms=totals['api_ms'],
                    languages=totals['lang'],countries=totals['country'],features=totals['feature'],switches=totals['switch'],
                    page_hours=totals['pv_hour'],api_hours=totals['api_hour'],sources=totals['source'],campaigns=totals['campaign'],
                    devices=totals['device'],browsers=totals['browser'],systems=totals['os'],returns=totals['return'],
                    retention_days=self.retention,timezone='Asia/Tokyo')
