import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import feedback

ENV={'CHUCK_FEEDBACK_REPO':'UeEmon/CHUCK-public-dev','CHUCK_FEEDBACK_GITHUB_TOKEN':'github_pat_test','CHUCK_FEEDBACK_DAILY_MAX':'30'}


class Clock:
    def __init__(self):self.now=1_800_000_000.0
    def __call__(self):return self.now


def report(**kw):
    return dict(dict(kind='bug',title='Map does not load',description='The coverage map stays blank after calculating.'),**kw)


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.env=unittest.mock.patch.dict(os.environ,ENV);self.env.start()
        self.posted=[];self.clock=Clock()
        self.feedback=feedback.Feedback(post=lambda repo,token,payload:(self.posted.append((repo,token,payload)),{'number':len(self.posted)})[1],clock=self.clock)

    def tearDown(self):self.env.stop()

    def ready_token(self):
        token=self.feedback.form_token();self.clock.now+=feedback.MIN_SECONDS;return token

    def test_files_an_issue_with_kind_label(self):
        result=self.feedback.submit(dict(report(steps='Open coverage, press calculate. ping @octocat',expected='A map',language='fr',tab='coverage',include_browser=True),token=self.ready_token()),'Mozilla/5.0 `x`')
        self.assertEqual(result,{'number':1})
        repo,token,payload=self.posted[0]
        self.assertEqual((repo,token),('UeEmon/CHUCK-public-dev','github_pat_test'))
        self.assertEqual(payload['labels'],['bug','from-app'])
        self.assertEqual(payload['title'],'Map does not load')
        for text in ('**UI language:** fr','**Tab:** coverage','### Steps to reproduce','### Expected behaviour','### Browser',"Mozilla/5.0 'x'"):self.assertIn(text,payload['body'])
        self.assertNotIn('@octocat',payload['body'])
        result=self.feedback.submit(dict(report(kind='enhancement',title='Add a dark map',steps='ignored',expected='Night watch'),token=self.ready_token()),'Mozilla/5.0')
        payload=self.posted[1][2]
        self.assertEqual(payload['labels'],['enhancement','from-app'])
        self.assertNotIn('Steps to reproduce',payload['body']);self.assertIn('### Why it would help',payload['body'])
        self.assertNotIn('### Browser',payload['body'])

    def test_rejects_bad_tokens_and_fields(self):
        token=self.feedback.form_token()
        with self.assertRaisesRegex(feedback.FeedbackError,'短すぎます'):self.feedback.submit(dict(report(),token=token))
        self.clock.now+=feedback.MAX_AGE+1
        with self.assertRaisesRegex(feedback.FeedbackError,'有効期限'):self.feedback.submit(dict(report(),token=token))
        for bad in (None,'','123.abc',feedback.Feedback().form_token()):
            with self.assertRaises(feedback.FeedbackError):self.feedback.submit(dict(report(),token=bad))
        token=self.ready_token()
        for fields in (dict(kind='question'),dict(title='abc'),dict(description='short'),dict(title=['x'*10]),dict(steps='x'*2001),
                       dict(description='see https://a.example https://b.example https://c.example www.d.example')):
            with self.assertRaises(feedback.FeedbackError,msg=fields):self.feedback.submit(dict(report(**fields),token=token))
        self.assertEqual(self.posted,[])

    def test_honeypot_duplicates_and_daily_cap(self):
        self.assertEqual(self.feedback.submit(dict(report(),website='http://spam.example',token=self.ready_token())),{'number':None})
        self.assertEqual(self.posted,[])
        self.feedback.submit(dict(report(),token=self.ready_token()))
        with self.assertRaisesRegex(feedback.FeedbackError,'同じ内容'):self.feedback.submit(dict(report(title='MAP DOES NOT LOAD'),token=self.ready_token()))
        self.clock.now+=feedback.DUPLICATE_SECONDS
        self.feedback.submit(dict(report(),token=self.ready_token()))
        with unittest.mock.patch.dict(os.environ,{'CHUCK_FEEDBACK_DAILY_MAX':'1'}):
            with self.assertRaisesRegex(feedback.DeliveryError,'上限'):self.feedback.submit(dict(report(title='Another problem'),token=self.ready_token()))

    def test_failed_delivery_can_be_retried(self):
        def fail(*_):raise feedback.DeliveryError('GitHubに送れませんでした。時間をおいて送ってください')
        self.feedback.post=fail
        with self.assertRaises(feedback.DeliveryError):self.feedback.submit(dict(report(),token=self.ready_token()))
        self.feedback.post=lambda *_:{'number':7}
        self.assertEqual(self.feedback.submit(dict(report(),token=self.ready_token())),{'number':7})

    def test_disabled_without_repo_or_token(self):
        for env in ({'CHUCK_FEEDBACK_REPO':''},{'CHUCK_FEEDBACK_GITHUB_TOKEN':''},{'CHUCK_FEEDBACK_REPO':'not a repo'}):
            with unittest.mock.patch.dict(os.environ,env):
                self.assertFalse(self.feedback.enabled())
                with self.assertRaises(feedback.DeliveryError):self.feedback.submit(dict(report(),token=self.ready_token()))

    def test_github_request(self):
        sent=[]
        class Response:
            def __init__(self,body):self.body=body
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def read(self,*_):return json.dumps(self.body).encode()
        def urlopen(req,timeout):
            sent.append((req.full_url,dict(req.header_items()),json.loads(req.data)))
            if len(sent)==1:raise urllib.error.HTTPError(req.full_url,422,'Validation Failed',{},None)
            return Response({'number':42})
        with unittest.mock.patch.object(urllib.request,'urlopen',urlopen):
            self.assertEqual(feedback.github_post('o/r','tok',dict(title='t',body='b',labels=['bug'])),{'number':42})
        self.assertEqual(sent[0][0],'https://api.github.com/repos/o/r/issues')
        self.assertEqual(sent[0][1]['Authorization'],'Bearer tok')
        self.assertEqual(sent[1][2],dict(title='t',body='b'))
        def down(req,timeout):raise urllib.error.URLError('offline')
        with unittest.mock.patch.object(urllib.request,'urlopen',down),self.assertRaises(feedback.DeliveryError):feedback.github_post('o/r','tok',dict(title='t',body='b'))


class FeedbackEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.env=unittest.mock.patch.dict(os.environ,dict(ENV,DATA_DIR=cls.tmp.name,CHUCK_ADMIN_SECRET='s'*40));cls.env.start()
        for module in ('server','public_server'):sys.modules.pop(module,None)
        import server, public_server
        server.DB=Path(cls.tmp.name)/'feedback.sqlite3'
        cls.public=public_server
        cls.clock=Clock();cls.posted=[]
        public_server.FEEDBACK=feedback.Feedback(post=lambda repo,token,payload:(cls.posted.append(payload),{'number':len(cls.posted)})[1],clock=cls.clock)
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),public_server.PublicHandler)
        threading.Thread(target=cls.http.serve_forever,daemon=True).start()
        cls.url=f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.tmp.cleanup();cls.env.stop()

    def request(self,path,data=None,origin=None,client='198.51.100.7'):
        headers={'Content-Type':'application/json','Origin':origin or self.url,'X-Forwarded-For':client,'User-Agent':'Mozilla/5.0 Test'}
        req=urllib.request.Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
        try:
            with urllib.request.urlopen(req) as r:return r.status,json.loads(r.read() or b'null')
        except urllib.error.HTTPError as e:return e.code,json.loads(e.read() or b'null')

    def token(self):
        status,body=self.request('/api/feedback/form');self.assertEqual(status,200);self.assertTrue(body['enabled'])
        self.clock.now+=feedback.MIN_SECONDS;return body['token']

    def test_config_page_and_submission(self):
        self.assertTrue(self.request('/api/public-config')[1]['feedback'])
        with urllib.request.urlopen(self.url+'/feedback.html') as r:self.assertIn('feedback-form',r.read().decode())
        status,body=self.request('/api/feedback',dict(report(title='Endpoint report'),token=self.token(),include_browser=True))
        self.assertEqual((status,body),(201,{'number':len(self.posted)}))
        self.assertIn('Mozilla/5.0 Test',self.posted[-1]['body'])
        # Same origin only, and the token comes from the server.
        self.assertEqual(self.request('/api/feedback',dict(report(title='Cross origin'),token=self.token()),origin='https://evil.example')[0],403)
        self.assertEqual(self.request('/api/feedback',dict(report(title='No token here')))[0],400)

    def test_per_client_limit(self):
        client='203.0.113.9'
        for i in range(3):self.assertEqual(self.request('/api/feedback',dict(report(title=f'Limit report {i}'),token=self.token()),client=client)[0],201)
        status,body=self.request('/api/feedback',dict(report(title='Limit report 4'),token=self.token()),client=client)
        self.assertEqual(status,429);self.assertIn('上限',body['error'])
        # Malformed reports do not use up the limit.
        self.assertEqual(self.request('/api/feedback',dict(report(title='x'),token=self.token()),client='203.0.113.10')[0],400)

    def test_disabled(self):
        with unittest.mock.patch.dict(os.environ,{'CHUCK_FEEDBACK_GITHUB_TOKEN':''}):
            self.assertFalse(self.request('/api/public-config')[1]['feedback'])
            self.assertEqual(self.request('/api/feedback/form')[1],{'enabled':False,'token':None})
            self.assertEqual(self.request('/api/feedback',dict(report(),token='1.x'))[0],503)


if __name__=='__main__':unittest.main()
