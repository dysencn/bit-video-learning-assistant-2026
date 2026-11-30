"""Account-owned library entries referencing a single, immutable file per content hash."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from html import escape
import json
import logging
import os
from pathlib import Path
import re
import shutil
import threading
from urllib.parse import quote, unquote
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .summaries import SummaryError
from .jobs import BusyError
from .assignment_questions import answers_visible
from .transcriptions import TranscriptionError

DOCUMENTS = {'.doc', '.docx', '.ppt', '.pptx', '.pdf', '.html', '.htm', '.txt', '.md', '.rtf', '.xls', '.xlsx', '.csv', '.json'}
VIDEOS = {'.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v', '.ts', '.mts', '.ogv'}
DOC_LIMIT, VIDEO_LIMIT = 50*1024**2, 8*1024**3
CATEGORIES = {'document': '文档', 'video': '视频', 'question': '单道题', 'question_group': '题组'}
SAFE_HTML = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; media-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
log = logging.getLogger(__name__)


def clean_name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 180 or any(
            c in value for c in '/\\\r\n\x00') or not all(c.isprintable() for c in value):
        raise HTTPException(400, '名称须为 1–180 个字符，不能包含路径或换行。')
    name = value.strip()
    if name in {'.', '..'}: raise HTTPException(400, '资源名称无效。')
    return name


def preview_type(asset):
    if asset['category'] in {'question', 'question_group'}: return 'question'
    if asset['category'] == 'video': return 'video'
    return {'.html':'html', '.htm':'html', '.pdf':'pdf', '.txt':'text', '.md':'text', '.csv':'text'}.get(asset['extension'])


def clean_knowledge_points(value, *, minimum=0):
    if not isinstance(value, list) or not minimum <= len(value) <= 5:
        raise HTTPException(400, f'知识点须为字符串列表，数量为 {minimum}–5 个。请删改后保存。')
    points = []
    for point in value:
        if not isinstance(point, str) or not 1 <= len(point.strip()) <= 10 or not all(c.isprintable() for c in point):
            raise HTTPException(400, '每个知识点须为 1–10 个字符的字符串，不能包含换行或控制字符。')
        point = point.strip()
        if point.casefold() in {p.casefold() for p in points}:
            raise HTTPException(400, '知识点不能重复，请删改后保存。')
        points.append(point)
    return points


class ResourceStore:
    def __init__(self, root):
        self.root = root.resolve()
        self.blobs, self.temp = self.root/'blobs', self.root/'temporary'
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.temp.mkdir(exist_ok=True)
        self.path = self.root/'library.json'
        self.lock = threading.RLock()
        # An unreadable index must never be silently replaced with an empty library.
        self.data = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'version':1,'assets':{},'entries':[]}
        if self.data.get('version') != 1 or not isinstance(self.data.get('assets'), dict) or not isinstance(self.data.get('entries'), list):
            raise ValueError('我的资源索引格式无效，请检查 library.json')
        for folder in (self.blobs, self.temp):
            for file in folder.iterdir():
                if file.is_file() and not file.is_symlink() and (folder == self.temp or file.name not in self.data['assets']):
                    file.unlink(missing_ok=True)

    def save(self):
        temporary = self.root/'library.json.tmp'
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.path)

    def blob(self, key):
        if not re.fullmatch('[a-f0-9]{64}', key): raise HTTPException(404, '资源文件不存在。')
        path = self.blobs/key
        if path.is_symlink() or path.resolve().parent != self.blobs.resolve():
            raise HTTPException(404, '资源文件不存在。')
        return path

    def find(self, owner, entry_id):
        entry = next((row for row in self.data['entries'] if row['id'] == entry_id and row['owner_id'] == owner), None)
        if not entry: raise HTTPException(404, '资源不存在或不属于当前账号。')
        return entry

    def public(self, entry):
        asset = self.data['assets'][entry['asset_id']]
        return {key:deepcopy(entry[key]) for key in ('id','name','created_at','source_label')} | {
            'category':asset['category'], 'extension':asset['extension'], 'size':asset['size'],
            'preview':preview_type(asset), 'question_count':asset.get('question_count',0),
            'knowledge_points':deepcopy(entry.get('knowledge_points', []))}

    def list(self, owner):
        with self.lock:
            items = [self.public(row) for row in self.data['entries'] if row['owner_id'] == owner]
            items.sort(key=lambda row:row['created_at'], reverse=True)
            return {'items':items, 'counts':{kind:sum(r['category']==kind for r in items) for kind in CATEGORIES},
                    'total_bytes':sum(row['size'] for row in items)}

    def get(self, owner, entry_id):
        with self.lock:
            entry = self.find(owner, entry_id)
            asset = self.data['assets'][entry['asset_id']]
            path = self.blob(entry['asset_id'])
            if not path.is_file(): raise HTTPException(404, '资源文件已丢失，请重新加入。')
            result = self.public(entry)
            if result['preview'] == 'question': result['content'] = json.loads(path.read_text(encoding='utf-8'))
            return result, path, dict(asset)

    def add_path(self, owner, path, name, category, extension, source_label, question_count=0):
        # Imported question/course titles may contain division signs or line breaks.
        # Keep the complete text in the snapshot, use a filename-safe display name.
        if isinstance(name, str):
            name = ''.join(c if c.isprintable() and c not in '/\\' else ' ' for c in name).strip()[:180]
            if name in {'', '.', '..'}: name = '学习资源'+extension
        name = clean_name(name)
        digest = hashlib.sha256((category+'\0'+extension+'\0').encode())
        with path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024**2), b''): digest.update(chunk)
        key = digest.hexdigest()
        with self.lock:
            existing = next((row for row in self.data['entries'] if row['owner_id']==owner and row['asset_id']==key), None)
            if existing: return {'added':False, 'resource':self.public(existing)}
            before = deepcopy(self.data)
            new_blob = key not in self.data['assets']
            target = self.blob(key)
            try:
                if new_blob:
                    # First import links the existing immutable output where possible.
                    # Further owners only add JSON references; no per-owner file copies.
                    try: os.link(path, target)
                    except OSError: shutil.copyfile(path, target)
                    self.data['assets'][key] = {'category':category,'extension':extension,'size':target.stat().st_size,
                                               'question_count':question_count,'owners':[]}
                entry = {'id':uuid.uuid4().hex, 'owner_id':owner, 'asset_id':key, 'name':name,
                         'source_label':source_label, 'created_at':datetime.now(timezone.utc).isoformat(), 'knowledge_points':[]}
                self.data['entries'].append(entry)
                self.data['assets'][key]['owners'].append(owner)
                self.save()
            except OSError:
                self.data = before
                if new_blob: target.unlink(missing_ok=True)
                raise HTTPException(507, '资源保存失败，请检查磁盘空间和目录权限后重试。') from None
            return {'added':True, 'resource':self.public(entry)}

    def add_bytes(self, owner, content, name, category, extension, label, question_count=0):
        temporary = self.temp/uuid.uuid4().hex
        try:
            temporary.write_bytes(content)
            return self.add_path(owner, temporary, name, category, extension, label, question_count)
        finally: temporary.unlink(missing_ok=True)

    def rename(self, owner, entry_id, name):
        return self.update(owner, entry_id, {'name':name})

    def update(self, owner, entry_id, payload):
        if not payload or set(payload) - {'name', 'knowledge_points'}:
            raise HTTPException(400, '请提交资源名称或知识点。')
        changes = {}
        if 'name' in payload: changes['name'] = clean_name(payload['name'])
        if 'knowledge_points' in payload: changes['knowledge_points'] = clean_knowledge_points(payload['knowledge_points'])
        with self.lock:
            entry = self.find(owner, entry_id)
            before = deepcopy(entry)
            entry.update(changes)
            try: self.save()
            except OSError:
                entry.clear(); entry.update(before)
                raise HTTPException(507, '修改保存失败，请检查磁盘后重试。') from None
            return self.public(entry)

    def delete(self, owner, entry_id):
        with self.lock:
            entry = self.find(owner, entry_id)
            key = entry['asset_id']; asset = self.data['assets'][key]
            before = deepcopy(self.data)
            target, trash = self.blob(key), self.blobs/('.trash-'+uuid.uuid4().hex)
            last = len(asset['owners']) == 1
            moved = False
            try:
                if last and target.exists(): target.replace(trash); moved = True
                self.data['entries'].remove(entry)
                if last: del self.data['assets'][key]
                else: asset['owners'].remove(owner)
                self.save()
            except OSError:
                self.data = before
                if moved: trash.replace(target)
                raise HTTPException(507, '删除失败，资源仍保留。请关闭预览或下载窗口，检查磁盘后重试。') from None
            if moved:
                try: trash.unlink()
                except OSError: log.warning('Resource trash cleanup deferred: %s', trash.name)
            return {'deleted':entry_id}


def public_question(question):
    """Keep visible learning material, never hidden judge cases or provenance tokens."""
    fields = ('id','type','language','title','text','options','answer','explanation','description','examples','starter_code','reference_code')
    return {key:deepcopy(question[key]) for key in fields if key in question}


def question_bytes(questions):
    return json.dumps({'version':1, 'questions':[public_question(q) for q in questions]},
                      ensure_ascii=False, sort_keys=True, separators=(',',':')).encode('utf-8')


def document_html(title, body):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>body{{margin:0;background:#f5f7fa;color:#20352f;font:15px/1.8 system-ui,sans-serif}}'
            'main{max-width:1000px;margin:30px auto;padding:28px;background:white;border:1px solid #dde6e1;border-radius:12px}'
            'h1{font-size:26px;color:#1b6c58}pre{white-space:pre-wrap;overflow-wrap:anywhere}video{width:100%;max-height:75vh}'
            'a{color:#1b6c58}nav{display:flex;gap:18px;flex-wrap:wrap} @media(max-width:600px){main{margin:12px;padding:16px}}</style>'
            f'<main><h1>{escape(title)}</h1>{body}</main></html>')


def register_resource_routes(app, find_job, course_visible, accepts_student, json_object):
    @app.get('/api/my-resources')
    async def list_resources(request: Request):
        user = app.state.accounts.current(request)
        return app.state.resources.list(user['id'])

    @app.post('/api/my-resources/upload', status_code=201)
    async def upload_resource(request: Request):
        user = app.state.accounts.current(request)
        raw_name = re.split(r'[/\\]', unquote(request.headers.get('x-filename','')))[-1]
        name = clean_name(raw_name)
        suffix = Path(name).suffix.lower()
        if suffix not in DOCUMENTS | VIDEOS: raise HTTPException(400, '请上传文档或视频；暂不支持音频及可执行文件。')
        category = 'video' if suffix in VIDEOS else 'document'
        limit = VIDEO_LIMIT if category == 'video' else DOC_LIMIT
        try: length = int(request.headers.get('content-length','0'))
        except ValueError: raise HTTPException(400, '文件大小无效。') from None
        if length < 0 or length > limit: raise HTTPException(413, '视频最多 8 GB，文档最多 50 MB。')
        store = app.state.resources
        if shutil.disk_usage(store.root).free < length+256*1024**2: raise HTTPException(507, '磁盘空间不足，请清理后重试。')
        temporary = store.temp/uuid.uuid4().hex
        received = 0
        try:
            with temporary.open('wb') as output:
                async for chunk in request.stream():
                    received += len(chunk)
                    if received > limit: raise HTTPException(413, '视频最多 8 GB，文档最多 50 MB。')
                    output.write(chunk)
            if not received or (length and length != received): raise HTTPException(400, '文件为空或上传不完整，请重试。')
            return await run_in_threadpool(store.add_path, user['id'], temporary, name, category, suffix, '自己上传')
        except ClientDisconnect: raise HTTPException(400, '上传连接已断开，请重试。') from None
        except OSError: raise HTTPException(507, '无法保存文件，请检查磁盘后重试。') from None
        finally: temporary.unlink(missing_ok=True)

    def import_material(request, payload):
        user = app.state.accounts.current(request)
        store, learning, jobs = app.state.resources, app.state.learning, app.state.jobs
        source = payload.get('source')
        if not isinstance(source, str) or source not in {'course_resource','course_question','course_group','assignment','job','ai_quiz'}:
            raise HTTPException(400, '资源来源无效。')
        if source in {'job','ai_quiz'}:
            # Same lock order as task deletion. A snapshot cannot race regeneration/deletion.
            with app.state.summaries.lock, app.state.quizzes.lock, app.state.transcriptions.lock, learning.lock, jobs.lock:
                job_id = payload.get('job_id')
                if not isinstance(job_id, str): raise HTTPException(400, '请选择材料任务。')
                job = find_job(request, job_id, owner_only=True)
                folder = jobs.root/job_id
                title = Path(job['filename']).stem[:120]
                if source == 'ai_quiz':
                    quiz = app.state.quizzes.read(job_id)
                    if payload.get('quiz_id') != quiz['id']: raise HTTPException(409, '题目版本已更新，请刷新练习后重新加入。')
                    questions = quiz['questions']
                    qid = payload.get('question_id')
                    if qid is not None:
                        questions = [q for q in questions if q['id']==qid]
                        if not questions: raise HTTPException(404, '题目不存在。')
                    return store.add_bytes(user['id'], question_bytes(questions),
                                           (questions[0]['text'][:90] if qid else quiz['title'][:150]),
                                           'question' if qid else 'question_group', '.json', 'AI 出题 · '+title, len(questions))
                kind = payload.get('kind')
                if not isinstance(kind, str): raise HTTPException(400, '请选择要加入的课件、演讲稿或总结。')
                if kind == 'summary':
                    html = app.state.summaries.read_html(job_id, offline=True)
                    return store.add_bytes(user['id'], html.encode('utf-8'), title+'-课程总结.html', 'document', '.html', '资源处理 · AI 总结')
                if kind in {'transcript_html','transcript_txt'}:
                    ext = 'html' if kind.endswith('html') else 'txt'
                    path = app.state.transcriptions.file(job_id, ext)
                    return store.add_path(user['id'], path, title+'-演讲稿.'+ext, 'document', '.'+ext, '资源处理 · 演讲稿')
                if kind not in {'pdf','pptx'}: raise HTTPException(400, '可加入课件 PDF/PPTX、演讲稿、总结和 AI 题目；暂不支持 MP3。')
                if job['status'] != 'completed' or job.get('kind')=='document': raise HTTPException(409, '请先完成视频本地预处理。')
                path = jobs.export_pptx(job_id) if kind=='pptx' else folder/'slides.pdf'
                if not path.is_file(): raise HTTPException(404, '课件文件不存在，请重新提取。')
                return store.add_path(user['id'], path, title+'-课件.'+kind, 'document', '.'+kind, '资源处理 · 提取课件')
        with learning.lock:
            cid = payload.get('course_id')
            if not isinstance(cid, str): raise HTTPException(400, '请选择来源课程。')
            course = course_visible(request, cid)
            label = '课程 · '+course['title']
            if source == 'course_resource':
                resource = next((r for r in course['resources'] if r['id']==payload.get('resource_id')), None)
                if not resource: raise HTTPException(404, '课程资料不存在。')
                if resource.get('job_id'):
                    with jobs.lock:
                        job = jobs.get(resource['job_id'])
                        path = jobs.root/resource['job_id']/'slides.pdf'
                        if not job or job['status']!='completed' or not path.is_file(): raise HTTPException(404, '课件文件不存在。')
                        return store.add_path(user['id'], path, resource['name'][:150]+'.pdf', 'document', '.pdf', label)
                content = resource.get('content') or '这份资源目前仅登记了说明，课程中没有关联文件。'
                body = '<pre>'+escape(content)+'</pre>'
                if resource.get('code'): body += '<h2>代码示例</h2><pre>'+escape(resource['code'])+'</pre>'
                return store.add_bytes(user['id'], document_html(resource['name'], body).encode('utf-8'),
                                       resource['name'][:150]+'.html', 'document', '.html', label)
            if source == 'assignment':
                assignment = next((a for a in learning.data.get('assignments',[]) if a['id']==payload.get('assignment_id') and a['course_id']==cid), None)
                own = user['role']=='teacher' and course['teacher_id']==user['id']
                if not assignment or (not own and assignment.get('status')!='published'): raise HTTPException(404, '作业不存在。')
                if not own and (user['role']!='student' or not accepts_student(course,user)): raise HTTPException(404, '作业不存在。')
                if not own and not answers_visible(assignment,user['id'],learning.data['submissions']):
                    raise HTTPException(409, '请用完本次作业的提交次数，答案开放后再加入我的资源。')
                questions = assignment.get('questions',[])
                name = assignment['title']
                label += ' · 作业'
            else:
                questions = [q for q in course['questions']+course.get('programming_questions',[]) if q.get('status')!='retired']
                chapter = payload.get('chapter_id')
                if chapter:
                    ch = next((ch for ch in course['chapters'] if ch['id']==chapter), None)
                    if not ch: raise HTTPException(404, '章节不存在。')
                    questions = [q for q in questions if q.get('chapter_id')==chapter]
                    name = course['title']+' · '+ch['title']
                else: name = course['title']+' · 课程题组'
            qid = payload.get('question_id')
            if source == 'course_question' and not isinstance(qid,str): raise HTTPException(400, '请选择题目。')
            if qid is not None:
                questions = [q for q in questions if q['id']==qid]
                if not questions: raise HTTPException(404, '题目不存在。')
                name = questions[0].get('text') or questions[0].get('title')
            if not questions: raise HTTPException(409, '目前没有可加入的题目。')
            return store.add_bytes(user['id'], question_bytes(questions), name[:150],
                                   'question' if qid else 'question_group', '.json', label, len(questions))

    @app.post('/api/my-resources/import', status_code=201)
    async def import_resource(request: Request):
        app.state.accounts.current(request)
        payload = await json_object(request)
        try: return await run_in_threadpool(import_material, request, payload)
        except (SummaryError, TranscriptionError) as error: raise HTTPException(error.status_code,str(error)) from None
        except BusyError as error: raise HTTPException(409,str(error)) from None
        except FileNotFoundError: raise HTTPException(404, '来源文件不存在，请重新打开来源页面检查。') from None
        except OSError: raise HTTPException(507, '资源保存失败，请检查磁盘空间和目录权限。') from None

    @app.get('/api/my-resources/{entry_id}')
    async def get_resource(request: Request, entry_id: str):
        user = app.state.accounts.current(request)
        item, _, _ = app.state.resources.get(user['id'],entry_id)
        return item

    @app.patch('/api/my-resources/{entry_id}')
    async def rename_resource(request: Request, entry_id: str):
        user = app.state.accounts.current(request)
        payload = await json_object(request)
        return app.state.resources.update(user['id'],entry_id,payload)

    @app.post('/api/my-resources/{entry_id}/knowledge-points/ai', status_code=202)
    async def recommend_knowledge(request: Request, entry_id: str):
        user = app.state.accounts.current(request)
        key = app.state.accounts.api_key(request)
        try:
            return await run_in_threadpool(app.state.resource_knowledge.start, user['id'], entry_id, key)
        except SummaryError as error:
            raise HTTPException(error.status_code, str(error)) from None

    @app.get('/api/my-resources/{entry_id}/knowledge-points/ai/{run_id}')
    async def knowledge_progress(request: Request, entry_id: str, run_id: str):
        user = app.state.accounts.current(request)
        return app.state.resource_knowledge.get(user['id'], entry_id, run_id)

    @app.delete('/api/my-resources/{entry_id}')
    async def delete_resource(request: Request, entry_id: str):
        user = app.state.accounts.current(request)
        return app.state.resources.delete(user['id'],entry_id)

    @app.get('/api/my-resources/{entry_id}/file')
    async def download_resource(request: Request, entry_id: str, preview: bool=False):
        user = app.state.accounts.current(request)
        item, path, asset = app.state.resources.get(user['id'],entry_id)
        ext = asset['extension']
        filename = item['name'] if item['name'].lower().endswith(ext) else item['name']+ext
        media = {'.html':'text/html', '.htm':'text/html', '.txt':'text/plain', '.pdf':'application/pdf',
                 '.mp4':'video/mp4', '.webm':'video/webm', '.mov':'video/quicktime', '.m4v':'video/mp4',
                 '.ogv':'video/ogg', '.mkv':'video/x-matroska', '.avi':'video/x-msvideo', '.ts':'video/mp2t',
                 '.mts':'video/mp2t', '.json':'application/json'}.get(ext,'application/octet-stream')
        inline = preview and item['preview'] in {'html','pdf','text','video'}
        headers = {'Content-Security-Policy':SAFE_HTML} if inline and item['preview']=='html' else {}
        return FileResponse(path,media_type=media,filename=filename,content_disposition_type='inline' if inline else 'attachment',headers=headers)

    @app.get('/api/my-resources/{entry_id}/view')
    async def view_resource(request: Request, entry_id: str):
        user = app.state.accounts.current(request)
        item,path,_ = app.state.resources.get(user['id'],entry_id)
        kind = item['preview']
        if kind not in {'text','video'}: return await download_resource(request,entry_id,preview=True)
        file_url = f'/api/my-resources/{entry_id}/file?account={quote(user["id"])}'
        body = f'<nav><a href="{escape(file_url)}">下载原文件</a></nav>'
        if kind == 'text':
            raw = path.read_bytes()
            try: text = raw.decode('utf-8-sig')
            except UnicodeDecodeError: text = raw.decode('gb18030',errors='replace')
            body += '<pre>'+escape(text)+'</pre>'
        else:
            body += f'<video controls preload="metadata" src="{escape(file_url+"&preview=true")}"></video><p>若浏览器不支持该视频编码，请下载后用本地播放器打开。</p>'
        return HTMLResponse(document_html(item['name'],body),headers={'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; media-src 'self'; base-uri 'none'; frame-ancestors 'none'"})
