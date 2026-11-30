"""Library ownership, shared storage, imports, previews and source lifecycle integration."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPCookieProcessor
import uuid

from PIL import Image
import uvicorn

from demo.app import create_app
from demo.resources import ResourceStore
from enrollment_fixtures import enroll_matching_students
from test_quizzes import FIXTURE as QUIZ
from test_summaries import FIXTURE as SUMMARY, PAGES

TEACHER, STUDENT, PEER = 'teacher-demo-1','student-demo-1','student-demo-4'


class ResourceStorageTests(unittest.TestCase):
    def test_shared_blob_private_names_restart_and_last_owner_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);original=root/'source.txt';original.write_text('shared content',encoding='utf-8')
            store=ResourceStore(root/'resources')
            first=store.add_path('a',original,'a.txt','document','.txt','test')['resource']
            second=store.add_path('b',original,'b.txt','document','.txt','test')['resource']
            self.assertEqual(len(list(store.blobs.iterdir())),1)
            self.assertFalse(store.add_path('a',original,'again.txt','document','.txt','test')['added'])
            store.rename('a',first['id'],'我的名称')
            self.assertEqual(store.get('b',second['id'])[0]['name'],'b.txt')
            original.unlink();store=ResourceStore(root/'resources')
            self.assertEqual(store.get('a',first['id'])[1].read_text(),'shared content')
            store.delete('a',first['id']);self.assertEqual(len(list(store.blobs.iterdir())),1)
            self.assertEqual(next(iter(store.data['assets'].values()))['owners'],['b'])
            store.delete('b',second['id']);self.assertFalse(list(store.blobs.iterdir()))
            self.assertFalse(store.data['assets']);self.assertFalse(store.data['entries'])

    def test_disk_errors_rollback_upload_rename_and_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ResourceStore(Path(folder))
            with patch.object(store,'save',side_effect=OSError('disk full')):
                with self.assertRaisesRegex(Exception,'保存失败'):store.add_bytes('a',b'test','test.txt','document','.txt','test')
            self.assertEqual(store.list('a')['items'],[]);self.assertFalse(list(store.blobs.iterdir()))
            entry=store.add_bytes('a',b'persist','test.txt','document','.txt','test')['resource']
            with patch.object(store,'save',side_effect=OSError('disk full')):
                with self.assertRaises(Exception):store.rename('a',entry['id'],'changed')
                with self.assertRaises(Exception):store.delete('a',entry['id'])
            item,path,_=store.get('a',entry['id']);self.assertEqual(item['name'],'test.txt');self.assertEqual(path.read_bytes(),b'persist')

    def test_concurrent_imports_and_unreadable_index(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'input';source.write_bytes(b'concurrent')
            store=ResourceStore(root/'resources')
            with ThreadPoolExecutor(max_workers=8) as executor:
                list(executor.map(lambda n:store.add_path(str(n%2),source,'same.txt','document','.txt','test'),range(12)))
            self.assertEqual(len(store.data['entries']),2);self.assertEqual(len(store.data['assets']),1)
            store.path.write_text('broken',encoding='utf-8')
            with self.assertRaises(ValueError):ResourceStore(store.root)
            self.assertEqual(store.path.read_text(),'broken')


class ResourceHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='resources-http-');cls.root=Path(cls.temp.name)
        cls.app=create_app(cls.root/'jobs',seed_demo_history=False)
        cls.sock=socket.socket();cls.sock.bind(('127.0.0.1',0));cls.url=f'http://127.0.0.1:{cls.sock.getsockname()[1]}'
        cls.server=uvicorn.Server(uvicorn.Config(cls.app,log_level='error'))
        cls.thread=threading.Thread(target=lambda:cls.server.run(sockets=[cls.sock]),daemon=True);cls.thread.start()
        deadline=time.monotonic()+10
        while not cls.server.started:
            if time.monotonic()>deadline:raise RuntimeError('startup timeout')
            time.sleep(.02)
        cls.client=build_opener(HTTPCookieProcessor(CookieJar()));cls.token='';cls.token=cls.req('/api/config')['token']
        for name,password in [('student1','Learn123!'),('student4','Learn123!'),('student2','Learn456!'),('teacher1','Teach123!'),('teacher2','Teach456!')]:
            cls.req('/api/auth/login',{'username':name,'password':password})

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit=True;cls.thread.join(20);cls.sock.close();cls.temp.cleanup()

    @classmethod
    def req(cls,route,payload=None,account=STUDENT,method=None,filename=None,raw=False,headers=None):
        hdr={'X-Local-Token':cls.token,'X-Account-ID':account,'Content-Type':'application/json'}
        if filename:hdr['X-Filename']=quote(filename);hdr['Content-Type']='application/octet-stream'
        hdr.update(headers or {})
        data=payload if isinstance(payload,bytes) else json.dumps(payload).encode() if payload is not None else None
        with cls.client.open(Request(cls.url+route,data=data,headers=hdr,method=method),timeout=15) as response:
            return (response.read(),dict(response.headers),response.status) if raw else json.load(response)

    def error(self,status,route,payload=None,**kwargs):
        with self.assertRaises(HTTPError) as caught:self.req(route,payload,**kwargs)
        self.assertEqual(caught.exception.code,status,caught.exception.read().decode('utf-8','replace'));caught.exception.close()

    def upload(self,name='讲义.txt',data=b'example',account=STUDENT):
        return self.req('/api/my-resources/upload',data,account=account,filename=name)['resource']

    def import_(self,source,account=STUDENT,**values):
        return self.req('/api/my-resources/import',{'source':source,**values},account=account)['resource']

    def course(self):
        course=self.req('/api/courses',{'title':'资源库测试 '+uuid.uuid4().hex[:8],'course_code':uuid.uuid4().hex[:12],'major_ids':['m-soft']},account=TEACHER)
        cid=course['id'];chapter=course['chapters'][0]['id']
        self.req(f'/api/courses/{cid}/resources',{'name':'本地讲义','content':'课程资料独有内容 <script>bad()</script>','code':'print(1)'},account=TEACHER)
        self.req(f'/api/courses/{cid}/questions',{'text':'测试题干：8 / 2 的结果？','options':['甲','乙','丙','丁'],'answer':1,'explanation':'测试解析'},account=TEACHER)
        self.req(f'/api/courses/{cid}/publish',{},account=TEACHER)
        enroll_matching_students(self,cid)
        return self.req('/api/courses/'+cid,account=TEACHER)

    def job(self):
        jobs=self.app.state.jobs;job=jobs.create('资料测试.mp4','balanced',owner_id=TEACHER);jid=job['id'];folder=jobs.root/jid
        (folder/'slides').mkdir();Image.new('RGB',(80,60),'green').save(folder/'slides/slide-0001.jpg')
        (folder/'slides.pdf').write_bytes(b'%PDF-1.4 TEST '+jid.encode())
        (folder/'transcript.txt').write_text('演讲稿内容 '+jid,encoding='utf-8-sig')
        (folder/'transcript.html').write_text('<html><body>演讲稿 '+jid+'</body></html>',encoding='utf-8')
        (folder/'summary.html').write_text(SUMMARY,encoding='utf-8')
        quiz={**deepcopy(QUIZ),'id':uuid.uuid4().hex,'source_mode':'slides','source_summary':'a'*64}
        (folder/'quiz.json').write_text(json.dumps(quiz),encoding='utf-8')
        jobs.update(jid,status='completed',result={'pages':PAGES,'audio':'audio.mp3'},summary={'status':'completed','available':True,'mode':'slides'},
                    transcription={'status':'completed','available':True},quiz={'status':'completed','available':True,'generation_id':quiz['id']})
        jobs.active=None
        return jid,quiz

    def test_upload_isolation_rename_delete_and_cookie_auth(self):
        item=self.upload(data=uuid.uuid4().hex.encode());route='/api/my-resources/'+item['id']
        self.assertIn(item['id'],[row['id'] for row in self.req('/api/my-resources')['items']])
        self.assertNotIn(item['id'],[row['id'] for row in self.req('/api/my-resources',account=PEER)['items']])
        self.assertNotIn('asset_id',item);self.assertNotIn('owners',item)
        for suffix in ('','/file','/view'):self.error(404,route+suffix,account=PEER)
        self.error(404,route,{'name':'侵入'},account=PEER,method='PATCH');self.error(404,route,account=PEER,method='DELETE')
        other=build_opener()
        with self.assertRaises(HTTPError) as caught:other.open(self.url+route+'?account='+STUDENT)
        self.assertEqual(caught.exception.code,401);caught.exception.close()
        renamed=self.req(route,{'name':'重命名成功'},method='PATCH');self.assertEqual(renamed['name'],'重命名成功')
        content,headers,_=self.req(route+'/file',raw=True);self.assertIn('filename*=',headers['content-disposition'].lower())
        self.req(route,method='DELETE');self.error(404,route)

    def test_html_pdf_txt_video_preview_and_ranges_office_download(self):
        html=self.upload('网页.html',b'<html><script>fetch("/api/my-resources")</script><body>HTML</body></html>')
        content,headers,_=self.req('/api/my-resources/'+html['id']+'/view',raw=True)
        self.assertIn('sandbox;',headers['content-security-policy']);self.assertNotIn('allow-scripts',headers['content-security-policy']);self.assertTrue(headers['content-disposition'].startswith('inline'))
        txt=self.upload('中文.txt','中文 <script>bad()</script>'.encode('gb18030'))
        content,_,_=self.req('/api/my-resources/'+txt['id']+'/view',raw=True)
        self.assertIn('中文 &lt;script&gt;',content.decode());self.assertNotIn(b'<script>',content)
        pdf=self.upload('课件.pdf',b'%PDF-1.4\nplaceholder')
        _,headers,_=self.req('/api/my-resources/'+pdf['id']+'/view',raw=True);self.assertEqual(headers['content-type'],'application/pdf');self.assertTrue(headers['content-disposition'].startswith('inline'))
        video=self.upload('录屏.mp4',bytes(range(200)))
        content,_,_=self.req('/api/my-resources/'+video['id']+'/view',raw=True);self.assertIn(b'<video controls',content)
        content,headers,status=self.req('/api/my-resources/'+video['id']+'/file?preview=true',headers={'Range':'bytes=10-19'},raw=True)
        self.assertEqual(status,206);self.assertEqual(content,bytes(range(10,20)));self.assertEqual(headers['content-range'],'bytes 10-19/200')
        office=self.upload('课件.pptx',b'office test');self.assertIsNone(office['preview'])
        _,headers,_=self.req('/api/my-resources/'+office['id']+'/view',raw=True);self.assertTrue(headers['content-disposition'].startswith('attachment'))

    def test_shared_upload_across_accounts_and_no_owner_leak(self):
        content=uuid.uuid4().bytes
        a=self.upload('资源.txt',content,STUDENT);b=self.upload('另一名称.txt',content,PEER)
        store=self.app.state.resources
        with store.lock:
            ae=store.find(STUDENT,a['id']);be=store.find(PEER,b['id']);self.assertEqual(ae['asset_id'],be['asset_id']);key=ae['asset_id']
        self.req('/api/my-resources/'+a['id'],method='DELETE');self.assertTrue(store.blob(key).is_file())
        self.assertEqual(self.req('/api/my-resources/'+b['id']+'/file',account=PEER,raw=True)[0],content)
        self.req('/api/my-resources/'+b['id'],account=PEER,method='DELETE');self.assertFalse(store.blob(key).exists())

    def test_bad_uploads_names_and_payloads_have_no_orphans(self):
        before=len(list(self.app.state.resources.temp.iterdir()))
        for name,data in [('audio.mp3',b'a'),('empty.txt',b''),('code.exe',b'b')]:self.error(400,'/api/my-resources/upload',data,filename=name)
        with patch('demo.resources.DOC_LIMIT',4):self.error(413,'/api/my-resources/upload',b'12345',filename='big.txt')
        item=self.upload(data=uuid.uuid4().bytes)
        for name in ('../traversal','',{'bad':'name'},'a\nheader'):
            self.error(400,'/api/my-resources/'+item['id'],{'name':name},method='PATCH')
        self.error(400,'/api/my-resources/import',{'source':'arbitrary_path','path':'C:/Windows'})
        self.error(400,'/api/my-resources/import',{'source':[]})
        self.error(400,'/api/my-resources/import',{'source':'course_resource','course_id':{}})
        self.assertEqual(len(list(self.app.state.resources.temp.iterdir())),before)

    def test_course_material_shared_questions_and_snapshot_survives_edits(self):
        course=self.course();cid=course['id'];rid=course['resources'][0]['id'];qid=course['questions'][0]['id']
        a=self.import_('course_resource',course_id=cid,resource_id=rid)
        b=self.import_('course_resource',PEER,course_id=cid,resource_id=rid)
        c=self.import_('course_resource',TEACHER,course_id=cid,resource_id=rid)
        store=self.app.state.resources
        self.assertEqual(len({store.find(owner,item['id'])['asset_id'] for owner,item in [(STUDENT,a),(PEER,b),(TEACHER,c)]}),1)
        self.assertIn('课程资料独有内容',self.req('/api/my-resources/'+a['id']+'/file',raw=True)[0].decode())
        self.error(404,'/api/my-resources/import',{'source':'course_resource','course_id':cid,'resource_id':rid},account='student-demo-2')
        question=self.import_('course_question',course_id=cid,question_id=qid)
        group=self.import_('course_group',course_id=cid,chapter_id=course['chapters'][0]['id'])
        self.assertEqual(question['category'],'question');self.assertEqual(group['category'],'question_group')
        self.req(f'/api/courses/{cid}/questions/{qid}',{'text':'改后的题干'},account=TEACHER,method='PATCH')
        saved=self.req('/api/my-resources/'+question['id'])
        self.assertEqual(saved['content']['questions'][0]['text'],'测试题干：8 / 2 的结果？')
        self.assertNotIn('/',saved['name'])
        self.req(f'/api/courses/{cid}/resources/{rid}',account=TEACHER,method='DELETE')
        self.assertIn('课程资料独有内容',self.req('/api/my-resources/'+a['id']+'/file',raw=True)[0].decode())

    def test_programming_import_never_includes_hidden_judge_cases(self):
        course=self.course();cid=course['id']
        q=self.req(f'/api/courses/{cid}/programming-questions',{'title':'加法','description':'输入两个整数，输出和','language':'python',
                   'chapter_id':course['chapters'][0]['id'],'examples':[{'input':'1 2','output':'3'}],
                   'test_cases':[{'input':'1 2','output':'3'},{'input':'999 1','output':'1000'}]},account=TEACHER)
        item=self.import_('course_question',course_id=cid,question_id=q['id'])
        document=self.req('/api/my-resources/'+item['id'])
        self.assertEqual(document['content']['questions'][0]['title'],'加法');self.assertNotIn('test_cases',json.dumps(document))

    def test_assignment_answers_cannot_be_revealed_by_import(self):
        course=self.course();cid=course['id']
        paper=self.req(f'/api/courses/{cid}/assignments',{'title':'独立作业','chapter_id':course['chapters'][0]['id'],
             'due_at':(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),'status':'published','max_attempts':1,
             'questions':[{'text':'作业独有题','options':['一','二','三','四'],'answer':2,'explanation':'独有答案'}]},account=TEACHER)
        payload={'source':'assignment','course_id':cid,'assignment_id':paper['id']}
        self.error(409,'/api/my-resources/import',payload)
        self.error(404,'/api/my-resources/import',{'source':'course_question','course_id':cid,'question_id':paper['questions'][0]['id']})
        self.import_('assignment',TEACHER,course_id=cid,assignment_id=paper['id'])
        attempt=self.req('/api/assignments/'+paper['id']+'/start',{})
        self.req('/api/courses/'+cid+'/submissions',{'assignment_id':paper['id'],'attempt_id':attempt['id'],'answers':{paper['questions'][0]['id']:2}})
        item=self.import_('assignment',course_id=cid,assignment_id=paper['id'])
        self.assertEqual(self.req('/api/my-resources/'+item['id'])['content']['questions'][0]['answer'],2)

    def test_job_outputs_ai_questions_and_original_deletion(self):
        jid,quiz=self.job();entries=[]
        for kind in ('pdf','pptx','transcript_html','transcript_txt','summary'):
            entries.append(self.import_('job',TEACHER,job_id=jid,kind=kind))
        summary=entries[-1];body=self.req('/api/my-resources/'+summary['id']+'/file',account=TEACHER,raw=True)[0]
        self.assertIn(b'data:image/jpeg;base64,',body);self.assertNotIn(b'src="slides/',body)
        one=self.import_('ai_quiz',TEACHER,job_id=jid,quiz_id=quiz['id'],question_id=quiz['questions'][0]['id'])
        group=self.import_('ai_quiz',TEACHER,job_id=jid,quiz_id=quiz['id']);self.assertEqual(group['question_count'],10)
        self.error(409,'/api/my-resources/import',{'source':'ai_quiz','job_id':jid,'quiz_id':'b'*32},account=TEACHER)
        self.error(400,'/api/my-resources/import',{'source':'job','job_id':jid,'kind':'audio'},account=TEACHER)
        self.error(404,'/api/my-resources/import',{'source':'job','job_id':jid,'kind':'summary'})
        self.req('/api/jobs/'+jid,account=TEACHER,method='DELETE');self.assertFalse((self.root/'jobs'/jid).exists())
        for item in entries+[one,group]:self.assertTrue(self.req('/api/my-resources/'+item['id']+'/file',account=TEACHER,raw=True)[0])

    def test_course_pdf_deduplicates_with_job_and_retains_student_copy(self):
        course=self.course();cid=course['id'];jid,_=self.job()
        resource=self.req('/api/courses/'+cid+'/resources',{'name':'共享 PDF','job_id':jid},account=TEACHER)
        teacher=self.import_('job',TEACHER,job_id=jid,kind='pdf')
        student=self.import_('course_resource',course_id=cid,resource_id=resource['resources'][-1]['id'])
        store=self.app.state.resources
        self.assertEqual(store.find(TEACHER,teacher['id'])['asset_id'],store.find(STUDENT,student['id'])['asset_id'])
        self.req('/api/jobs/'+jid,account=TEACHER,method='DELETE');self.req('/api/my-resources/'+teacher['id'],account=TEACHER,method='DELETE')
        self.assertTrue(self.req('/api/my-resources/'+student['id']+'/file',raw=True)[0].startswith(b'%PDF'))

    def test_knowledge_patch_validates_and_stays_account_private(self):
        item=self.upload('知识点测试.txt',b'private knowledge points')
        peer=self.upload('同一份资料.txt',b'private knowledge points',account=PEER)
        route='/api/my-resources/'+item['id']
        result=self.req(route,{'knowledge_points':['Python','变量']},method='PATCH')
        self.assertEqual(result['knowledge_points'],['Python','变量'])
        self.assertEqual(self.req('/api/my-resources/'+peer['id'],account=PEER)['knowledge_points'],[])
        self.error(404,route,{'knowledge_points':[]},account=PEER,method='PATCH')
        for bad in [['一','二','三','四','五','六'],['x'*11],[None],['Python','python']]:
            self.error(400,route,{'name':'不应改名','knowledge_points':bad},method='PATCH')
        self.assertEqual(self.req(route)['name'],'知识点测试.txt')
        self.assertEqual(self.req(route)['knowledge_points'],['Python','变量'])
        self.req(route,{'knowledge_points':[]},method='PATCH')
        self.assertEqual(self.req(route)['knowledge_points'],[])

    def test_knowledge_ai_http_progress_permissions_and_invalid_json(self):
        from demo.summaries import SummaryError
        item=self.upload('Python讲义.txt','Python 中变量是数据的命名引用。'.encode())
        base='/api/my-resources/'+item['id'];route=base+'/knowledge-points/ai'
        self.error(404,route,account=PEER,method='POST')
        with patch('demo.resource_knowledge.ai.read_api_key',side_effect=SummaryError('缺少密钥',400)):
            self.error(400,route,method='POST')
        captured=[]
        def call(payload,key):
            captured.append(json.loads(payload));return {'choices':[{'message':{'content':'{"knowledge_points":["Python","变量"]}'}}]}
        def poll(run):
            for _ in range(100):
                state=self.req(route+'/'+run['id'])
                if state['status'] in {'completed','failed'}:return state
                time.sleep(.02)
            self.fail('AI worker timeout')
        with patch('demo.resource_knowledge.ai.read_api_key',return_value='test-key'),patch('demo.resource_knowledge.ai.call_deepseek',side_effect=call):
            run=self.req(route,method='POST');state=poll(run)
        self.assertEqual(state['knowledge_points'],['Python','变量'])
        self.assertIn('变量是数据',captured[0]['messages'][0]['content'][0]['text'])
        self.assertEqual(self.req(base)['knowledge_points'],[])
        self.error(404,route+'/'+run['id'],account=PEER)
        self.req(base,{'knowledge_points':['手动保留']},method='PATCH')
        with patch('demo.resource_knowledge.ai.read_api_key',return_value='test-key'),patch('demo.resource_knowledge.ai.call_deepseek',return_value={'choices':[{'message':{'content':'NOT JSON'}}]}):
            state=poll(self.req(route,method='POST'))
        self.assertEqual(state['status'],'failed')
        self.assertIn('1–5',state['message'])
        self.assertEqual(self.req(base)['knowledge_points'],['手动保留'])
