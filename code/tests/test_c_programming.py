"""Real GCC compilation, bounded execution, HTTP persistence and language-specific AI evidence."""
from copy import deepcopy
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPCookieProcessor

import uvicorn
from demo.accounts import DEMO_ACCOUNTS
from demo.app import create_app, LearningStore
from demo.c_catalog import c_course, seed_c_course, COURSE_ID
from demo.c_programming import CProgram, CompilerUnavailable, compiler_path
from demo.programming import validate_question
from demo.analyses import ACTIVE, submission_evidence

SUM = '#include <stdio.h>\nint main(void){int a,b;if(scanf("%d%d",&a,&b)!=2)return 1;printf("%d\\n",a+b);return 0;}'
HTML = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><title>C advice fixture</title></head><body><h1>C advice test only</h1></body></html>'
REPLY = {"choices":[{"finish_reason":"stop", "message":{"content":HTML}}]}


class CEnvironmentTests(unittest.TestCase):
    def test_missing_compiler_and_language_validation(self):
        with patch("demo.c_programming.shutil.which", return_value=None):
            with self.assertRaisesRegex(CompilerUnavailable, "环境变量 Path"):
                compiler_path()
        base = {"title":"test", "description":"test", "examples":[{"input":"", "output":""}], "test_cases":[{"input":"", "output":""}]}
        self.assertEqual(validate_question(base)["type"], "python")
        for kind in ["c", "python"]:
            self.assertEqual(validate_question({**base,"language":kind})["type"], kind)
        for kind in ["cpp", "bash", [], None]:
            with self.assertRaises(ValueError):validate_question({**base,"language":kind})

    def test_seed_preserves_edits_roster_and_existing_data(self):
        with tempfile.TemporaryDirectory() as folder:
            store = LearningStore(Path(folder)/"learning-platform.json")
            before = deepcopy(store.data)
            self.assertTrue(seed_c_course(store.data, DEMO_ACCOUNTS))
            course = store.course(COURSE_ID)
            self.assertEqual(course["teacher"], "王老师")
            self.assertEqual({r["student_id"] for r in store.data["enrollments"] if r["course_id"] == COURSE_ID},
                             {"student-demo-1", "student-demo-4", "student-demo-8"})
            for field in ("courses","submissions","wrong_questions"):
                self.assertEqual(store.data[field][:-1] if field == "courses" else store.data[field], before[field])
            course["description"] = "teacher edit";course["programming_questions"].pop()
            store.data["enrollments"] = [r for r in store.data["enrollments"] if r["student_id"] != "student-demo-8"]
            edited = deepcopy(store.data);self.assertFalse(seed_c_course(store.data, DEMO_ACCOUNTS));self.assertEqual(store.data,edited)
            store.save();self.assertEqual(LearningStore(store.path).data,edited)
            store.data["courses"].remove(course);self.assertFalse(seed_c_course(store.data,DEMO_ACCOUNTS));self.assertIsNone(store.course(COURSE_ID))


try:
    GCC_AVAILABLE = bool(compiler_path())
except CompilerUnavailable:
    GCC_AVAILABLE = False


@unittest.skipUnless(GCC_AVAILABLE, "GCC not available in PATH")
class CRunnerTests(unittest.TestCase):
    def run_code(self, code, case=None, expected="accepted", seconds=None):
        with CProgram(code) as program:
            compilation=program.compile();self.assertEqual(compilation["status"],"accepted",compilation)
            result=program.run(case or {"input":"", "output":""},seconds=seconds)
        self.assertEqual(result["status"], expected, result)
        return result

    def test_sum_unicode_math_and_mismatch(self):
        self.run_code(SUM,{"input":"-8 1\n","output":"-7"})
        self.run_code('#include <stdio.h>\nint main(void){puts("你好 C");return 0;}',{"input":"","output":"你好 C\n"})
        self.run_code('#include <stdio.h>\n#include <math.h>\nint main(void){double n;scanf("%lf",&n);printf("%.0f",sqrt(n));return 0;}',{"input":"81","output":"9"})
        self.run_code(SUM,{"input":"2 3","output":"6"},"wrong_answer")

    def test_compile_error_link_error_and_compile_timeout(self):
        for code in ['int main(void){ invalid c code }', 'int other(void){return 0;}']:
            with CProgram(code) as program:
                result=program.compile()
            self.assertEqual(result["status"],"compile_error",result);self.assertTrue(result["diagnostics"])
        with patch("demo.c_programming.COMPILE_LIMITS",{"seconds":.001,"memory_mb":512,"file_bytes":32*1024**2}):
            with CProgram(SUM) as program:self.assertEqual(program.compile()["status"],"time_limit")

    def test_time_output_stderr_memory_and_crash(self):
        self.run_code('int main(void){for(;;){}return 0;}',expected="time_limit",seconds=.3)
        self.run_code('#include <stdio.h>\nint main(void){for(;;)puts("xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx");}',expected="output_limit")
        self.run_code('#include <stdio.h>\nint main(void){for(;;)fprintf(stderr,"xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx");}',expected="output_limit")
        # Allocate and touch blocks; retain allocations, then spin on failure so the monitor stops it.
        result=self.run_code('#include <stdlib.h>\n#include <string.h>\nint main(void){for(;;){void*p=malloc(8*1024*1024);if(!p){for(;;){}}memset(p,1,8*1024*1024);}}',expected="memory_limit" if os.name=="nt" else "time_limit",seconds=1)
        self.assertLess(result["seconds"],5)
        self.run_code('int main(void){volatile int*p=0;*p=1;return 0;}',expected="runtime_error")

    def test_environment_and_all_demo_solutions(self):
        self.run_code('#include <stdio.h>\n#include <stdlib.h>\nint main(void){puts(getenv("DEEPSEEK_API_KEY")?"leaked":"absent");}',{"input":"","output":"absent"})
        solutions={
            "hello":'#include <stdio.h>\nint main(void){puts("Hello, C!");return 0;}',"sum":SUM,
            "parity":'#include <stdio.h>\nint main(void){int n;scanf("%d",&n);puts(n%2==0?"even":"odd");return 0;}',
            "accumulate":'#include <stdio.h>\nint main(void){long long n;scanf("%lld",&n);printf("%lld\\n",n*(n+1)/2);return 0;}',
            "maximum":'#include <stdio.h>\nint main(void){int n,x,best;scanf("%d%d",&n,&best);for(int i=1;i<n;i++){scanf("%d",&x);if(x>best)best=x;}printf("%d\\n",best);return 0;}' }
        course=c_course(DEMO_ACCOUNTS[0])
        for q in course["programming_questions"]:
            with self.subTest(question=q["id"]),CProgram(solutions[q["id"].removeprefix("c-demo-")]) as program:
                self.assertEqual(program.compile()["status"],"accepted")
                for case in q["test_cases"]:self.assertEqual(program.run(case)["status"],"accepted")


@unittest.skipUnless(GCC_AVAILABLE, "GCC not available in PATH")
class CProgrammingHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix="c-http-");cls.folder=Path(cls.temp.name)
        cls.app=create_app(cls.folder/"jobs",seed_demo_history=False)
        cls.sock=socket.socket();cls.sock.bind(("127.0.0.1",0));cls.url=f"http://127.0.0.1:{cls.sock.getsockname()[1]}"
        cls.server=uvicorn.Server(uvicorn.Config(cls.app,log_level="error"))
        cls.thread=threading.Thread(target=lambda:cls.server.run(sockets=[cls.sock]),daemon=True);cls.thread.start()
        deadline=time.monotonic()+10
        while not cls.server.started:
            if time.monotonic()>deadline:raise RuntimeError("server startup timeout")
            time.sleep(.02)
        cls.client=build_opener(HTTPCookieProcessor(CookieJar()));cls.token=""
        cls.token=cls.request('/api/config')["token"]
        for name,pw in [("teacher1","Teach123!"),("teacher2","Teach456!"),("student1","Learn123!"),("student2","Learn456!")]:cls.request('/api/auth/login',{"username":name,"password":pw})
        seed_c_course(cls.app.state.learning.data,cls.app.state.accounts.users);cls.app.state.learning.save()

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit=True;cls.thread.join(30);cls.sock.close();cls.temp.cleanup()

    @classmethod
    def request(cls,path,payload=None,account="student-demo-1",method=None):
        req=Request(cls.url+path,data=json.dumps(payload).encode() if payload is not None else None,method=method,
                    headers={"Content-Type":"application/json","X-Local-Token":cls.token,"X-Account-ID":account})
        with cls.client.open(req,timeout=15) as response:
            raw=response.read();return json.loads(raw) if 'application/json' in response.headers.get('Content-Type','') else (raw.decode(),response.headers)

    def error(self,status,path,payload=None,account="student-demo-1"):
        with self.assertRaises(HTTPError) as caught:self.request(path,payload,account)
        self.assertEqual(caught.exception.code,status);caught.exception.close()

    def run_code(self,code=SUM,mode="sample",question="c-demo-sum"):
        run=self.request(f'/api/courses/{COURSE_ID}/programming-questions/{question}/runs',{"code":code,"mode":mode})
        deadline=time.monotonic()+25
        while run["status"]!="completed":
            self.assertLess(time.monotonic(),deadline);time.sleep(.03);run=self.request('/api/programming-runs/'+run['id'])
        self.assertNotIn('error',run,run);return run

    def wait_ai(self,endpoint):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            state=self.request(endpoint)
            if state['status'] not in ACTIVE:return state
            time.sleep(.02)
        self.fail('AI timeout')

    def test_publish_edit_and_permissions(self):
        course=self.request('/api/courses',{'title':'C teacher publishing','major_ids':['m-soft']},'teacher-demo-1');cid=course['id']
        self.request(f'/api/courses/{cid}/resources',{'name':'C I/O'},'teacher-demo-1')
        payload={'title':'C sum','description':'Read two ints, output sum.','language':'c','examples':[{'input':'2 3','output':'5'}],'test_cases':[{'input':'2 3','output':'5'},{'input':'-8 1','output':'-7'}]}
        q=self.request(f'/api/courses/{cid}/programming-questions',payload,'teacher-demo-1');self.assertEqual(q['type'],'c');self.assertEqual(q['reference_code'],'')
        self.request(f'/api/courses/{cid}/enrollments',{'student_ids':['student-demo-1']},'teacher-demo-1',method='PUT')
        self.request(f'/api/courses/{cid}/publish',{},'teacher-demo-1')
        self.assertNotIn('test_cases',self.request(f'/api/courses/{cid}')['programming_questions'][0])
        self.request(f'/api/courses/{cid}/programming-questions/{q["id"]}',{'title':'edited'},'teacher-demo-1',method='PATCH')
        self.assertEqual(self.app.state.learning.course(cid)['programming_questions'][0]['type'],'c')
        endpoint=f'/api/courses/{cid}/programming-questions/{q["id"]}/runs'
        self.error(403,endpoint,{'code':SUM},'teacher-demo-1');self.error(404,endpoint,{'code':SUM},'student-demo-2')
        self.error(404,f'/api/courses/{COURSE_ID}',account='student-demo-2')
        with patch('demo.c_programming.compiler_path',side_effect=CompilerUnavailable('未找到 GCC，请添加环境变量 Path')):
            self.error(503,endpoint,{'code':SUM})
        self.assertFalse(self.app.state.programming.active)

    def test_real_submit_learning_records_mcq_after_c_and_analytics(self):
        sample=self.run_code();self.assertEqual(sample['score'],100);self.assertNotIn('submission_id',sample);self.assertEqual(sample['language'],'c')
        wrong=self.run_code('#include <stdio.h>\nint main(void){puts("5");}','submit');self.assertLess(wrong['score'],100)
        passed=self.run_code(mode='submit');self.assertEqual(passed['score'],100);self.assertEqual(passed['advice_kind'],'complexity')
        for result in passed['results']:self.assertFalse(set(result)&{'input','expected','stdout','stderr'})
        records=self.request('/api/learning-records');record=next(r for r in records if r['id']==passed['submission_id'])
        self.assertEqual(record['type'],'c');self.assertEqual(record['code'],SUM)
        self.assertIn('编程语言',submission_evidence(record,self.app.state.learning.course(COURSE_ID)))
        self.error(404,'/api/programming-runs/'+passed['id'],account='student-demo-2')
        teacher_records=self.request('/api/learning-records',account='teacher-demo-1');self.assertIn(record['id'],[r['id'] for r in teacher_records])
        analytics=self.request('/api/teacher/analytics',account='teacher-demo-1');row=next(r for r in analytics['courses'] if r['course_id']==COURSE_ID)
        self.assertTrue(any(q['knowledge_point']=='C 编程' for q in row['weak_questions']))
        # C records must not enter the MCQ deduplication path (they contain no selected option).
        course=self.app.state.learning.course(COURSE_ID)
        choice=self.request(f'/api/courses/{COURSE_ID}/submissions',{'answers':{q['id']:q['answer'] for q in course['questions']}})
        self.assertEqual(choice['score'],100)
        reloaded=LearningStore(self.folder/'learning-platform.json');self.assertIn(record['id'],[r['id'] for r in reloaded.data['submissions']])

    def test_c_ai_debug_complexity_and_saved_teacher_analysis(self):
        for code,mode in [('int main(void){ invalid c }','sample'),('int main(void){ invalid c }','submit'),(SUM.replace('a+b','a-b'),'sample'),(SUM,'submit')]:
            run=self.run_code(code,mode);expected='complexity' if code==SUM else 'debug';self.assertEqual(run['advice_kind'],expected)
            endpoint='/api/programming-runs/'+run['id']+'/advice'
            with patch('demo.summaries.read_api_key',return_value='test-key'),patch('demo.summaries.call_deepseek',return_value=REPLY) as call:
                self.request(endpoint,{});state=self.wait_ai(endpoint)
            self.assertEqual(state['status'],'completed',state)
            prompt=json.loads(call.call_args.args[0])['messages'][0]['content'];self.assertIn('C语言（GCC / C11）',prompt)
            data=json.loads(prompt.split('以下为本次提交数据（索引从0开始）：\n')[1]);self.assertEqual(data['学生代码'],code);self.assertEqual(data['编程语言'],'C');self.assertNotIn('test_cases',json.dumps(data))
            if 'invalid c' in code:
                self.assertEqual(run['completed'],0);self.assertIn('error:',data['编译反馈']['diagnostics']);self.assertEqual(data['判题反馈'],[])
            if mode=='submit':
                self.assertNotIn('Python大整数',prompt)
                teacher_endpoint='/api/learning-records/'+run['submission_id']+'/analysis'
                with patch('demo.summaries.read_api_key',return_value='test-key'),patch('demo.summaries.call_deepseek',return_value=REPLY):
                    self.request(teacher_endpoint,{},'teacher-demo-1')
                    deadline=time.monotonic()+8
                    while self.request(teacher_endpoint,account='teacher-demo-1')['status'] in ACTIVE:
                        self.assertLess(time.monotonic(),deadline);time.sleep(.02)
            html,headers=self.request(endpoint+'/view');self.assertIn('C advice test only',html)
            html,headers=self.request(endpoint+'/download');self.assertEqual(html,HTML);self.assertIn('attachment',headers['Content-Disposition'])
            self.error(404,endpoint,{},'student-demo-2')


if __name__=='__main__':unittest.main()
