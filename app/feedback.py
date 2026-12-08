"""Bug reports and feature requests from the public site, filed as GitHub Issues.

Visitors fill in /feedback.html; the server files the issue with a token that
only it holds (CHUCK_FEEDBACK_GITHUB_TOKEN), so no GitHub account is needed and
the token never reaches the browser. Spam is kept down by a signed form token
that must be a few seconds old, a hidden honeypot field, a per-client limit
(public_server.py), a daily cap, a link limit and duplicate detection.
Reporters get the issue number as a reference; nothing about them is stored.
"""
from collections import deque
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request

KINDS={'bug':'Bug report','enhancement':'Feature request'}
SOURCE_LABEL='from-app'
TITLE_RANGE=(5,120)
DESCRIPTION_RANGE=(10,5000)
DETAIL_MAX=2000
MAX_LINKS=3
# A form sent sooner than this after loading is most likely a bot; a form older than this must be reloaded.
MIN_SECONDS=4
MAX_AGE=6*3600
DUPLICATE_SECONDS=24*3600
REPO=re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}')
CONTROL=re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
LINK=re.compile(r'https?://|www\.',re.I)
TAB=re.compile(r'[a-z0-9-]{1,40}')
LANGUAGES=('ja','en','fr','es','it','pt','de','ko')
API='https://api.github.com'


class FeedbackError(ValueError):pass


class DeliveryError(Exception):pass


def configured_repo():
    value=os.environ.get('CHUCK_FEEDBACK_REPO','').strip()
    return value if REPO.fullmatch(value) else ''


def configured_token():
    return os.environ.get('CHUCK_FEEDBACK_GITHUB_TOKEN','').strip()


def daily_max():
    try:return max(0,int(os.environ.get('CHUCK_FEEDBACK_DAILY_MAX','30')))
    except ValueError:return 30


def clean(value,low,high,message):
    if value is None:value=''
    if not isinstance(value,str):raise FeedbackError(message)
    text=CONTROL.sub('',value.replace('\r\n','\n').replace('\r','\n')).strip()
    if not low<=len(text)<=high:raise FeedbackError(message)
    return text


def quiet_mentions(text):
    # Reports must not notify GitHub users or teams.
    return re.sub(r'@(?=[A-Za-z0-9])','@​',text)


def github_post(repo,token,payload):
    """Creates the issue and returns GitHub's JSON. Raises DeliveryError on any failure."""
    def send(body):
        req=urllib.request.Request(f'{API}/repos/{repo}/issues',data=json.dumps(body).encode(),method='POST',
                                   headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json',
                                            'X-GitHub-Api-Version':'2022-11-28','User-Agent':'CHUCK-feedback','Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as r:return json.load(r)
    try:
        try:return send(payload)
        except urllib.error.HTTPError as e:
            # Labels the token may not create are dropped rather than losing the report.
            if e.code!=422 or not payload.get('labels'):raise
            return send({k:v for k,v in payload.items() if k!='labels'})
    except (urllib.error.URLError,OSError,ValueError) as e:
        print('feedback:',type(e).__name__,getattr(e,'code',''),e,flush=True)
        raise DeliveryError('GitHubに送れませんでした。時間をおいて送ってください') from None


class Feedback:
    def __init__(self,post=github_post,clock=time.time):
        self.post,self.clock=post,clock
        self.key=secrets.token_bytes(32)
        self.lock=threading.Lock()
        self.recent={}
        self.sent=deque()

    def enabled(self):
        return bool(configured_repo() and configured_token())

    def form_token(self):
        stamp=str(int(self.clock()))
        return stamp+'.'+hmac.new(self.key,stamp.encode(),hashlib.sha256).hexdigest()

    def check_token(self,token):
        stamp,_,mac=(token if isinstance(token,str) else '').partition('.')
        expected=hmac.new(self.key,stamp.encode(),hashlib.sha256).hexdigest()
        if not stamp.isdigit() or not hmac.compare_digest(mac.encode(),expected.encode()):
            raise FeedbackError('フォームの有効期限が切れました。ページを読み込み直してください')
        age=self.clock()-int(stamp)
        if age<MIN_SECONDS:raise FeedbackError('入力から送信までが短すぎます。内容を確認してからもう一度送ってください')
        if age>MAX_AGE:raise FeedbackError('フォームの有効期限が切れました。ページを読み込み直してください')

    def parse(self,data):
        if not isinstance(data,dict):raise FeedbackError('送信内容が不正です')
        kind=data.get('kind')
        if kind not in KINDS:raise FeedbackError('種類を選んでください')
        report=dict(kind=kind,
                    title=clean(data.get('title'),*TITLE_RANGE,f'件名は{TITLE_RANGE[0]}〜{TITLE_RANGE[1]}文字で入力してください'),
                    description=clean(data.get('description'),*DESCRIPTION_RANGE,f'内容は{DESCRIPTION_RANGE[0]}〜{DESCRIPTION_RANGE[1]}文字で入力してください'),
                    steps=clean(data.get('steps'),0,DETAIL_MAX,f'補足の欄は{DETAIL_MAX}文字までです') if kind=='bug' else '',
                    expected=clean(data.get('expected'),0,DETAIL_MAX,f'補足の欄は{DETAIL_MAX}文字までです'),
                    language=data.get('language') if data.get('language') in LANGUAGES else '',
                    tab=data.get('tab') if isinstance(data.get('tab'),str) and TAB.fullmatch(data['tab']) else '')
        text=' '.join(report[k] for k in ('title','description','steps','expected'))
        if len(LINK.findall(text))>MAX_LINKS:raise FeedbackError(f'URLは{MAX_LINKS}件までにしてください')
        return report

    def issue(self,report,user_agent=''):
        lines=['<!-- Sent from the CHUCK feedback form -->',f'**Type:** {KINDS[report["kind"]]}']
        if report['language']:lines.append(f'**UI language:** {report["language"]}')
        if report['tab']:lines.append(f'**Tab:** {report["tab"]}')
        sections=[('Description',report['description']),('Steps to reproduce',report['steps']),
                  ('Expected behaviour' if report['kind']=='bug' else 'Why it would help',report['expected'])]
        for heading,text in sections:
            if text:lines+=['',f'### {heading}','',quiet_mentions(text)]
        if user_agent:lines+=['','### Browser','','`'+user_agent.replace('`',"'")[:300]+'`']
        lines+=['','---','_Sent anonymously from the in-app form. The reporter does not receive replies on GitHub._']
        return dict(title=quiet_mentions(report['title']),body='\n'.join(lines),labels=[report['kind'],SOURCE_LABEL])

    def validate(self,data):
        """Checks the form token and the fields; returns the report to file."""
        if not isinstance(data,dict):raise FeedbackError('送信内容が不正です')
        self.check_token(data.get('token'))
        report=self.parse(data)
        # The honeypot field is hidden from people; a filled one gets a normal-looking answer and nothing is filed.
        report['bot']=bool(data.get('website'))
        report['include_browser']=data.get('include_browser') is True
        return report

    def submit(self,data,user_agent=''):
        return self.file(self.validate(data),user_agent)

    def file(self,report,user_agent=''):
        """Files one validated report. Returns {'number': n} (None for a caught bot)."""
        if not self.enabled():raise DeliveryError('フォームからの送信は現在受け付けていません')
        if report['bot']:return {'number':None}
        payload=self.issue(report,user_agent if report['include_browser'] else '')
        digest=hashlib.sha256(json.dumps([report['kind'],report['title'].lower(),report['description'].lower()]).encode()).hexdigest()
        now=self.clock()
        with self.lock:
            for key in [k for k,t in self.recent.items() if t<=now-DUPLICATE_SECONDS]:del self.recent[key]
            while self.sent and self.sent[0]<=now-86400:self.sent.popleft()
            if digest in self.recent:raise FeedbackError('同じ内容がすでに送信されています')
            if len(self.sent)>=daily_max():raise DeliveryError('本日の受付件数の上限に達しました。明日以降に送ってください')
            self.recent[digest]=now;self.sent.append(now)
        try:issue=self.post(configured_repo(),configured_token(),payload)
        except DeliveryError:
            with self.lock:
                self.recent.pop(digest,None)
                if now in self.sent:self.sent.remove(now)
            raise
        return {'number':issue.get('number') if isinstance(issue,dict) else None}
