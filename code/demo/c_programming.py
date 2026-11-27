"""Compile once with GCC from PATH, then execute each case with bounded resources."""
import os
from pathlib import Path
import shutil
import tempfile

from .programming import LIMITS, bounded_process, judged_result, local_environment

COMPILE_LIMITS = {"seconds": 15, "memory_mb": 512, "file_bytes": 32 * 1024**2}
GCC_GUIDANCE = ("未找到 GCC。请安装 GCC，并将 gcc 所在的 bin 文件夹添加到用户或系统环境变量 Path，"
                "例如 C:\\msys64\\ucrt64\\bin；确认终端执行 gcc --version 成功后重启平台，再重新运行。")


class CompilerUnavailable(RuntimeError):
    pass


def compiler_path():
    # Read persisted Windows PATH too: desktop apps may retain an older environment.
    paths = [os.environ.get("PATH", "")]
    if os.name == "nt":
        import winreg
        for hive, name in ((winreg.HKEY_CURRENT_USER, "Environment"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(hive, name) as key:
                    value, _ = winreg.QueryValueEx(key, "Path")
                    if isinstance(value, str):
                        paths.append(os.path.expandvars(value))
            except OSError:
                continue
    for path in paths:
        # Empty PATH segments must not resolve a gcc executable from a writable working directory.
        for entry in path.split(os.pathsep):
            entry = entry.strip().strip('"')
            if not entry or not Path(entry).is_absolute():
                continue
            found = shutil.which(str(Path(entry) / ("gcc.exe" if os.name == "nt" else "gcc")))
            if found:
                return str(Path(found).resolve())
    raise CompilerUnavailable(GCC_GUIDANCE)


class CProgram:
    def __init__(self, code):
        self.compiler = compiler_path()
        self.code = code
        self.temporary = None

    def __enter__(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zhixue-c-")
        self.folder = Path(self.temporary.name)
        self.executable = self.folder / ("answer.exe" if os.name == "nt" else "answer")
        (self.folder / "main.c").write_text(self.code, encoding="utf-8")
        compiler_bin = str(Path(self.compiler).parent)
        system_bin = str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32") if os.name == "nt" else "/usr/bin:/bin"
        self.env = local_environment(self.folder, os.pathsep.join([compiler_bin, system_bin]))
        self.env["LC_ALL"] = "C"
        return self

    def compile(self):
        command = [self.compiler, "-std=c11", "-O0", "-Wall", "-Wextra", "-fdiagnostics-color=never",
                   "-finput-charset=UTF-8", "-fexec-charset=UTF-8", "main.c", "-o", str(self.executable), "-lm"]
        try:
            result = bounded_process(command, self.folder, self.env, seconds=COMPILE_LIMITS["seconds"],
                                     memory_mb=COMPILE_LIMITS["memory_mb"], max_processes=16,
                                     file_bytes=COMPILE_LIMITS["file_bytes"])
        except OSError as exc:
            raise CompilerUnavailable("GCC 无法启动。请检查 GCC 安装及环境变量 Path，重启平台后重试。") from exc
        if result["status"] == "runtime_error":
            result.update(status="compile_error", message="编译失败，请检查 C 代码")
        elif result["status"] == "accepted":
            if not self.executable.is_file():
                raise CompilerUnavailable("GCC 未生成可执行程序，请检查 GCC 安装及环境变量 Path。")
            result["message"] = "编译成功"
        else:
            result["message"] = {"time_limit":"编译超过 15 秒，已停止", "memory_limit":"编译内存超过 512 MB，已停止",
                                 "output_limit":"编译信息超过 64 KB，已停止"}.get(result["status"], result["message"])
        # A compiler diagnostic can include literal source text, but never hidden test input.
        diagnostic = (result["stderr"] or result["stdout"]).replace(str(self.folder), "<编译目录>")
        return {k: result[k] for k in ("status", "message", "seconds")} | {"diagnostics":diagnostic[:8192]}

    def run(self, case, *, seconds=None):
        # Fresh working directory for each input; only the compiled program is reused.
        with tempfile.TemporaryDirectory(prefix="case-", dir=self.folder) as name:
            folder = Path(name)
            input_file = folder / "input.txt"
            input_file.write_bytes(case["input"].encode("utf-8"))
            env = local_environment(folder, self.env["PATH"])
            env["LC_ALL"] = "C"
            with input_file.open("rb") as source:
                result = bounded_process([str(self.executable)], folder, env, stdin=source,
                                         seconds=seconds or LIMITS["seconds"], memory_mb=LIMITS["memory_mb"])
        return judged_result(result, case)

    def __exit__(self, *args):
        if self.temporary:
            self.temporary.cleanup()
