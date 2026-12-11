from datetime import datetime, timezone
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
            self.now=datetime(2026,12,4,23,59,tzinfo=timezone.utc);self.assertEqual(self.reports.due(),'2026-12-04')
            self.now=datetime(2026,12,5,0,0,30,tzinfo=timezone.utc)
            self.assertEqual(self.reports.due(),'2026-12-04')
            self.assertIsNone(self.reports.run('2026-12-04'))
            cfg,subject,text,document,filename=self.sent[0]
            self.assertEqual((cfg['to'],subject,filename),(['admin@example.com'],'CHUCK アクセス解析 日報 2026-12-04','chuck-analytics-2026-12-04.pdf'))
            self.assertIsNone(self.reports.due())
            # A failure is retried after 30 minutes, at most 5 times.
            self.reports.sender=lambda *a:(_ for _ in ()).throw(OSError('down'))
            self.now=datetime(2026,12,6,0,0,tzinfo=timezone.utc)
            self.assertIn('OSError',self.reports.run(self.reports.due()))
            self.assertIsNone(self.reports.due())
            self.now=datetime(2026,12,6,0,31,tzinfo=timezone.utc);self.assertEqual(self.reports.due(),'2026-12-05')
            history=self.reports.status()['history']
            self.assertEqual([(h['day'],bool(h['sent_at']),h['tries']) for h in history],[('2026-12-05',False,1),('2026-12-04',True,1)])
            # A test send is not recorded.
            self.reports.sender=lambda *a:self.sent.append(a)
            self.assertIsNone(self.reports.run('2026-12-05',test=True))
            self.assertTrue(self.sent[-1][1].startswith('【テスト】'))
            self.assertEqual(self.reports.status()['history'][0]['tries'],1)

    def test_not_sent_without_settings_or_before_the_hour(self):
        with unittest.mock.patch.dict(os.environ,{},clear=True):
            self.assertIsNone(self.reports.due());self.assertFalse(self.reports.status()['configured'])
            self.assertTrue(self.reports.run('2026-12-04'))
        with unittest.mock.patch.dict(os.environ,dict(MAIL,CHUCK_REPORT_HOUR_UTC='6')):
            self.now=datetime(2026,12,5,5,59,tzinfo=timezone.utc);self.assertIsNone(self.reports.due())
            self.now=datetime(2026,12,5,6,0,tzinfo=timezone.utc);self.assertEqual(self.reports.due(),'2026-12-04')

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
