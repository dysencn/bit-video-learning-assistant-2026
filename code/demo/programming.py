"""Bounded local Python/C judging. This is not a hostile-code security sandbox."""
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"seconds": 3, "memory_mb": 256, "output_bytes": 65536, "code_bytes": 32768, "max_cases": 10}
LABELS = {"accepted": "通过", "wrong_answer": "输出不正确", "time_limit": "运行超时，已停止",
          "memory_limit": "内存超限，已停止", "output_limit": "输出超过 64 KB，已停止",
          "runtime_error": "运行错误", "system_error": "执行环境异常，请重试"}
LANGUAGES = {"python": "Python", "c": "C"}


def language_of(question):
    return question.get("language", question.get("type", "python"))


def advice_kind(run):
    if run.get("status") != "completed" or run.get("error"):
        return None
    if run.get("compilation", {}).get("status") in {"compile_error", "time_limit", "memory_limit", "output_limit"}:
        return "debug"
    if not run.get("results"):
        return None
    statuses = {r["status"] for r in run["results"]}
    if "system_error" in statuses:
        return None
    if statuses == {"accepted"} and run["completed"] == run["total"]:
        return "complexity"
    if statuses & {"wrong_answer", "time_limit", "runtime_error", "memory_limit", "output_limit"}:
        return "debug"
    return None


def normalize(value):
    # Preserve meaningful leading/interior spaces; tolerate line endings and trailing spaces.
    return "\n".join(line.rstrip(" \t") for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n")).rstrip("\n")


def validate_question(payload):
    language = language_of(payload)
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError("编程语言只支持 Python 或 C")
    def string(key, limit, required=True):
        value = payload.get(key, "")
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            label = {"title": "题目标题", "description": "题目描述"}.get(key, key)
            raise ValueError(f"请填写有效的{label}（最多 {limit} 字符）")
        return value
    title = string("title", 100)
    description = string("description", 5000)
    examples = payload.get("examples")
    cases = payload.get("test_cases")
    for name, items in [("示例", examples), ("判题用例", cases)]:
        if not isinstance(items, list) or not 1 <= len(items) <= LIMITS["max_cases"]:
            raise ValueError(f"{name}需要 1–10 组输入和输出")
        for item in items:
            if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or len(item[k].encode("utf-8")) > 8192 for k in ("input", "output")):
                raise ValueError(f"{name}的输入、输出必须是文本，每项最多 8 KB（允许空文本）")
    return {"id": uuid.uuid4().hex[:12], "type": language, "language": language, "title": title.strip(), "text": title.strip(),
            "description": description, "reference_code":string("reference_code",32768,False),
            "explanation":string("explanation",3000,False), "examples": [{k: c[k] for k in ("input", "output")} for c in examples],
            "test_cases": [{k: c[k] for k in ("input", "output")} for c in cases],
            "limits": dict(LIMITS)}


class WindowsJob:
    """Install kernel job limits before resuming a suspended interpreter."""
    def __init__(self, process, memory, max_processes=2):
        import ctypes as c
        from ctypes import wintypes as w
        self.c, self.w = c, w
        k = self.k = c.WinDLL("kernel32", use_last_error=True)
        class Basic(c.Structure):
            _fields_ = [("per_process", c.c_int64), ("per_job", c.c_int64), ("flags", w.DWORD),
                        ("min_ws", c.c_size_t), ("max_ws", c.c_size_t), ("active", w.DWORD),
                        ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]
        class IO(c.Structure):
            _fields_ = [(name, c.c_uint64) for name in ("ro", "wo", "oo", "rb", "wb", "ob")]
        class Extended(c.Structure):
            _fields_ = [("basic", Basic), ("io", IO), ("process_memory", c.c_size_t),
                        ("job_memory", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]
        k.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]; k.CreateJobObjectW.restype = w.HANDLE
        k.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.CreateIoCompletionPort.argtypes = [w.HANDLE, w.HANDLE, c.c_size_t, w.DWORD]
        k.CreateIoCompletionPort.restype = w.HANDLE
        k.GetQueuedCompletionStatus.argtypes = [w.HANDLE, c.POINTER(w.DWORD), c.POINTER(c.c_size_t), c.POINTER(c.c_void_p), w.DWORD]
        self.port = None
        self.memory_hit = False
        self.handle = k.CreateJobObjectW(None, None)
        if not self.handle:
            raise c.WinError(c.get_last_error())
        limits = Extended()
        # Kill on close, job/process memory cap; two processes allow the Windows venv launcher.
        limits.basic.flags = 0x2000 | 0x100 | 0x200 | 0x8 | 0x400
        limits.basic.active = max_processes
        limits.process_memory = limits.job_memory = memory
        try:
            self.port = k.CreateIoCompletionPort(w.HANDLE(-1), None, 0, 1)
            if not self.port:
                raise c.WinError(c.get_last_error())
            class CompletionPort(c.Structure):
                _fields_ = [("key", c.c_void_p), ("port", w.HANDLE)]
            port = CompletionPort(1, self.port)
            if not k.SetInformationJobObject(self.handle, 7, c.byref(port), c.sizeof(port)):
                raise c.WinError(c.get_last_error())
            if not k.SetInformationJobObject(self.handle, 9, c.byref(limits), c.sizeof(limits)) or not k.AssignProcessToJobObject(self.handle, w.HANDLE(int(process._handle))):
                raise c.WinError(c.get_last_error())
            class ThreadEntry(c.Structure):
                _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("tid", w.DWORD), ("pid", w.DWORD),
                            ("base", w.LONG), ("delta", w.LONG), ("flags", w.DWORD)]
            k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]; k.CreateToolhelp32Snapshot.restype = w.HANDLE
            k.Thread32First.argtypes = k.Thread32Next.argtypes = [w.HANDLE, c.POINTER(ThreadEntry)]
            k.OpenThread.argtypes = [w.DWORD, w.BOOL, w.DWORD]; k.OpenThread.restype = w.HANDLE
            k.ResumeThread.argtypes = [w.HANDLE]; k.ResumeThread.restype = w.DWORD
            snapshot = k.CreateToolhelp32Snapshot(4, 0)
            if snapshot == w.HANDLE(-1).value:
                raise c.WinError(c.get_last_error())
            resumed = False
            try:
                entry = ThreadEntry(); entry.size = c.sizeof(entry)
                more = k.Thread32First(snapshot, c.byref(entry))
                while more:
                    if entry.pid == process.pid:
                        handle = k.OpenThread(2, False, entry.tid)
                        if handle:
                            try:
                                resumed = k.ResumeThread(handle) != 0xffffffff
                            finally:
                                k.CloseHandle(handle)
                        break
                    more = k.Thread32Next(snapshot, c.byref(entry))
            finally:
                k.CloseHandle(snapshot)
            if not resumed:
                raise RuntimeError("无法启动受限判题进程")
        except BaseException:
            self.close()
            raise

    def kill(self):
        self.k.TerminateJobObject(self.handle, 1)

    def memory_exceeded(self):
        c, w = self.c, self.w
        message, key, overlapped = w.DWORD(), c.c_size_t(), c.c_void_p()
        while self.k.GetQueuedCompletionStatus(self.port, c.byref(message), c.byref(key), c.byref(overlapped), 0):
            if message.value in (9, 10):  # PROCESS_MEMORY_LIMIT / JOB_MEMORY_LIMIT
                self.memory_hit = True
        return self.memory_hit

    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle)
            self.handle = None
        if self.port:
            self.k.CloseHandle(self.port)
            self.port = None


def local_environment(folder, path=None):
    # Never pass API keys or other credentials to student code or the compiler.
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "SYSTEMDRIVE") if key in os.environ}
    env.update({"TEMP": str(folder), "TMP": str(folder), "TMPDIR": str(folder)})
    if path is not None:
        env["PATH"] = path
    return env


def bounded_process(command, folder, env, *, seconds, memory_mb, stdin=subprocess.DEVNULL,
                    max_processes=2, file_bytes=0):
    """Bound runtime, combined stdout/stderr and process-tree memory; never use a shell."""
    memory = memory_mb * 1024**2
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | 4  # CREATE_SUSPENDED
    elif os.name == "posix":
        kwargs["start_new_session"] = True
        # Resource limits survive exec; avoid preexec_fn in the threaded judge.
        setup = (f"import os,resource,sys;resource.setrlimit(resource.RLIMIT_AS,({memory},{memory}));"
                 f"resource.setrlimit(resource.RLIMIT_CPU,({int(seconds)+1},{int(seconds)+1}));"
                 f"resource.setrlimit(resource.RLIMIT_FSIZE,({file_bytes},{file_bytes}));"
                 "os.execv(sys.argv[1],sys.argv[1:])")
        command = [sys.executable, "-I", "-S", "-c", setup, *command]
    else:
        raise RuntimeError("当前系统没有可用的资源限制执行器")
    proc = subprocess.Popen(command, cwd=folder, env=env, stdin=stdin,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
    job = None
    buffers = [bytearray(), bytearray()]
    overflow = threading.Event()
    lock = threading.Lock()

    def read(pipe, index):
        while True:
            chunk = pipe.read(4096)
            if not chunk:
                break
            with lock:
                remaining = LIMITS["output_bytes"] - sum(map(len, buffers))
                buffers[index].extend(chunk[:max(0, remaining)])
                if len(chunk) > remaining:
                    overflow.set()

    readers = []
    started = time.monotonic()
    status = None
    memory_hit = False
    try:
        if os.name == "nt":
            job = WindowsJob(proc, memory, max_processes)
        for index, pipe in enumerate((proc.stdout, proc.stderr)):
            thread = threading.Thread(target=read, args=(pipe, index), daemon=True)
            thread.start(); readers.append(thread)
        while proc.poll() is None:
            if job and job.memory_exceeded():
                status = "memory_limit"; break
            if overflow.is_set():
                status = "output_limit"; break
            if time.monotonic() - started > seconds:
                status = "time_limit"; break
            time.sleep(.01)
    finally:
        # Also clean up descendants after normal parent exit or failed setup.
        if job:
            memory_hit = job.memory_exceeded()
            job.kill()
        elif os.name == "posix":
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        elif proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)
        for thread in readers: thread.join(timeout=5)
        proc.stdout.close(); proc.stderr.close()
        if job: job.close()
    output, error = [bytes(buf).decode("utf-8", errors="replace") for buf in buffers]
    if memory_hit: status = "memory_limit"
    elif overflow.is_set(): status = "output_limit"
    if status is None:
        if proc.returncode == 120 or "MemoryError" in error or (proc.returncode & 0xffffffff) in (0xc0000017, 0xc000012d):
            status = "memory_limit"
        else:
            status = "runtime_error" if proc.returncode else "accepted"
    return {"status": status, "message": LABELS[status], "stdout": output, "stderr": error,
            "seconds": round(time.monotonic() - started, 3)}


def judged_result(result, case):
    if result["status"] == "accepted" and normalize(result["stdout"]) != normalize(case["output"]):
        result.update(status="wrong_answer", message=LABELS["wrong_answer"])
    return {**result, "stdout":result["stdout"][:4096], "stderr":result["stderr"][-4096:]}


def run_case(code, case, *, seconds=None):
    executable = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not executable.is_file():
        raise RuntimeError("项目 .venv 不存在，请先运行 run.py 创建虚拟环境")
    with tempfile.TemporaryDirectory(prefix="zhixue-python-") as name:
        folder = Path(name)
        (folder / "main.py").write_text(code, encoding="utf-8")
        (folder / "input.txt").write_text(case["input"], encoding="utf-8")
        command = [str(executable), "-I", "-S", "-u", "-X", "utf8", str(ROOT / "demo" / "python_worker.py")]
        return judged_result(bounded_process(command, folder, local_environment(folder),
                             seconds=seconds or LIMITS["seconds"], memory_mb=LIMITS["memory_mb"]), case)


class ProgrammingManager:
    def __init__(self, store):
        self.store = store
        self.lock = threading.RLock()
        self.runs = {}
        self.active = set()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="code-judge")

    def start(self, user, course, question, code, mode):
        with self.lock:
            if user["id"] in self.active or len(self.active) >= 2:
                raise ValueError("已有判题任务正在运行，请等待完成后再试")
            # Finished responses are bounded in memory; formal submissions are persisted separately.
            for key in list(self.runs):
                if len(self.runs) < 100: break
                if self.runs[key]["status"] == "completed": del self.runs[key]
            # Freeze the executed problem, even if a teacher edits it while judging.
            question = deepcopy(question)
            language = language_of(question)
            if language == "c":
                from .c_programming import compiler_path
                compiler_path()  # Reject missing GCC before accepting or persisting a run.
            cases = question["examples"] if mode == "sample" else question["test_cases"]
            run = {"id": uuid.uuid4().hex, "owner_id": user["id"], "status": "running", "mode": mode,
                   "language": language, "stage": "compiling" if language == "c" else "running",
                   "completed": 0, "total": len(cases), "results": [], "question_id": question["id"],
                   "course_id": course["id"], "_code": code,
                   "_question": {k:deepcopy(question[k]) for k in ("title", "description", "examples")}}
            self.runs[run["id"]] = run
            self.active.add(user["id"])
            self.pool.submit(self.work, run, user, course, question, code, cases)
            return self.get(run["id"], user["id"])

    def get(self, run_id, owner):
        with self.lock:
            item = self.runs.get(run_id)
            if not item or item["owner_id"] != owner: return None
            return {**{k:v for k,v in item.items() if not k.startswith("_")},
                    "results": [dict(result) for result in item["results"]], "advice_kind":advice_kind(item)}

    def advice(self, run_id, owner):
        """Only the stored executed code and public problem/feedback may leave the server."""
        with self.lock:
            run = self.runs.get(run_id)
            if not run or run["owner_id"] != owner:
                return None
            kind = advice_kind(run)
            evidence = {"题目":deepcopy(run["_question"]), "学生代码":run["_code"],
                        "编程语言":LANGUAGES[run.get("language", "python")],
                        "运行方式":"公开示例" if run["mode"] == "sample" else "正式判题",
                        "总用例数":run["total"], "已执行用例数":run["completed"], "通过用例数":run.get("passed"),
                        "运行限制":dict(LIMITS), "判题反馈":deepcopy(run["results"])}
            if "compilation" in run:
                evidence["编译反馈"] = deepcopy(run["compilation"])
                evidence["编译标准"] = "GCC · C11 · -O0 -Wall -Wextra · UTF-8"
            return {"kind":kind, "evidence":evidence, "run":self.get(run_id, owner)}

    def work(self, run, user, course, question, code, cases):
        try:
            language = run["language"]
            if language == "c":
                from .c_programming import CProgram
                context = CProgram(code)
            else:
                context = nullcontext(None)
            with context as program:
                ready = True
                if program:
                    compilation = program.compile()
                    with self.lock:
                        run["compilation"] = compilation
                        run["stage"] = "running" if compilation["status"] == "accepted" else "compile_failed"
                    ready = compilation["status"] == "accepted"
                if ready:
                    for index, case in enumerate(cases):
                        result = program.run(case) if program else run_case(code, case)
                        result["case"] = index + 1
                        if run["mode"] == "sample":
                            result.update({"input": case["input"], "expected": case["output"]})
                        else:
                            # Hidden cases: never disclose input/expected/output (code can echo hidden input).
                            result.pop("stdout"); result.pop("stderr")
                        with self.lock:
                            run["results"].append(result); run["completed"] += 1
                        if result["status"] in {"time_limit", "output_limit", "memory_limit", "runtime_error"}: break
            passed = sum(r["status"] == "accepted" for r in run["results"])
            score = round(passed / len(cases) * 100)
            if run["mode"] == "submit":
                record = {"id": uuid.uuid4().hex[:12], "type": language, "language": language, "course_id": course["id"],
                          "chapter_id": question["chapter_id"], "question_id": question["id"], "code": code,
                          "student": user["name"], "student_id": user["id"],
                          "submitted_at": datetime.now(timezone.utc).isoformat(), "score": score,
                          "correct_count": int(passed == len(cases)), "total": 1,
                          "passed_cases": passed, "total_cases": len(cases), "results": list(run["results"]),
                          "question_snapshot": {k:question[k] for k in ("title", "description", "examples")},
                          "details": [{"question_id": question["id"], "text": question["title"],
                                       "correct": passed == len(cases), "knowledge_point_name": LANGUAGES[language] + " 编程"}]}
                if "compilation" in run:
                    record["compilation"] = deepcopy(run["compilation"])
                with self.store.lock:
                    self.store.data["submissions"].insert(0, record)
                    try:
                        self.store.save()
                    except Exception:
                        self.store.data["submissions"].remove(record)
                        raise
                try:
                    from .app import record_event as _record_event
                    with self.store.lock:
                        _record_event(self.store.data, user["id"], "code_submit", record["submitted_at"],
                                      course_id=course["id"], ref_id=record["id"], source="course")
                        self.store.save()
                except Exception:
                    # 事件写入失败不影响判题结果，提交记录已在上面保存。
                    pass
                with self.lock: run["submission_id"] = record["id"]
            with self.lock: run.update(score=score, passed=passed)
        except Exception as exc:
            from .c_programming import CompilerUnavailable
            message = (str(exc) if isinstance(exc, CompilerUnavailable) else
                       "判题执行或保存失败，请检查 GCC 安装、环境变量 Path 及数据目录后重试。" if run["language"] == "c" else
                       "判题执行或保存失败，请确认项目 .venv 可用后重试。")
            with self.lock: run["error"] = message
        finally:
            with self.lock:
                run["status"] = "completed"
                run["stage"] = "completed"
                self.active.discard(user["id"])

    def close(self):
        self.pool.shutdown(wait=True)
