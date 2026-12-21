"""Access analytics reports as PDF, mailed every day, week and month (public version only).

At CHUCK_REPORT_HOUR_UTC (default 0, i.e. 00:00Z = 09:00 JST) the reports whose
period ended the day before (JST) are made from the same daily counts as the
admin page and sent by SMTP to CHUCK_REPORT_TO: the daily report of the previous
day every day, the weekly report of the week Sunday to Saturday on Sundays, and
the monthly report of the previous month on the 1st. Weekly and monthly reports
add a trend analysis: changes from the period before, the long-term direction,
peaks, and the items that grew, shrank or appeared. Nothing else leaves the
server: the PDF holds only counts, as the admin page does. Each report is sent
once; a failure is retried every 30 minutes up to 5 times. The last results are
kept in the analytics_mail table and shown on the admin page.

The PDF is written with the standard library only. Japanese text uses the
standard Adobe-Japan1 font HeiseiKakuGo-W5 without embedding it, so PDF viewers
(Acrobat, macOS Preview, Chrome, poppler) show it with their own Japanese font.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
import os
import re
import smtplib
import ssl
import threading
import time

import analytics

A4=(595.28,841.89)
MARGIN=40
ACCENT=(0.337,0.851,0.690)
RX=(0.969,0.725,0.396)
INK=(0.10,0.13,0.17)
MUTED=(0.40,0.45,0.50)
LINE=(0.82,0.85,0.88)
API={'/api/predict':'24時間予測','/api/coverage':'カバー範囲（1時刻）','/api/coverage-matrix':'カバー範囲（周波数×時刻）','/api/diversity':'ダイバーシティー予測',
     '/api/mesh':'メッシュ予測','/api/annual':'12か月予測','/api/power':'必要な送信電力','/api/sites':'拠点の候補','/api/coverage-stations':'送信所の重ね合わせ'}
FEATURES={'prediction':'24時間予測','coverage':'カバー範囲','propagation-chart':'Propagation Chart','diversity':'ダイバーシティー予測','mesh':'メッシュ予測',
          'annual':'12か月予測','power':'必要な送信電力','sites':'拠点の候補','conditions-tab':'予測条件・宇宙天気','space-weather-view':'宇宙天気の実況・予報',
          'location-presets':'地点プリセット','antenna-presets':'アンテナプリセット','history':'計算履歴',
          'guide':'はじめての方へ（案内を開いた回数）','guide-calc':'案内からの計算'}
PAGES={'/':'アプリ','/catalog.html':'アンテナ資料の送付','/data-licenses.html':'外部データの出典・ライセンス・利用条件','/feedback.html':'不具合の報告・機能の要望'}
DEVICES={'desktop':'パソコン','mobile':'スマートフォン','tablet':'タブレット'}
RETURNS={'new':'新規','returning':'再訪'}
WEEKDAYS='月火水木金土日'
SEARCH=re.compile(r'(^|\.)(google\.[a-z.]+|bing\.com|search\.yahoo\.[a-z.]+|yahoo\.co\.jp|duckduckgo\.com|baidu\.com|yandex\.[a-z.]+|naver\.com|ecosia\.org|search\.brave\.com|startpage\.com)$')
SOCIAL=re.compile(r'(^|\.)(t\.co|x\.com|twitter\.com|facebook\.com|instagram\.com|linkedin\.com|lnkd\.in|reddit\.com|youtube\.com|threads\.net|bsky\.app|line\.me|discord\.com|qrz\.com)$|^mastodon\.')


def group(host):
    if host=='direct':return '直接（ブックマーク・URLの入力・QRコードなど）'
    if host=='other':return '不明'
    return '検索エンジン' if SEARCH.search(host) else 'SNS・コミュニティ' if SOCIAL.search(host) else 'その他のサイト'


# Helvetica (one of the 14 standard PDF fonts) for ASCII, widths of characters 32-126 in 1/1000 em.
HELVETICA=[278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,
           1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,
           333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584]


def latin(ch):
    return 32<=ord(ch)<=126


def runs(text):
    """Pieces of text that use one font: ASCII in Helvetica, the rest in the Japanese font."""
    out=[]
    for ch in text:
        if out and latin(out[-1][-1])==latin(ch):out[-1]+=ch
        else:out.append(ch)
    return out


def width(text,size):
    return sum(HELVETICA[ord(ch)-32]/1000 if latin(ch) else 1.0 for ch in text)*size


def num(n):
    return f'{n:,}'


class Page:
    """Drawing commands of one page, in points from the top left."""
    def __init__(self):
        self.ops=[]

    def color(self,rgb,stroke=False):
        self.ops.append('%.3f %.3f %.3f %s'%(*rgb,'RG' if stroke else 'rg'))

    def text(self,x,y,value,size=9,rgb=INK,align='left'):
        value=str(value)
        if align=='right':x-=width(value,size)
        elif align=='center':x-=width(value,size)/2
        self.color(rgb)
        parts=[]
        for run in runs(value):
            if latin(run[0]):
                escaped=run.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
                parts.append(f'/F2 {size} Tf ({escaped}) Tj')
            else:
                # UCS-2 big endian for the UniJIS-UCS2-H CMap; characters outside the BMP are shown as a geta mark.
                parts.append(f'/F1 {size} Tf <'+''.join('%04X'%ord(ch) if ord(ch)<0x10000 else '3013' for ch in run)+'> Tj')
        self.ops.append(f'BT {x:.2f} {A4[1]-y:.2f} Td '+' '.join(parts)+' ET')

    def rect(self,x,y,w,h,rgb):
        self.color(rgb)
        self.ops.append(f'{x:.2f} {A4[1]-y-h:.2f} {w:.2f} {h:.2f} re f')

    def line(self,x1,y1,x2,y2,rgb=LINE,lw=0.5):
        self.color(rgb,True)
        self.ops.append(f'{lw} w {x1:.2f} {A4[1]-y1:.2f} m {x2:.2f} {A4[1]-y2:.2f} l S')

    def circle(self,x,y,r,rgb):
        # Four Bezier arcs.
        k=0.5523*r;y=A4[1]-y
        self.color(rgb)
        self.ops.append(f'{x+r:.2f} {y:.2f} m {x+r:.2f} {y+k:.2f} {x+k:.2f} {y+r:.2f} {x:.2f} {y+r:.2f} c '
                        f'{x-k:.2f} {y+r:.2f} {x-r:.2f} {y+k:.2f} {x-r:.2f} {y:.2f} c {x-r:.2f} {y-k:.2f} {x-k:.2f} {y-r:.2f} {x:.2f} {y-r:.2f} c '
                        f'{x+k:.2f} {y-r:.2f} {x+r:.2f} {y-k:.2f} {x+r:.2f} {y:.2f} c f')


def pdf(pages,title):
    """A PDF file of the pages, with the Japanese font referenced (not embedded)."""
    objects=[]
    def add(body):
        objects.append(body);return len(objects)
    catalog=add(None);tree=add(None)
    descriptor=add(b'<< /Type /FontDescriptor /FontName /HeiseiKakuGo-W5 /Flags 4 /FontBBox [-92 -250 1010 922] /ItalicAngle 0 /Ascent 752 /Descent -221 /CapHeight 737 /StemV 114 >>')
    descendant=add(b'<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HeiseiKakuGo-W5 /CIDSystemInfo << /Registry (Adobe) /Ordering (Japan1) /Supplement 2 >> '
                   b'/FontDescriptor %d 0 R /DW 1000 /W [231 389 500] >>'%descriptor)
    font=add(b'<< /Type /Font /Subtype /Type0 /BaseFont /HeiseiKakuGo-W5-UniJIS-UCS2-H /Encoding /UniJIS-UCS2-H /DescendantFonts [%d 0 R] >>'%descendant)
    helvetica=add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    kids=[]
    for page in pages:
        stream='\n'.join(page.ops).encode('ascii')
        content=add(b'<< /Length %d >>\nstream\n'%len(stream)+stream+b'\nendstream')
        kids.append(add(b'<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>'%(tree,*A4,font,helvetica,content)))
    objects[catalog-1]=b'<< /Type /Catalog /Pages %d 0 R >>'%tree
    objects[tree-1]=b'<< /Type /Pages /Kids [%s] /Count %d >>'%(b' '.join(b'%d 0 R'%k for k in kids),len(kids))
    info=add(b'<< /Title <FEFF%s> /Producer (CHUCK) >>'%''.join('%04X'%ord(c) for c in title if ord(c)<0x10000).encode())
    out=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');offsets=[]
    for i,body in enumerate(objects,1):
        offsets.append(len(out));out+=b'%d 0 obj\n'%i+body+b'\nendobj\n'
    xref=len(out)
    out+=b'xref\n0 %d\n0000000000 65535 f \n'%(len(objects)+1)+b''.join(b'%010d 00000 n \n'%o for o in offsets)
    out+=b'trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n'%(len(objects)+1,catalog,info,xref)
    return bytes(out)


class Layout:
    """Pages filled from the top, with a new page when the next block does not fit."""
    def __init__(self,header):
        self.pages=[];self.header=header;self.new()

    def new(self):
        self.page=Page();self.pages.append(self.page);self.y=MARGIN
        self.header(self.page,len(self.pages));self.y+=34

    def need(self,height):
        if self.y+height>A4[1]-MARGIN:self.new()

    def heading(self,text):
        self.need(40);self.y+=10
        self.page.text(MARGIN,self.y+10,text,12);self.y+=20

    def note(self,text,size=7.5):
        # Wrapped to the page width.
        line='';limit=A4[0]-2*MARGIN
        for ch in text:
            if width(line+ch,size)>limit:
                self.need(12);self.page.text(MARGIN,self.y+size,line,size,MUTED);self.y+=size+3;line=''
            line+=ch
        if line:self.need(12);self.page.text(MARGIN,self.y+size,line,size,MUTED);self.y+=size+5

    def table(self,headers,rows,widths,x=MARGIN,empty='まだありません'):
        """Columns after the first are numbers, right aligned. Returns the height used."""
        row_h=14;top=self.y
        if not rows:
            self.need(row_h);self.page.text(x,self.y+10,empty,8,MUTED);self.y+=row_h+4;return
        self.need(row_h*2)
        def head():
            cx=x
            for i,(h,w) in enumerate(zip(headers,widths)):
                self.page.text(cx+w-4 if i else cx+2,self.y+9,h,7,MUTED,'right' if i else 'left');cx+=w
            self.y+=row_h;self.page.line(x,self.y-2,x+sum(widths),self.y-2)
        head()
        for row in rows:
            if self.y+row_h>A4[1]-MARGIN:self.new();head()
            cx=x
            for i,(v,w) in enumerate(zip(row,widths)):
                self.page.text(cx+w-4 if i else cx+2,self.y+9,num(v) if isinstance(v,int) else v,8,INK,'right' if i else 'left');cx+=w
            self.y+=row_h;self.page.line(x,self.y-2,x+sum(widths),self.y-2,(0.92,0.93,0.95))
        self.y+=6


KINDS={'daily':'日報','weekly':'週報','monthly':'月報'}
UNIT={'daily':'前日','weekly':'前週','monthly':'前月'}


def share(n,total):
    return f'{100*n/total:.1f}%' if total else '—'


def pct(now,was):
    """Change from `was` to `now` as a signed percentage, '—' when there is nothing to compare with."""
    if not was:return '—'
    v=round(100*(now-was)/was)
    return f'+{v}%' if v>0 else f'−{-v}%' if v<0 else '±0%'


def change(now,was,unit='前日'):
    if not was:return f'{unit}：0' if now else '—'
    return f'{unit}比 {pct(now,was)}'


def top(data,limit,label=None):
    rows=sorted((data or {}).items(),key=lambda kv:-kv[1])
    total=sum(n for _,n in rows)
    return [[(label or {}).get(k,k),n,share(n,total)] for k,n in rows[:limit]],total


def month_end(day):
    return (day.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)


def period(kind,end):
    """First and last JST date of the report that ends with `end` (a monthly report covers end's month)."""
    if kind=='daily':return end,end
    if kind=='weekly':return end-timedelta(days=6),end
    return end.replace(day=1),month_end(end)


def before(kind,start,end):
    """The period just before, of the same kind."""
    if kind=='monthly':
        last=start-timedelta(days=1);return last.replace(day=1),last
    n=(end-start).days+1
    return start-timedelta(days=n),start-timedelta(days=1)


def latest(kind,today):
    """End of the latest finished period of this kind, seen on JST date `today`."""
    yesterday=today-timedelta(days=1)
    if kind=='daily':return yesterday
    if kind=='weekly':return yesterday-timedelta(days=(yesterday.weekday()-5)%7) # weeks run Sunday to Saturday
    return today.replace(day=1)-timedelta(days=1)


def due_kinds(today):
    """Reports whose period ended yesterday (JST): daily always, weekly on Sundays, monthly on the 1st."""
    yesterday=today-timedelta(days=1)
    return [k for k in KINDS if latest(k,today)==yesterday]


def label(kind,start,end):
    if kind=='daily':return end.isoformat()
    if kind=='weekly':return f'{start.isoformat()}〜{end.isoformat()}'
    return f'{end.year}年{end.month}月'


def fetch(store,start,end):
    return prepare(store.report((end-start).days+1,end.isoformat()))


def series(days,kind):
    """Daily rows summed by week (Sunday to Saturday) or month: [(label, page views, visitors)]."""
    out={}
    for d in days:
        day=datetime.fromisoformat(d['day']).date()
        key=(day-timedelta(days=(day.weekday()+1)%7)).isoformat()[5:] if kind=='weekly' else f'{day.year%100:02d}/{day.month:02d}'
        pv,vis=out.get(key,(0,0));out[key]=(pv+d['page_views'],vis+d['visitors'])
    return [(k,pv,vis) for k,(pv,vis) in out.items()]


def slope(values):
    """Least squares slope per step, relative to the mean (0.05 = +5% of the average per step)."""
    n=len(values);mean=sum(values)/n if n else 0
    if n<3 or not mean:return 0.0
    mx=(n-1)/2
    return sum((i-mx)*(v-mean) for i,v in enumerate(values))/sum((i-mx)**2 for i in range(n))/mean


def movers(now,was,name,limit=3):
    """Items that grew or shrank the most, and items new in this period."""
    diff=sorted(((now.get(k,0)-was.get(k,0),k) for k in set(now)|set(was)),key=lambda t:(-abs(t[0]),t[1]))
    up=[f'{name(k)} +{d}（{was.get(k,0)}→{now.get(k,0)}）' for d,k in diff if d>0][:limit]
    down=[f'{name(k)} −{-d}（{was.get(k,0)}→{now.get(k,0)}）' for d,k in diff if d<0][:limit]
    new=[name(k) for k in sorted(now,key=lambda k:-now[k]) if k not in was][:5]
    return up,down,new


def findings(kind,cur,prev,trend):
    """Plain sentences on the trends of a weekly or monthly report."""
    s,p=cur['summary'],prev['summary'];unit=UNIT[kind];days=cur['days']
    if not s['page_views'] and not s['api_calls']:return ['この期間のアクセスはありませんでした。']
    n=len(days);pn=max(1,(datetime.fromisoformat(cur['start'])-datetime.fromisoformat(prev['start'])).days)
    # A month is compared by daily averages, since months differ in length.
    avg=(lambda v,k:v/k) if kind=='monthly' else (lambda v,k:v)
    out=[f'ページビューは{unit}比 {pct(avg(s["page_views"],n),avg(p["page_views"],pn))}、ユニーク訪問者は {pct(avg(s["visitors"],n),avg(p["visitors"],pn))}、'
         f'計算の実行回数は {pct(avg(s["api_calls"],n),avg(p["api_calls"],pn))} でした。']
    peak=max(days,key=lambda d:d['page_views'])
    out.append(f'1日平均のページビューは {s["page_views"]/n:.1f}、最も多かった日は {peak["day"]}（{WEEKDAYS[datetime.fromisoformat(peak["day"]).weekday()]}）の {num(peak["page_views"])} です。')
    weekday=[d['page_views'] for d in days if datetime.fromisoformat(d['day']).weekday()<5];weekend=[d['page_views'] for d in days if datetime.fromisoformat(d['day']).weekday()>=5]
    if weekday and weekend:out.append(f'平日の1日平均は {sum(weekday)/len(weekday):.1f}、土日は {sum(weekend)/len(weekend):.1f} です。')
    hours={}
    for key,v in cur['page_hours'].items():hours[int(key[2:])]=hours.get(int(key[2:]),0)+v
    if hours:
        h=max(hours,key=hours.get);out.append(f'最も多い時間帯は日本時間の {h}時台です（ページビューの {share(hours[h],sum(hours.values()))}）。')
    values=[pv for _,pv,_ in trend]
    if len(values)>=3:
        rate=slope(values);steps={'weekly':'週','monthly':'か月'}[kind]
        direction='増加傾向' if rate>=0.03 else '減少傾向' if rate<=-0.03 else '横ばい'
        out.append(f'直近{len(values)}{steps}のページビューは{direction}です（1{steps}あたり平均の {"+" if rate>=0 else "−"}{abs(round(100*rate))}%）。')
    for title,key,name in (('リンク元のサイト','sources_sites',str),('キャンペーン','campaigns',str),('機能','features',lambda k:FEATURES.get(k,k)),
                           ('国・地域','countries',lambda k:'不明' if k=='--' else k),('表示言語','languages',lambda k:'不明' if k=='--' else k),('ページ','pages',lambda k:PAGES.get(k,k))):
        up,down,new=movers(cur.get(key) or {},prev.get(key) or {},name)
        if up:out.append(f'{title}で増えたもの：'+'、'.join(up))
        if down:out.append(f'{title}で減ったもの：'+'、'.join(down))
        if new and prev['summary']['page_views']:out.append(f'新しく現れた{title}：'+'、'.join(new))
    rate=lambda r:share(sum(r['failed'].values()),sum(r['api'].values()))
    out.append(f'計算の失敗率は {rate(cur)}（{unit} {rate(prev)}）、上限による拒否は {num(s["api_limited"])}件（{unit} {num(p["api_limited"])}件）です。')
    mobile=lambda r:share(r['devices'].get('mobile',0)+r['devices'].get('tablet',0),sum(r['devices'].values()))
    back=lambda r:share(r['returns'].get('returning',0),sum(r['returns'].values()))
    if sum(cur['returns'].values()):
        out.append(f'スマートフォン・タブレットからの訪問は {mobile(cur)}（{unit} {mobile(prev)}）、再訪の割合は {back(cur)}（{unit} {back(prev)}）です。')
    elif sum(cur['devices'].values()):out.append(f'スマートフォン・タブレットからの訪問は {mobile(cur)}（{unit} {mobile(prev)}）です。')
    return out


def build(store,day,site='',kind='daily'):
    """The report of one period as PDF bytes and a short text for the mail body.
    `day` is a JST date (YYYY-MM-DD) in the period: the day itself, the last day of the week, or any day of the month."""
    start,end=period(kind,datetime.fromisoformat(day).date())
    pstart,pend=before(kind,start,end)
    cur=fetch(store,start,end);prev=fetch(store,pstart,pend)
    s=cur['summary'];p=prev['summary'];unit=UNIT[kind];n=(end-start).days+1
    title=f'CHUCK アクセス解析 {KINDS[kind]} {label(kind,start,end)}'
    made=datetime.now(timezone.utc).astimezone(analytics.JST).strftime('%Y-%m-%d %H:%M JST')

    def header(page,number):
        page.rect(0,0,A4[0],6,ACCENT)
        page.text(MARGIN,MARGIN+4,title,15)
        page.text(A4[0]-MARGIN,MARGIN-16,f'{site}  作成：{made}  {number}ページ'.strip(),7,MUTED,'right')

    doc=Layout(header)
    span=f'{start.isoformat()}〜{end.isoformat()}' if n>1 else day
    doc.note(f'集計期間：{span}（日本時間）。公開サイトの利用状況で、管理サイトからのアクセスは含みません。'
             '外部の解析サービスやCookieは使わず、日ごとの件数だけから作っています。')
    if kind=='monthly':doc.note(f'{unit}比は1日平均で比べています（{pstart.isoformat()}〜{pend.isoformat()}）。')
    elif kind=='weekly':doc.note(f'{unit}は {pstart.isoformat()}〜{pend.isoformat()} です。')
    doc.y+=4
    # Summary tiles, compared with the period before.
    compare=(lambda now,was:change(now/n,was/max(1,(pend-pstart).days+1),unit)) if kind=='monthly' else (lambda now,was:change(now,was,unit))
    tiles=[('ページビュー','page_views'),('ユニーク訪問者','visitors'),('計算の実行回数','api_calls'),('上限で拒否','api_limited'),('計算の失敗','api_failed'),('ボット等（除外）','bots')]
    w=(A4[0]-2*MARGIN-5*8)/6;doc.need(62)
    for i,(name,key) in enumerate(tiles):
        x=MARGIN+i*(w+8)
        doc.page.rect(x,doc.y,w,54,(0.95,0.97,0.98));doc.page.rect(x,doc.y,2,54,ACCENT)
        doc.page.text(x+8,doc.y+12,name,7,MUTED);doc.page.text(x+8,doc.y+32,num(s[key]),16)
        doc.page.text(x+8,doc.y+46,compare(s[key],p[key]),6.5,MUTED)
    doc.y+=64

    def chart(title_text,points,every):
        """Bars of page views and dots of unique visitors."""
        doc.heading(title_text)
        h=120;doc.need(h+30)
        left=MARGIN+28;plot_w=A4[0]-MARGIN-left;top_y=doc.y;peak=max([1]+[max(pv,vis) for _,pv,vis in points])
        y=lambda v:top_y+h-h*v/peak
        for v in (0,peak/2,peak):
            doc.page.line(left,y(v),A4[0]-MARGIN,y(v));doc.page.text(left-4,y(v)+3,num(round(v)),6.5,MUTED,'right')
        step=plot_w/max(1,len(points))
        for i,(name,pv,vis) in enumerate(points):
            x=left+i*step
            if pv:doc.page.rect(x+step*.18,y(pv),step*.64,top_y+h-y(pv),ACCENT)
            doc.page.circle(x+step/2,y(vis),1.8,RX)
            if i%every==0 or i==len(points)-1:doc.page.text(x+step/2,top_y+h+10,name,6.5,MUTED,'center')
        doc.y=top_y+h+16
        doc.page.rect(MARGIN,doc.y,8,6,ACCENT);doc.page.text(MARGIN+11,doc.y+6,'ページビュー',7,MUTED)
        doc.page.circle(MARGIN+78,doc.y+3,2.5,RX);doc.page.text(MARGIN+84,doc.y+6,'ユニーク訪問者',7,MUTED);doc.y+=16

    trend=[]
    if kind=='daily':
        week=fetch(store,end-timedelta(days=6),end)
        month=store.report(30,end.isoformat())
        chart('直近30日の推移',[(d['day'][5:],d['page_views'],d['visitors']) for d in month['days']],5)
    else:
        # The trend over the last 12 weeks or 12 months, then the days of this period.
        first=end-timedelta(days=83) if kind=='weekly' else (start.replace(day=1)-timedelta(days=330)).replace(day=1)
        history=store.report(min(analytics.MAX_DAYS,(end-first).days+1),end.isoformat())['days']
        trend=series(history,kind)
        doc.heading('傾向の分析')
        for line in findings(kind,cur,prev,trend):doc.note('・'+line,8)
        chart('直近12週の推移（週ごとの合計）' if kind=='weekly' else '直近12か月の推移（月ごとの合計）',trend,1 if kind=='weekly' else 1)
        chart('日別の推移',[(d['day'][5:],d['page_views'],d['visitors']) for d in prev['days'][-7:]+cur['days']] if kind=='weekly' else
              [(d['day'][5:],d['page_views'],d['visitors']) for d in cur['days']],1 if kind=='weekly' else 5)
        # Main figures side by side with the period before.
        doc.heading('主な指標')
        rest=(A4[0]-2*MARGIN-160)/4
        rows=[[name,s[key],p[key],pct(s[key]/n,p[key]/max(1,(pend-pstart).days+1)) if kind=='monthly' else pct(s[key],p[key]),f'{s[key]/n:.1f}'] for name,key in tiles]
        doc.table(['指標','今期',unit,'増減','1日平均'],rows,[160]+[rest]*4)

    def both(title_text,header,key,name=None,limit=8,first=260):
        """One table with this period and, for comparison, the last 7 days (daily) or the period before."""
        doc.heading(title_text)
        d=cur.get(key) or {};other=(week if kind=='daily' else prev).get(key) or {}
        keys=sorted(set(d)|set(other),key=lambda k:(-d.get(k,0),-other.get(k,0)) if kind!='daily' else (-other.get(k,0),-d.get(k,0)))[:limit]
        t1=sum(d.values());t2=sum(other.values())
        show=lambda k:name(k) if callable(name) else (name or {}).get(k,k)
        if kind=='daily':
            rows=[[show(k),d.get(k,0),share(d.get(k,0),t1),other.get(k,0),share(other.get(k,0),t2)] for k in keys];heads=[header,day[5:],'割合','7日間','割合']
        else:
            rows=[[show(k),d.get(k,0),share(d.get(k,0),t1),other.get(k,0),pct(d.get(k,0),other.get(k,0)) if other.get(k,0) else ('新規' if d.get(k,0) else '—')] for k in keys]
            heads=[header,'今期','割合',unit,'増減']
        rest=(A4[0]-2*MARGIN-first)/4
        doc.table(heads,rows,[first,rest,rest,rest,rest])

    both('アクセスの経路','流入経路','sources_grouped')
    both('リンク元のサイト','サイト','sources_sites',limit=8 if kind=='daily' else 12)
    both('キャンペーン','キャンペーン名','campaigns',limit=6)
    both('機能別の利用（開いた回数）','機能','features',FEATURES,limit=13)
    # Calculations of the period with their outcome.
    doc.heading('計算の利用回数')
    rows=[]
    for k in sorted(set(cur['api'])|set(cur['limited']),key=lambda k:-cur['api'].get(k,0)):
        done=cur['api'].get(k,0)-sum(cur[x].get(k,0) for x in ('failed','busy','invalid','cancelled'))
        avg=cur['api_ms'].get(k);avg='—' if not done or avg is None else (f'{avg/done:.0f} ms' if avg/done<1000 else f'{avg/done/1000:.1f} s')
        rows.append([API.get(k,k),cur['api'].get(k,0),cur['limited'].get(k,0),cur['invalid'].get(k,0),cur['cancelled'].get(k,0),cur['busy'].get(k,0),cur['failed'].get(k,0),avg])
    rest=(A4[0]-2*MARGIN-160)/7
    doc.table(['計算の種類','実行回数','上限で拒否','入力エラー','中止','混雑','失敗','平均時間'],rows,[160]+[rest]*7)
    admin=sum(cur['admin_api'].values())
    if admin:doc.note(f'このほかに、管理サイトから {num(admin)}回 計算しました（上の表と実行回数には含みません）。')
    both('ページ別の表示回数','ページ','pages',PAGES)
    both('国・地域別の訪問者','国・地域','countries',lambda k:'不明' if k=='--' else k,limit=8 if kind=='daily' else 15)
    both('表示言語','表示言語','languages',lambda k:'不明' if k=='--' else k)
    both('言語の切り替え','切り替え前→切り替え後','switches',lambda k:k.replace('>',' → '))
    both('端末','端末','devices',DEVICES)
    both('ブラウザ','ブラウザ','browsers',lambda k:'その他' if k=='other' else k)
    both('OS','OS','systems',lambda k:'その他' if k=='other' else k)
    both('新規と再訪','区分','returns',RETURNS)

    # Weekday by hour: the last 7 days for a daily report, the whole period otherwise.
    doc.heading('曜日・時間帯（直近7日間のページビュー）' if kind=='daily' else '曜日・時間帯（期間中のページビュー）')
    hours=(week if kind=='daily' else cur)['page_hours'];peak=max([1]+list(hours.values()));cell=(A4[0]-2*MARGIN-24)/24;doc.need(8*13+10)
    for hour in range(24):doc.page.text(MARGIN+24+hour*cell+cell/2,doc.y+8,str(hour),6,MUTED,'center')
    doc.y+=11
    for wd in range(7):
        doc.page.text(MARGIN+8,doc.y+8,WEEKDAYS[wd],7,MUTED,'center')
        for hour in range(24):
            v=hours.get(f'{wd}-{hour:02d}',0);f=v/peak
            rgb=tuple(a+(b-a)*(0.15+0.85*f) for a,b in zip((0.93,0.95,0.96),ACCENT)) if v else (0.96,0.97,0.98)
            doc.page.rect(MARGIN+24+hour*cell+0.5,doc.y,cell-1,11,rgb)
            if v:doc.page.text(MARGIN+24+hour*cell+cell/2,doc.y+8,num(v),5.5,INK,'center')
        doc.y+=12.5
    doc.y+=6
    doc.note('経路はリンク元のドメイン名だけ、端末・ブラウザ・OSはUser-Agentの大まかな分類だけを保存しています。'
             '国・地域はDB-IPのIP to Country Lite（CC BY 4.0）で判定しています。IP Geolocation by DB-IP（https://db-ip.com）。')
    body=[title,'',
          f'ページビュー：{num(s["page_views"])}（{compare(s["page_views"],p["page_views"])}）',
          f'ユニーク訪問者：{num(s["visitors"])}（{compare(s["visitors"],p["visitors"])}）',
          f'計算の実行回数：{num(s["api_calls"])}（上限で拒否 {num(s["api_limited"])}、失敗 {num(s["api_failed"])}）']
    if kind!='daily':body+=['','傾向の分析']+['・'+line for line in findings(kind,cur,prev,trend)]
    body+=['','詳しくは添付のPDFを、最新の数値は管理サイトのアクセス解析を見てください。']
    return pdf(doc.pages,title),'\n'.join(body)+'\n'


def prepare(report):
    """Referring hosts grouped into kinds, as the admin page shows them."""
    grouped={};sites={}
    for host,n in (report.get('sources') or {}).items():
        grouped[group(host)]=grouped.get(group(host),0)+n
        if host not in ('direct','other'):sites[host]=n
    return dict(report,sources_grouped=grouped,sources_sites=sites)


def settings():
    env=os.environ.get
    recipients=[a.strip() for a in env('CHUCK_REPORT_TO','').split(',') if re.fullmatch(r'[^@\s,<>]+@[^@\s,<>]+\.[^@\s,<>]+',a.strip())]
    try:port=int(env('CHUCK_SMTP_PORT','587'))
    except ValueError:port=587
    try:hour=min(23,max(0,int(env('CHUCK_REPORT_HOUR_UTC','0'))))
    except ValueError:hour=0
    security=env('CHUCK_SMTP_SECURITY','starttls').strip().lower()
    return dict(to=recipients,host=env('CHUCK_SMTP_HOST','').strip(),port=port,user=env('CHUCK_SMTP_USER',''),password=env('CHUCK_SMTP_PASSWORD',''),
                sender=env('CHUCK_SMTP_FROM','').strip() or env('CHUCK_SMTP_USER','').strip(),
                security=security if security in ('starttls','ssl','none') else 'starttls',hour=hour,site=env('CHUCK_REPORT_SITE','').strip()[:80])


def configured(cfg):
    return bool(cfg['to'] and cfg['host'] and cfg['sender'])


def send(cfg,subject,text,attachment,filename):
    message=EmailMessage()
    message['Subject']=subject;message['From']=formataddr(('CHUCK',cfg['sender']));message['To']=', '.join(cfg['to'])
    message['Message-ID']=make_msgid(domain=cfg['sender'].rsplit('@',1)[-1])
    message.set_content(text)
    message.add_attachment(attachment,maintype='application',subtype='pdf',filename=filename)
    context=ssl.create_default_context()
    if cfg['security']=='ssl':client=smtplib.SMTP_SSL(cfg['host'],cfg['port'],timeout=30,context=context)
    else:client=smtplib.SMTP(cfg['host'],cfg['port'],timeout=30)
    with client:
        if cfg['security']=='starttls':client.starttls(context=context)
        if cfg['user']:client.login(cfg['user'],cfg['password'])
        client.send_message(message)


class Reports:
    """Builds and mails the daily, weekly (Sundays) and monthly (1st) reports once each, and remembers what was sent."""
    RETRY_SECONDS=1800
    MAX_TRIES=5

    def __init__(self,store,connection,clock=lambda:datetime.now(timezone.utc),sender=send):
        self.store,self.connect,self.clock,self.sender=store,connection,clock,sender
        self.lock=threading.Lock()

    def connection(self):
        c=self.connect()
        with c:
            c.execute('CREATE TABLE IF NOT EXISTS analytics_mail (kind TEXT NOT NULL, day TEXT NOT NULL, sent_at TEXT, tries INTEGER NOT NULL, tried_at TEXT NOT NULL, error TEXT, PRIMARY KEY (kind,day))')
            # Daily reports sent before weekly and monthly ones existed.
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='analytics_reports'").fetchone():
                c.execute("INSERT OR IGNORE INTO analytics_mail SELECT 'daily',day,sent_at,tries,tried_at,error FROM analytics_reports")
                c.execute('DROP TABLE analytics_reports')
        return closing(c)

    def today(self):
        return self.clock().astimezone(analytics.JST).date()

    def end(self,kind,value=''):
        """The last day of the report asked for: of the given date's period, or the latest finished one. None if the date is invalid."""
        if kind not in KINDS:return None
        if not value:return latest(kind,self.today())
        try:day=datetime.strptime(value,'%Y-%m-%d').date()
        except ValueError:return None
        return period(kind,day)[1]

    def pdf(self,kind,day):
        return build(self.store,day.isoformat(),settings()['site'],kind)

    def due(self):
        """(kind, last day) of the reports that should go out now."""
        cfg=settings();now=self.clock()
        if not configured(cfg) or now.hour<cfg['hour']:return []
        today=self.today();out=[]
        with self.connection() as c:
            for kind in due_kinds(today):
                day=latest(kind,today).isoformat()
                row=c.execute('SELECT sent_at,tries,tried_at FROM analytics_mail WHERE kind=? AND day=?',(kind,day)).fetchone()
                if row and (row[0] or row[1]>=self.MAX_TRIES):continue
                if row and (now-datetime.fromisoformat(row[2])).total_seconds()<self.RETRY_SECONDS:continue
                out.append((kind,day))
        return out

    def run(self,kind,day,test=False):
        """Build and send one report; returns an error message or None."""
        cfg=settings()
        if not configured(cfg):return '送信先またはSMTPサーバーが設定されていません'
        with self.lock:
            try:
                start,end=period(kind,datetime.fromisoformat(day).date())
                document,text=build(self.store,day,cfg['site'],kind)
                subject=('【テスト】' if test else '')+f'CHUCK アクセス解析 {KINDS[kind]} {label(kind,start,end)}'
                self.sender(cfg,subject,text,document,f'chuck-analytics-{kind}-{end.isoformat()}.pdf')
                error=None
            except Exception as e:
                print('analytics report:',type(e).__name__,e,flush=True)
                error=f'{KINDS[kind]}を送信できませんでした（{type(e).__name__}）'
            if test:return error
            now=self.clock().isoformat()
            with self.connection() as c,c:
                c.execute('INSERT INTO analytics_mail VALUES (?,?,?,1,?,?) ON CONFLICT (kind,day) DO UPDATE SET sent_at=excluded.sent_at,tries=tries+1,tried_at=excluded.tried_at,error=excluded.error',
                          (kind,day,None if error else now,now,error))
            return error

    def status(self):
        cfg=settings()
        with self.connection() as c:
            rows=c.execute('SELECT kind,day,sent_at,tries,error FROM analytics_mail ORDER BY tried_at DESC LIMIT 10').fetchall()
        return dict(configured=configured(cfg),recipients=len(cfg['to']),hour_utc=cfg['hour'],
                    history=[dict(kind=k,day=d,sent_at=s,tries=t,error=e) for k,d,s,t,e in rows])

    def loop(self):
        while True:
            try:
                for kind,day in self.due():self.run(kind,day)
            except Exception as e:
                print('analytics report:',type(e).__name__,e,flush=True)
            time.sleep(60)
