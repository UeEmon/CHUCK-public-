"""Self-hosted access analytics for the public site (shown on the admin site only).

Nothing leaves the server and no cookie is set. Only daily counts are kept:

* page views of the public HTML pages, calculations run (and refused by the
  limit) per API, and app loads per UI language;
* tabs (features) opened, once per tab and app load, and changes of display
  language (from which language to which);
* visitors per country: the country code of a new visitor of the day, looked
  up in memory (geoip.py); the address itself is not kept;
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

JST=timezone(timedelta(hours=9))
PAGES=('/','/catalog.html','/data-licenses.html','/feedback.html')
LANGUAGES=('ja','en','fr','es','it','pt','de','ko')
# The app's tabs (index.html data-tab) that visitors can open.
FEATURES=('prediction','coverage','propagation-chart','diversity','mesh','annual','power','sites','conditions-tab',
          'space-weather-view','location-presets','antenna-presets','history')
# A change of display language in the app, as 'from>to'.
SWITCHES=tuple(f'{a}>{b}' for a in LANGUAGES for b in LANGUAGES if a!=b)
KINDS=('page','api','limited','lang','bot','country','feature','switch')
BOTS=re.compile(r'bot|crawl|spider|slurp|curl|wget|python-|httpclient|go-http|java/|headless|scrapy|monitor|uptime|preview',re.I)
MAX_DAYS=400


def is_bot(user_agent):
    return not user_agent or bool(BOTS.search(user_agent))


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

    def add(self,kind,key,client='',user_agent='',visit=False):
        """Count one event. Analytics never breaks a request, so errors are only logged."""
        try:
            day=self.today()
            # Calculations count whoever runs them; page views and languages leave out bots.
            if kind in ('page','lang','feature','switch') and is_bot(user_agent):kind,key='bot',kind
            with self.connection() as c,c:
                c.execute('INSERT INTO analytics_counts VALUES (?,?,?,1) ON CONFLICT (day,kind,key) DO UPDATE SET count=count+1',(day,kind,key))
            if visit and kind!='bot':
                visitor=self.visitor(day,client,user_agent)
                with self.connection() as c,c:
                    new=c.execute('INSERT OR IGNORE INTO analytics_visitors VALUES (?,?)',(day,visitor)).rowcount==1
                    # Each visitor of the day is counted once in their country.
                    if new:c.execute('INSERT INTO analytics_counts VALUES (?,?,?,1) ON CONFLICT (day,kind,key) DO UPDATE SET count=count+1',(day,'country',self.country(client)))
        except Exception as e:
            print('analytics:',type(e).__name__,e,flush=True)

    def page(self,path,client,user_agent):
        self.add('page','/' if path=='/index.html' else path,client,user_agent,visit=True)

    def report(self,days):
        days=max(1,min(MAX_DAYS,days))
        end=datetime.fromisoformat(self.today());start=(end-timedelta(days=days-1)).date().isoformat()
        with self.connection() as c:
            counts=c.execute('SELECT day,kind,key,count FROM analytics_counts WHERE day>=? ORDER BY day',(start,)).fetchall()
            visitors=dict(c.execute('SELECT day,COUNT(*) FROM analytics_visitors WHERE day>=? GROUP BY day',(start,)).fetchall())
        daily={(end-timedelta(days=i)).date().isoformat():dict(page_views=0,visitors=0,api_calls=0,api_limited=0,bots=0) for i in range(days-1,-1,-1)}
        totals={k:{} for k in KINDS}
        field=dict(page='page_views',api='api_calls',limited='api_limited',bot='bots')
        for day,kind,key,count in counts:
            if kind not in totals or day not in daily:continue
            totals[kind][key]=totals[kind].get(key,0)+count
            if kind in field:daily[day][field[kind]]+=count
        for day,n in visitors.items():
            if day in daily:daily[day]['visitors']=n
        rows=[dict(day=d,**v) for d,v in daily.items()]
        summary={k:sum(r[k] for r in rows) for k in ('page_views','visitors','api_calls','api_limited','bots')}
        return dict(start=start,end=end.date().isoformat(),days=rows,summary=summary,pages=totals['page'],api=totals['api'],
                    limited=totals['limited'],languages=totals['lang'],countries=totals['country'],features=totals['feature'],switches=totals['switch'],retention_days=self.retention,timezone='Asia/Tokyo')
