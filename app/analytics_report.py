"""Daily access analytics report: a one-day summary as PDF, mailed every day (public version only).

At CHUCK_REPORT_HOUR_UTC (default 0, i.e. 00:00Z = 09:00 JST) the report for the
previous JST day is made from the same daily counts as the admin page and sent
by SMTP to CHUCK_REPORT_TO. Nothing else leaves the server: the PDF holds only
counts, as the admin page does. A day is sent once; a failure is retried every
30 minutes up to 5 times. The last results are kept in the analytics_reports
table and shown on the admin page.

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
          'location-presets':'地点プリセット','antenna-presets':'アンテナプリセット','history':'計算履歴'}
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


def share(n,total):
    return f'{100*n/total:.1f}%' if total else '—'


def change(now,was):
    if not was:return '前日：0' if now else '—'
    return f'前日比 {"+" if now>=was else ""}{round(100*(now-was)/was)}%'


def top(data,limit,label=None):
    rows=sorted((data or {}).items(),key=lambda kv:-kv[1])
    total=sum(n for _,n in rows)
    return [[(label or {}).get(k,k),n,share(n,total)] for k,n in rows[:limit]],total


def build(store,day,site=''):
    """The report for one JST day (YYYY-MM-DD) as PDF bytes, and a short text summary for the mail body."""
    one=prepare(store.report(1,day));week=prepare(store.report(7,day));month=store.report(30,day)
    s=one['summary'];p=one['previous']
    title=f'CHUCK アクセス解析 日報 {day}'
    made=datetime.now(timezone.utc).astimezone(analytics.JST).strftime('%Y-%m-%d %H:%M JST')

    def header(page,number):
        page.rect(0,0,A4[0],6,ACCENT)
        page.text(MARGIN,MARGIN+4,title,15)
        page.text(A4[0]-MARGIN,MARGIN+4,f'{site}  作成：{made}  {number}ページ'.strip(),7,MUTED,'right')

    doc=Layout(header)
    doc.note(f'集計日：{day}（日本時間の0時〜24時）。公開サイトの利用状況で、管理サイトからのアクセスは含みません。'
             '外部の解析サービスやCookieは使わず、日ごとの件数だけから作っています。')
    doc.y+=4
    # Summary tiles for the day, compared with the day before.
    tiles=[('ページビュー','page_views'),('ユニーク訪問者','visitors'),('計算の実行回数','api_calls'),('上限で拒否','api_limited'),('計算の失敗','api_failed'),('ボット等（除外）','bots')]
    w=(A4[0]-2*MARGIN-5*8)/6;doc.need(62)
    for i,(label,key) in enumerate(tiles):
        x=MARGIN+i*(w+8)
        doc.page.rect(x,doc.y,w,54,(0.95,0.97,0.98));doc.page.rect(x,doc.y,2,54,ACCENT)
        doc.page.text(x+8,doc.y+12,label,7,MUTED);doc.page.text(x+8,doc.y+32,num(s[key]),16)
        doc.page.text(x+8,doc.y+46,change(s[key],p[key]),6.5,MUTED)
    doc.y+=64

    # 30 days: page views (bars) and unique visitors (dots).
    doc.heading('直近30日の推移')
    days=month['days'];h=120;doc.need(h+30)
    left=MARGIN+28;plot_w=A4[0]-MARGIN-left;top_y=doc.y;peak=max([1]+[max(d['page_views'],d['visitors']) for d in days])
    y=lambda v:top_y+h-h*v/peak
    for v in (0,peak/2,peak):
        doc.page.line(left,y(v),A4[0]-MARGIN,y(v));doc.page.text(left-4,y(v)+3,num(round(v)),6.5,MUTED,'right')
    step=plot_w/len(days)
    for i,d in enumerate(days):
        x=left+i*step
        if d['page_views']:doc.page.rect(x+step*.18,y(d['page_views']),step*.64,top_y+h-y(d['page_views']),ACCENT)
        doc.page.circle(x+step/2,y(d['visitors']),1.8,RX)
        if i%5==0 or i==len(days)-1:doc.page.text(x+step/2,top_y+h+10,d['day'][5:],6.5,MUTED,'center')
    doc.y=top_y+h+16
    doc.page.rect(MARGIN,doc.y,8,6,ACCENT);doc.page.text(MARGIN+11,doc.y+6,'ページビュー',7,MUTED)
    doc.page.circle(MARGIN+78,doc.y+3,2.5,RX);doc.page.text(MARGIN+84,doc.y+6,'ユニーク訪問者',7,MUTED);doc.y+=16

    def both(title_text,header,key,label=None,limit=8,first=260):
        """One table with the day and the last 7 days side by side."""
        doc.heading(title_text)
        d=one.get(key) or {};w7=week.get(key) or {}
        keys=sorted(set(d)|set(w7),key=lambda k:(-w7.get(k,0),-d.get(k,0)))[:limit]
        t1=sum(d.values());t7=sum(w7.values())
        rows=[[(label(k) if callable(label) else (label or {}).get(k,k)),d.get(k,0),share(d.get(k,0),t1),w7.get(k,0),share(w7.get(k,0),t7)] for k in keys]
        rest=(A4[0]-2*MARGIN-first)/4
        doc.table([header,f'{day[5:]}','割合','7日間','割合'],rows,[first,rest,rest,rest,rest])

    both('アクセスの経路','流入経路','sources_grouped')
    both('リンク元のサイト','サイト','sources_sites')
    both('キャンペーン','キャンペーン名','campaigns',limit=6)
    both('機能別の利用（開いた回数）','機能','features',FEATURES,limit=13)
    # Calculations of the day with their outcome.
    doc.heading('計算の利用回数')
    rows=[]
    for k in sorted(set(one['api'])|set(one['limited']),key=lambda k:-one['api'].get(k,0)):
        done=one['api'].get(k,0)-one['failed'].get(k,0)-one['busy'].get(k,0)
        avg=one['api_ms'].get(k);avg='—' if not done or avg is None else (f'{avg/done:.0f} ms' if avg/done<1000 else f'{avg/done/1000:.1f} s')
        rows.append([API.get(k,k),one['api'].get(k,0),one['limited'].get(k,0),one['failed'].get(k,0),one['busy'].get(k,0),avg])
    rest=(A4[0]-2*MARGIN-200)/5
    doc.table(['計算の種類','実行回数','上限で拒否','失敗','混雑','平均時間'],rows,[200]+[rest]*5)
    both('ページ別の表示回数','ページ','pages',PAGES)
    both('国・地域別の訪問者','国・地域','countries',lambda k:'不明' if k=='--' else k)
    both('表示言語','表示言語','languages')
    both('言語の切り替え','切り替え前→切り替え後','switches',lambda k:k.replace('>',' → '))
    both('端末','端末','devices',DEVICES)
    both('ブラウザ','ブラウザ','browsers',lambda k:'その他' if k=='other' else k)
    both('OS','OS','systems',lambda k:'その他' if k=='other' else k)
    both('新規と再訪','区分','returns',RETURNS)

    # Weekday by hour over the last 7 days.
    doc.heading('曜日・時間帯（直近7日間のページビュー）')
    hours=week['page_hours'];peak=max([1]+list(hours.values()));cell=(A4[0]-2*MARGIN-24)/24;doc.need(8*13+10)
    for hour in range(24):doc.page.text(MARGIN+24+hour*cell+cell/2,doc.y+8,str(hour),6,MUTED,'center')
    doc.y+=11
    for wd in range(7):
        doc.page.text(MARGIN+8,doc.y+8,WEEKDAYS[wd],7,MUTED,'center')
        for hour in range(24):
            n=hours.get(f'{wd}-{hour:02d}',0);f=n/peak
            rgb=tuple(a+(b-a)*(0.15+0.85*f) for a,b in zip((0.93,0.95,0.96),ACCENT)) if n else (0.96,0.97,0.98)
            doc.page.rect(MARGIN+24+hour*cell+0.5,doc.y,cell-1,11,rgb)
            if n:doc.page.text(MARGIN+24+hour*cell+cell/2,doc.y+8,num(n),5.5,INK,'center')
        doc.y+=12.5
    doc.y+=6
    doc.note('経路はリンク元のドメイン名だけ、端末・ブラウザ・OSはUser-Agentの大まかな分類だけを保存しています。'
             '国・地域はDB-IPのIP to Country Lite（CC BY 4.0）で判定しています。IP Geolocation by DB-IP（https://db-ip.com）。')
    body=[title,'',
          f'ページビュー：{num(s["page_views"])}（{change(s["page_views"],p["page_views"])}）',
          f'ユニーク訪問者：{num(s["visitors"])}（{change(s["visitors"],p["visitors"])}）',
          f'計算の実行回数：{num(s["api_calls"])}（上限で拒否 {num(s["api_limited"])}、失敗 {num(s["api_failed"])}）',
          '','詳しくは添付のPDFを、最新の数値は管理サイトのアクセス解析を見てください。']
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
    """Builds and mails the daily report once per JST day, and remembers what was sent."""
    RETRY_SECONDS=1800
    MAX_TRIES=5

    def __init__(self,store,connection,clock=lambda:datetime.now(timezone.utc),sender=send):
        self.store,self.connect,self.clock,self.sender=store,connection,clock,sender
        self.lock=threading.Lock()

    def connection(self):
        c=self.connect()
        with c:c.execute('CREATE TABLE IF NOT EXISTS analytics_reports (day TEXT PRIMARY KEY, sent_at TEXT, tries INTEGER NOT NULL, tried_at TEXT NOT NULL, error TEXT)')
        return closing(c)

    def pdf(self,day):
        cfg=settings()
        return build(self.store,day,cfg['site'])

    def due(self):
        """The JST day whose report should go out now, or None."""
        cfg=settings();now=self.clock()
        if not configured(cfg) or now.hour<cfg['hour']:return None
        # At 00:00Z the JST day that has just ended is yesterday in JST.
        day=(now.astimezone(analytics.JST).date()-timedelta(days=1)).isoformat()
        with self.connection() as c:row=c.execute('SELECT sent_at,tries,tried_at FROM analytics_reports WHERE day=?',(day,)).fetchone()
        if row and (row[0] or row[1]>=self.MAX_TRIES):return None
        if row and (now-datetime.fromisoformat(row[2])).total_seconds()<self.RETRY_SECONDS:return None
        return day

    def run(self,day,test=False):
        """Build and send the report of one day; returns an error message or None."""
        cfg=settings()
        if not configured(cfg):return '送信先またはSMTPサーバーが設定されていません'
        with self.lock:
            try:
                document,text=build(self.store,day,cfg['site'])
                subject=f'{"【テスト】" if test else ""}CHUCK アクセス解析 日報 {day}'
                self.sender(cfg,subject,text,document,f'chuck-analytics-{day}.pdf')
                error=None
            except Exception as e:
                print('analytics report:',type(e).__name__,e,flush=True)
                error='日報を送信できませんでした（'+type(e).__name__+'）'
            if test:return error
            now=self.clock().isoformat()
            with self.connection() as c,c:
                c.execute('INSERT INTO analytics_reports VALUES (?,?,1,?,?) ON CONFLICT (day) DO UPDATE SET sent_at=excluded.sent_at,tries=tries+1,tried_at=excluded.tried_at,error=excluded.error',
                          (day,None if error else now,now,error))
            return error

    def status(self):
        cfg=settings()
        with self.connection() as c:
            rows=c.execute('SELECT day,sent_at,tries,error FROM analytics_reports ORDER BY day DESC LIMIT 7').fetchall()
        return dict(configured=configured(cfg),recipients=len(cfg['to']),hour_utc=cfg['hour'],
                    history=[dict(day=d,sent_at=s,tries=t,error=e) for d,s,t,e in rows])

    def loop(self):
        while True:
            try:
                day=self.due()
                if day:self.run(day)
            except Exception as e:
                print('analytics report:',type(e).__name__,e,flush=True)
            time.sleep(60)
