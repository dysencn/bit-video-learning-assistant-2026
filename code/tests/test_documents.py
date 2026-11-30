"""Document parsing and the existing quiz/permissions pipeline, using isolated AI fixtures."""
from copy import deepcopy
from http.cookiejar import CookieJar
import io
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
from zipfile import ZipFile

from PIL import Image
import pymupdf
from pptx import Presentation
from pptx.util import Inches
import uvicorn

from demo.app import create_app
from demo.documents import extract_document, MAX_BYTES
from demo.quizzes import ACTIVE
from demo.summaries import SummaryError
from test_quizzes import REPLY, FIXTURE


def word_bytes(text='DOCUMENT_MARKER Variables store values. Loops repeat instructions.', picture=False):
    output = io.BytesIO()
    with ZipFile(output, 'w') as archive:
        archive.writestr('word/document.xml', f'''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>
            <w:p><w:r><w:t>{text}</w:t></w:r>{'<a:blip r:embed="pic1"/>' if picture else ''}</w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>TABLE_MARKER</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>''')
        if picture:
            image=io.BytesIO();Image.new('RGB',(80,50),'green').save(image,'PNG')
            archive.writestr('word/media/image1.png',image.getvalue())
            archive.writestr('word/_rels/document.xml.rels','<Relationships><Relationship Id="pic1" Target="media/image1.png"/></Relationships>')
    return output.getvalue()


def pdf_bytes(scanned=False):
    with pymupdf.open() as pdf:
        page=pdf.new_page()
        if scanned:
            image=io.BytesIO();Image.new('RGB',(100,100),'white').save(image,'PNG')
            page.insert_image(pymupdf.Rect(10,10,100,100),stream=image.getvalue())
        else: page.insert_text((40,50),'PDF_MARKER: A variable stores a value. A loop repeats instructions.')
        return pdf.tobytes()


class DocumentParsingTests(unittest.TestCase):
    def parse(self, suffix, content):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/('source'+suffix);source.write_bytes(content)
            return extract_document(source,root,lambda **_:None)

    def test_word_body_table_and_image(self):
        doc=self.parse('.docx',word_bytes(picture=True))
        self.assertIn('DOCUMENT_MARKER',doc['texts'][0]['text'])
        self.assertIn('TABLE_MARKER',doc['texts'][1]['text'])
        self.assertEqual(len(doc['images']),1)
        self.assertEqual(doc['images'][0]['label'],'文档第1段插图')

    def test_ppt_text_notes_table_and_image(self):
        presentation=Presentation();slide=presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1)).text='PPT_MARKER learning'
        slide.notes_slide.notes_text_frame.text='NOTES_MARKER'
        table=slide.shapes.add_table(1,1,Inches(1),Inches(2),Inches(2),Inches(1)).table
        table.cell(0,0).text='TABLE_MARKER'
        image=io.BytesIO();Image.new('RGB',(50,50),'blue').save(image,'PNG');image.seek(0)
        slide.shapes.add_picture(image,Inches(4),Inches(1))
        output=io.BytesIO();presentation.save(output)
        doc=self.parse('.pptx',output.getvalue())
        for marker in ('PPT_MARKER','NOTES_MARKER','TABLE_MARKER'):self.assertIn(marker,doc['texts'][0]['text'])
        self.assertEqual(len(doc['images']),1)

    def test_pdf_text_and_scanned_page_have_images(self):
        text=self.parse('.pdf',pdf_bytes());self.assertIn('PDF_MARKER',text['texts'][0]['text'])
        scan=self.parse('.pdf',pdf_bytes(scanned=True));self.assertEqual(scan['char_count'],0)
        self.assertEqual(len(scan['images']),1)

    def test_legacy_guidance_corruption_and_size_limits(self):
        with patch('demo.documents.shutil.which',return_value=None),patch('demo.documents.Path.is_file',return_value=False):
            with self.assertRaisesRegex(SummaryError,'LibreOffice'):self.parse('.doc',b'legacy doc')
        with self.assertRaisesRegex(SummaryError,'12 万字'):self.parse('.docx',word_bytes('x'*120001))
        with pymupdf.open() as pdf:
            for _ in range(81):pdf.new_page()
            data=pdf.tobytes()
        with self.assertRaisesRegex(SummaryError,'80 页'):self.parse('.pdf',data)


class DocumentHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='documents-http-');cls.root=Path(cls.temp.name)
        cls.app=create_app(cls.root/'jobs',seed_demo_history=False)
        cls.sock=socket.socket();cls.sock.bind(('127.0.0.1',0));cls.url=f'http://127.0.0.1:{cls.sock.getsockname()[1]}'
        cls.server=uvicorn.Server(uvicorn.Config(cls.app,log_level='error'))
        cls.thread=threading.Thread(target=lambda:cls.server.run(sockets=[cls.sock]),daemon=True);cls.thread.start()
        deadline=time.monotonic()+10
        while not cls.server.started:
            if time.monotonic()>deadline:raise RuntimeError('startup timeout')
            time.sleep(.02)
        cls.client=build_opener(HTTPCookieProcessor(CookieJar()));cls.token='';cls.token=cls.req('/api/config')['token']
        for name,password in [('student1','Learn123!'),('student2','Learn456!'),('teacher1','Teach123!')]:
            cls.req('/api/auth/login',{'username':name,'password':password})

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit=True;cls.thread.join(20);cls.sock.close();cls.temp.cleanup()

    @classmethod
    def req(cls,route,payload=None,account='student-demo-1',method=None,filename=None):
        headers={'X-Local-Token':cls.token,'X-Account-ID':account,'Content-Type':'application/json'}
        if filename:headers['X-Filename']=quote(filename)
        data=payload if isinstance(payload,bytes) else json.dumps(payload).encode() if payload is not None else None
        request=Request(cls.url+route,data=data,headers=headers,method=method)
        with cls.client.open(request,timeout=10) as response:return json.load(response)

    def wait(self,jid,quiz=False):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            job=self.req('/api/jobs/'+jid)
            state=job.get('quiz',{}) if quiz else job
            if state.get('status') not in (ACTIVE if quiz else {'uploading','queued','running'}):return job
            time.sleep(.02)
        self.fail('task timeout')

    def upload(self,filename='测试讲义.docx',data=None,account='student-demo-1'):
        job=self.req('/api/documents',word_bytes() if data is None else data,account=account,filename=filename)
        deadline=time.monotonic()+8
        while self.app.state.documents.active:
            if time.monotonic()>deadline:self.fail('parser timeout')
            time.sleep(.02)
        return self.req('/api/jobs/'+job['id'],account=account)

    def test_document_quiz_grade_review_persist_delete_and_account_isolation(self):
        job=self.upload(data=word_bytes(picture=True));jid=job['id'];base='/api/jobs/'+jid
        self.assertTrue(job['quiz_options']['ready']);self.assertNotIn('summary',job)
        for route in (base,base+'/quiz'):
            with self.assertRaises(HTTPError) as error:self.req(route,account='student-demo-2')
            self.assertEqual(error.exception.code,404);error.exception.close()
        with patch('demo.summaries.read_api_key',return_value='secret-test-key'),patch('demo.summaries.call_deepseek',return_value=deepcopy(REPLY)) as call:
            self.req(base+'/quiz',{});finished=self.wait(jid,True)
        self.assertEqual(finished['quiz']['status'],'completed',finished)
        payload=json.loads(call.call_args.args[0]);content=payload['messages'][0]['content']
        self.assertIn('DOCUMENT_MARKER',content[0]['text']);self.assertIn('文档第1段',content[0]['text'])
        self.assertEqual(sum(item['type']=='image_url' for item in content),1)
        quiz=self.req(base+'/quiz');self.assertEqual(quiz['source_mode'],'document')
        result=self.req(base+'/quiz/submissions',{'quiz_id':quiz['id'],'answers':{q['id']:q['answer'] for q in quiz['questions']}})
        self.assertEqual(result['score'],100)
        wrong=self.req(base+'/quiz/wrong-questions',{'quiz_id':quiz['id'],'question_id':quiz['questions'][0]['id']})
        self.assertTrue(wrong['added'])
        with patch('demo.summaries.call_deepseek') as repeat:
            self.req(base+'/quiz',{})
            repeat.assert_not_called()
        self.assertNotIn(jid,{j['id'] for j in self.req('/api/jobs?kind=video')})
        self.assertIn(jid,{j['id'] for j in self.req('/api/jobs?kind=document')})
        self.assertNotIn('secret-test-key',(self.root/'jobs'/jid/'job.json').read_text())
        saved=json.loads((self.root/'learning-platform.json').read_text(encoding='utf-8'))
        self.assertTrue(any(r['id']==result['id'] for r in saved['ai_quiz_submissions']))
        self.req(base,method='DELETE');self.assertFalse((self.root/'jobs'/jid).exists())
        self.assertTrue(any(r['id']==result['id'] for r in self.app.state.learning.data['ai_quiz_submissions']))

    def test_missing_key_invalid_json_network_retry_and_bad_documents(self):
        job=self.upload();base='/api/jobs/'+job['id']
        with patch('demo.summaries.read_api_key',side_effect=SummaryError('未找到 DEEPSEEK_API_KEY',400)):
            with self.assertRaises(HTTPError) as error:self.req(base+'/quiz',{})
            self.assertEqual(error.exception.code,400);error.exception.close()
        for response in ({'choices':[{'finish_reason':'stop','message':{'content':'{"invalid":true}'}}]},SummaryError('无法连接 DeepSeek')):
            with patch('demo.summaries.read_api_key',return_value='test'),patch('demo.summaries.call_deepseek',side_effect=response if isinstance(response,Exception) else None,return_value=response):
                self.req(base+'/quiz',{});finished=self.wait(job['id'],True)
            self.assertEqual(finished['quiz']['status'],'failed')
            deadline=time.monotonic()+2
            while self.app.state.quizzes.active and time.monotonic()<deadline:time.sleep(.01)
        broken=self.upload('broken.pdf',b'not a PDF');self.assertEqual(broken['status'],'failed')
        with self.assertRaises(HTTPError) as error:self.upload('file.exe',b'bad')
        self.assertEqual(error.exception.code,400);error.exception.close()

    def test_teacher_document_quiz_imports_into_course_bank(self):
        job=self.upload(account='teacher-demo-1');jid=job['id'];base='/api/jobs/'+jid
        with patch('demo.summaries.read_api_key',return_value='test'),patch('demo.summaries.call_deepseek',return_value=deepcopy(REPLY)):
            self.req(base+'/quiz',{},account='teacher-demo-1')
            deadline=time.monotonic()+8
            while self.app.state.quizzes.active:
                if time.monotonic()>deadline:self.fail('quiz timeout')
                time.sleep(.02)
        quiz=self.req(base+'/quiz',account='teacher-demo-1')
        course=self.req('/api/courses/course-demo',account='teacher-demo-1')
        with self.assertRaises(HTTPError) as error:
            self.req('/api/courses/course-demo/resources',{'name':'Invalid document resource','job_id':jid},account='teacher-demo-1')
        self.assertEqual(error.exception.code,400);error.exception.close()
        imported=self.req('/api/courses/course-demo/questions/import-ai',{'job_id':jid,'quiz_id':quiz['id'],
            'chapter_id':course['chapters'][0]['id'],'question_ids':[quiz['questions'][0]['id']]},account='teacher-demo-1')
        self.assertEqual(len(imported['imported_ids']),1)


if __name__=='__main__':unittest.main()
