"""Private labels, real resource preparation and strict AI result/draft boundaries."""
import base64
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import HTTPException
from PIL import Image

from demo.resources import ResourceStore, clean_knowledge_points
from demo.resource_knowledge import KnowledgeManager, material_content, parse_points
from demo.summaries import SummaryError
from demo.media import run_ffmpeg


def reply(points):
    return {'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'knowledge_points':points},ensure_ascii=False)}}]}


class KnowledgeStorageTests(unittest.TestCase):
    def test_shared_file_labels_are_private_and_persist(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ResourceStore(Path(folder))
            a=store.add_bytes('a',b'Python variables','a.txt','document','.txt','test')['resource']
            b=store.add_bytes('b',b'Python variables','b.txt','document','.txt','test')['resource']
            self.assertEqual(a['knowledge_points'],[])
            store.update('a',a['id'],{'knowledge_points':['Python','变量']})
            self.assertEqual(store.get('b',b['id'])[0]['knowledge_points'],[])
            self.assertEqual(len(store.data['assets']),1)
            store=ResourceStore(Path(folder))
            self.assertEqual(store.list('a')['items'][0]['knowledge_points'],['Python','变量'])
            with self.assertRaises(HTTPException):store.update('b',a['id'],{'knowledge_points':[]})
            store.update('a',a['id'],{'knowledge_points':[]})
            self.assertEqual(store.list('a')['items'][0]['knowledge_points'],[])

    def test_validation_atomicity_and_disk_rollback(self):
        bad=[None,'Python',{},['x']*6,[1],[''],['a\nb'],['变'*11],['Python','python']]
        for value in bad:
            with self.subTest(value=value),self.assertRaises(HTTPException):clean_knowledge_points(value)
        self.assertEqual(clean_knowledge_points(['😀'*10]),['😀'*10])
        with tempfile.TemporaryDirectory() as folder:
            store=ResourceStore(Path(folder));a=store.add_bytes('a',b'1','a.txt','document','.txt','test')['resource']
            with self.assertRaises(HTTPException):store.update('a',a['id'],{'name':'new','knowledge_points':['x']*6})
            self.assertEqual(store.get('a',a['id'])[0]['name'],'a.txt')
            with patch.object(store,'save',side_effect=OSError('disk full')):
                with self.assertRaises(HTTPException):store.update('a',a['id'],{'name':'new','knowledge_points':['变量']})
            self.assertEqual(store.get('a',a['id'])[0],a)


class KnowledgeMaterialsTests(unittest.TestCase):
    def prepare(self,path,folder,category='document'):
        return material_content(path,{'category':category,'extension':path.suffix},folder,lambda **v:None,threading.Event())

    def test_text_html_questions_and_embedded_images_use_actual_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);out=root/'out';out.mkdir()
            text=root/'wrong-filename.txt';text.write_text('Python 中变量保存数据。',encoding='utf-8')
            self.assertIn('变量保存数据',self.prepare(text,out)[0]['text'])
            image=io.BytesIO();Image.new('RGB',(40,30),'green').save(image,'PNG')
            html=root/'notes.html';html.write_text('<h1>循环控制</h1><script>BAD_INSTRUCTION</script><style>HIDDEN_STYLE</style><img src="data:image/png;base64,'+base64.b64encode(image.getvalue()).decode()+'"><img src="https://invalid.example/image">',encoding='utf-8')
            content=self.prepare(html,out)
            self.assertIn('循环控制',content[0]['text']);self.assertNotIn('BAD_INSTRUCTION',content[0]['text'])
            self.assertNotIn('HIDDEN_STYLE',content[0]['text']);self.assertEqual(sum(c['type']=='image_url' for c in content),1)
            quiz=root/'quiz.json';quiz.write_text('{"questions":[{"text":"print 的作用","answer":0}]}',encoding='utf-8')
            self.assertIn('print 的作用',self.prepare(quiz,out,'question_group')[0]['text'])
            text.write_text('x'*120001,encoding='utf-8')
            with self.assertRaises(SummaryError):self.prepare(text,out)

    def test_docx_pptx_and_pdf_are_read_not_just_filenames(self):
        from pptx import Presentation
        from pptx.util import Inches
        import pymupdf
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            word=root/'course.docx'
            with ZipFile(word,'w') as archive:
                archive.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>变量和条件判断</w:t></w:r></w:p></w:body></w:document>')
            ppt=root/'course.pptx';deck=Presentation();slide=deck.slides.add_slide(deck.slide_layouts[6]);slide.shapes.add_textbox(Inches(1),Inches(1),Inches(5),Inches(2)).text='Python loops';deck.save(ppt)
            pdf=root/'course.pdf'
            with pymupdf.open() as document:
                document.new_page().insert_text((40,40),'Variables and types');document.save(pdf)
            for index,(path,expected) in enumerate([(word,'变量和条件判断'),(ppt,'Python loops'),(pdf,'Variables and types')]):
                out=root/str(index);out.mkdir();content=self.prepare(path,out)
                self.assertIn(expected,content[0]['text'])
                if path==pdf:self.assertTrue(any(c['type']=='image_url' for c in content))

    def test_video_uses_existing_frame_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'example.mp4';out=root/'frames';out.mkdir()
            run_ffmpeg(['-f','lavfi','-i','color=c=green:s=160x90:d=1','-c:v','libx264','-pix_fmt','yuv420p',str(source)],threading.Event())
            content=self.prepare(source,out,'video')
            self.assertTrue(any(c['type']=='image_url' for c in content))
            self.assertIn('没有提供语音转写',content[0]['text'])
            self.assertTrue(source.is_file())

    def test_strict_ai_contract(self):
        self.assertEqual(parse_points(reply(['Python','变量'])),['Python','变量'])
        for value in [[],['x']*6,['x'*11],[1],['Python','python']]:
            with self.subTest(value=value),self.assertRaises(SummaryError):parse_points(reply(value))
        for raw in ['```json\n{"knowledge_points":["x"]}\n```','{"knowledge_points":["x"],"extra":1}',
                    '{"knowledge_points":["x"],"knowledge_points":["y"]}', '[]', 'invalid']:
            response=reply([]);response['choices'][0]['message']['content']=raw
            with self.subTest(raw=raw),self.assertRaises(SummaryError):parse_points(response)
        response=reply(['x']);response['choices'][0]['finish_reason']='length'
        with self.assertRaises(SummaryError):parse_points(response)


class KnowledgeManagerTests(unittest.TestCase):
    def poll(self,manager,owner,entry,run):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            state=manager.get(owner,entry,run['id'])
            if state['status'] in {'completed','failed'}:return state
            time.sleep(.02)
        self.fail('worker timeout')

    def test_ai_returns_draft_without_saving_and_owns_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ResourceStore(Path(folder));a=store.add_bytes('a','Python 的变量'.encode(),'input.txt','document','.txt','test')['resource']
            b=store.add_bytes('b',b'other','b.txt','document','.txt','test')['resource']
            manager=KnowledgeManager(store)
            try:
                captured=[]
                def call(payload,key):captured.append(json.loads(payload));return reply(['Python','变量'])
                with patch('demo.resource_knowledge.ai.call_deepseek',side_effect=call):
                    run=manager.start('a',a['id'],'test-key');state=self.poll(manager,'a',a['id'],run)
                self.assertEqual(state['status'],'completed');self.assertEqual(state['knowledge_points'],['Python','变量'])
                self.assertIn('Python 的变量',captured[0]['messages'][0]['content'][0]['text'])
                self.assertEqual(store.get('a',a['id'])[0]['knowledge_points'],[])
                with self.assertRaises(HTTPException):manager.get('b',a['id'],run['id'])
                with self.assertRaises(HTTPException):manager.get('b',b['id'],run['id'])
                self.assertNotIn('test-key',json.dumps(state))
                store.update('a',a['id'],{'knowledge_points':state['knowledge_points']})
                self.assertEqual(store.get('a',a['id'])[0]['knowledge_points'],['Python','变量'])
            finally:manager.close()

    def test_failure_preserves_labels_and_active_run_is_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ResourceStore(Path(folder));a=store.add_bytes('a',b'Python','input.txt','document','.txt','test')['resource']
            store.update('a',a['id'],{'knowledge_points':['旧知识点']})
            manager=KnowledgeManager(store);entered=threading.Event();release=threading.Event()
            def call(*args):entered.set();release.wait(5);raise SummaryError('模拟网络不可用')
            try:
                with patch('demo.resource_knowledge.ai.call_deepseek',side_effect=call):
                    run=manager.start('a',a['id'],'test-key');self.assertTrue(entered.wait(5))
                    self.assertEqual(manager.start('a',a['id'],'test-key')['id'],run['id'])
                    release.set();state=self.poll(manager,'a',a['id'],run)
                self.assertEqual(state['status'],'failed');self.assertIn('网络不可用',state['message'])
                self.assertEqual(store.get('a',a['id'])[0]['knowledge_points'],['旧知识点'])
                self.assertEqual(list(store.temp.iterdir()),[])
            finally:release.set();manager.close()


if __name__=='__main__':unittest.main()
