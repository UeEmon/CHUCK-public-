from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import sqlite3
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import analytics
import analytics_report

BROWSER='Mozilla/5.0 (Macintosh) Safari/605.1.15'
MAIL={'CHUCK_REPORT_TO':'admin@example.com, not-an-address','CHUCK_SMTP_HOST':'smtp.example.com','CHUCK_SMTP_FROM':'chuck@example.com'}


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/'a.sqlite3';self.connect=lambda:sqlite3.connect(self.db)
        self.now=datetime(2026,12,4,3,0,tzinfo=timezone.utc)
        self.store=analytics.Analytics(self.connect,clock=lambda:self.now)
        self.store.page('/','192.0.2.1',BROWSER,'https://www.google.com/','chuck.example','ref=pamphlet')
        self.store.calculation('/api/predict',200,2.0);self.store.add('lang','ja',user_agent=BROWSER)
        self.sent=[]
        self.reports=analytics_report.Reports(self.store,self.connect,clock=lambda:self.now,sender=lambda *a:self.sent.append(a))

    def test_pdf_is_a_valid_document_with_the_day(self):
        document,text=analytics_report.build(self.store,'2026-12-04','chuck.example')
        self.assertTrue(document.startswith(b'%PDF-1.4'));self.assertTrue(document.rstrip().endswith(b'%%EOF'))
        # The cross reference table points at every object.
        xref=int(document.rsplit(b'startxref',1)[1].split()[0])
        self.assertTrue(document[xref:].startswith(b'xref'))
        for offset in document[xref:].split(b'trailer')[0].split(b'\n')[3:-1]:
            position=int(offset[:10])
            self.assertRegex(document[position:position+12],rb'^\d+ 0 obj')
        self.assertIn('ページビュー：1',text);self.assertIn('2026-12-04',text)
        self.assertIn(b'/HeiseiKakuGo-W5',document);self.assertIn(b'(google.com) Tj',document)

    def test_text_runs_and_widths(self):
        self.assertEqual(analytics_report.runs('PV 前日比 +8%'),['PV ','前日比',' +8%'])
        self.assertAlmostEqual(analytics_report.width('11',10),11.12)
        self.assertEqual(analytics_report.width('日本',10),20)

    def test_daily_send_once_and_retry(self):
        with unittest.mock.patch.dict(os.environ,MAIL):
            # At 23:59Z it is already Saturday 08:59 in Japan, so Friday's report is due.
            self.now=datetime(2026,12,4,23,59,tzinfo=timezone.utc);self.assertEqual(self.reports.due(),[('daily','2026-12-04')])
            self.now=datetime(2026,12,5,0,0,30,tzinfo=timezone.utc)
            self.assertEqual(self.reports.due(),[('daily','2026-12-04')])
            self.assertIsNone(self.reports.run('daily','2026-12-04'))
            cfg,subject,text,document,filename=self.sent[0]
            self.assertEqual((cfg['to'],subject,filename),(['admin@example.com'],'CHUCK アクセス解析 日報 2026-12-04','chuck-analytics-daily-2026-12-04.pdf'))
            self.assertEqual(self.reports.due(),[])
            # A failure is retried after 30 minutes, at most 5 times.
            self.reports.sender=lambda *a:(_ for _ in ()).throw(OSError('down'))
            self.now=datetime(2026,12,5,15,0,tzinfo=timezone.utc) # Sunday 00:00 JST: Saturday's daily and the week's report
            self.assertEqual(self.reports.due(),[('daily','2026-12-05'),('weekly','2026-12-05')])
            self.assertIn('OSError',self.reports.run('daily','2026-12-05'))
            self.assertEqual(self.reports.due(),[('weekly','2026-12-05')])
            self.now=datetime(2026,12,5,15,31,tzinfo=timezone.utc);self.assertEqual(self.reports.due()[0],('daily','2026-12-05'))
            history=self.reports.status()['history']
            self.assertEqual([(h['kind'],h['day'],bool(h['sent_at']),h['tries']) for h in history],[('daily','2026-12-05',False,1),('daily','2026-12-04',True,1)])
            # A test send is not recorded.
            self.reports.sender=lambda *a:self.sent.append(a)
            self.assertIsNone(self.reports.run('weekly','2026-12-05',test=True))
            self.assertEqual(self.sent[-1][1],'【テスト】CHUCK アクセス解析 週報 2026-11-29〜2026-12-05')
            self.assertEqual(len(self.reports.status()['history']),2)

    def test_weekly_on_sundays_and_monthly_on_the_first(self):
        day=lambda s:datetime.fromisoformat(s).date()
        self.assertEqual(analytics_report.due_kinds(day('2026-12-06')),['daily','weekly']) # Sunday
        self.assertEqual(analytics_report.due_kinds(day('2026-12-07')),['daily'])
        self.assertEqual(analytics_report.due_kinds(day('2027-01-01')),['daily','monthly'])
        self.assertEqual(analytics_report.due_kinds(day('2026-11-01')),['daily','weekly','monthly']) # a Sunday and the 1st
        self.assertEqual(analytics_report.latest('weekly',day('2026-12-10')).isoformat(),'2026-12-05')
        self.assertEqual(analytics_report.latest('monthly',day('2026-12-10')).isoformat(),'2026-11-30')
        self.assertEqual(analytics_report.period('monthly',day('2024-02-10')),(day('2024-02-01'),day('2024-02-29')))
        self.assertEqual(analytics_report.before('monthly',day('2026-03-01'),day('2026-03-31')),(day('2026-02-01'),day('2026-02-28')))
        self.assertEqual(analytics_report.before('weekly',day('2026-11-29'),day('2026-12-05')),(day('2026-11-22'),day('2026-11-28')))
        self.assertEqual(self.reports.end('monthly','2026-11-15').isoformat(),'2026-11-30')
        self.assertIsNone(self.reports.end('yearly'));self.assertIsNone(self.reports.end('daily','12/01'))

    def test_weekly_and_monthly_reports_have_a_trend_analysis(self):
        # A rising week: more page views each day, a new referring site and a feature used more.
        for i,count in enumerate((1,2,3,5,8,9,12)):
            self.now=datetime(2026,11,28,15,tzinfo=timezone.utc)+timedelta(days=i)
            for j in range(count):self.store.page('/',f'192.0.2.{j}',BROWSER,'https://x.com/' if i>3 else '','chuck.example','')
            self.store.add('feature','mesh',user_agent=BROWSER)
        self.now=datetime(2026,11,22,3,tzinfo=timezone.utc)
        self.store.page('/','192.0.2.9',BROWSER,'','chuck.example','')
        document,text=analytics_report.build(self.store,'2026-12-05','chuck.example','weekly')
        self.assertTrue(document.startswith(b'%PDF-1.4'))
        self.assertIn('週報 2026-11-29〜2026-12-05',text);self.assertIn('傾向の分析',text)
        self.assertIn('ページビュー：41（前週比 +4000%）',text)
        self.assertIn('リンク元のサイトで増えたもの：x.com +29（0→29）',text)
        self.assertIn('新しく現れたリンク元のサイト：x.com',text)
        self.assertIn('最も多かった日は 2026-12-05（土）の 12',text)
        document,text=analytics_report.build(self.store,'2026-12-31','chuck.example','monthly')
        self.assertIn('月報 2026年12月',text);self.assertIn('直近12か月のページビュー',text)
        self.assertEqual(analytics_report.slope([1,2,3,4]),0.4);self.assertEqual(analytics_report.slope([5,5,5]),0.0)

    def test_old_daily_history_is_kept(self):
        with self.connect() as c:
            c.execute('CREATE TABLE analytics_reports (day TEXT PRIMARY KEY, sent_at TEXT, tries INTEGER NOT NULL, tried_at TEXT NOT NULL, error TEXT)')
            c.execute("INSERT INTO analytics_reports VALUES ('2026-12-03','2026-12-04T00:00:01+00:00',1,'2026-12-04T00:00:01+00:00',NULL)")
        self.assertEqual(self.reports.status()['history'][0],dict(kind='daily',day='2026-12-03',sent_at='2026-12-04T00:00:01+00:00',tries=1,error=None))

    def test_not_sent_without_settings_or_before_the_hour(self):
        with unittest.mock.patch.dict(os.environ,{},clear=True):
            self.assertEqual(self.reports.due(),[]);self.assertFalse(self.reports.status()['configured'])
            self.assertTrue(self.reports.run('daily','2026-12-04'))
        with unittest.mock.patch.dict(os.environ,dict(MAIL,CHUCK_REPORT_HOUR_UTC='6')):
            self.now=datetime(2026,12,5,5,59,tzinfo=timezone.utc);self.assertEqual(self.reports.due(),[])
            self.now=datetime(2026,12,5,6,0,tzinfo=timezone.utc);self.assertEqual(self.reports.due(),[('daily','2026-12-04')])

    def test_mail_message(self):
        sent=[]
        class SMTP:
            def __init__(self,*a,**k):pass
            def __enter__(self):return self
            def __exit__(self,*a):return False
            def starttls(self,context):sent.append('starttls')
            def login(self,user,password):sent.append(('login',user))
            def send_message(self,message):sent.append(message)
        with unittest.mock.patch.dict(os.environ,dict(MAIL,CHUCK_SMTP_USER='u',CHUCK_SMTP_PASSWORD='p')),unittest.mock.patch('smtplib.SMTP',SMTP):
            analytics_report.send(analytics_report.settings(),'件名','本文',b'%PDF-1.4','r.pdf')
        self.assertEqual(sent[:2],['starttls',('login','u')])
        message=sent[2]
        self.assertEqual((message['To'],message['Subject']),('admin@example.com','件名'))
        attachment=next(message.iter_attachments())
        self.assertEqual((attachment.get_content_type(),attachment.get_filename()),('application/pdf','r.pdf'))


if __name__=='__main__':unittest.main()
