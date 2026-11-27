"""One-time C practice course for the demo teacher, preserving subsequent teacher edits."""
from datetime import datetime, timezone

from .demo_catalog import question
from .enrollments import replace_roster
from .programming import validate_question

COURSE_ID = "course-c-demo"


def c_course(teacher):
    now = datetime.now(timezone.utc).isoformat()
    course = {"id":COURSE_ID, "title":"C语言程序设计", "teacher":teacher["name"], "teacher_id":teacher["id"],
              "course_code":"C101", "teaching_class":"软件工程 01班", "term":"2026年秋季",
              "description":"从标准输入输出、条件与循环到数组，学习 C11 基础，并用 GCC 在本机编译、运行和自动判题。",
              "status":"published", "created_at":now, "updated_at":now, "major_ids":["m-soft"],
              "category":"c", "demo":True, "level":"零基础", "duration":"约 3 小时",
              "chapters":[{"id":"c-ch-1", "title":"初识 C 与输入输出", "order":1},
                          {"id":"c-ch-2", "title":"条件判断与循环", "order":2},
                          {"id":"c-ch-3", "title":"数组与简单算法", "order":3}],
              "knowledge_points":[{"id":"c-kp-io", "name":"C 标准输入输出"},
                                  {"id":"c-kp-flow", "name":"条件与循环"},
                                  {"id":"c-kp-array", "name":"数组与遍历"}],
              "resources":[
                  {"id":"c-res-io", "chapter_id":"c-ch-1", "name":"讲义：C 程序与标准输入输出", "kind":"图文讲义", "job_id":None,
                   "content":"C 程序通常从 int main(void) 开始执行，用 #include <stdio.h> 引入输入输出函数。语句末尾需要分号，代码块使用花括号。\nscanf 读取变量时需要传入变量地址，如 &n；int 对应 %d，long long 对应 %lld。应检查 scanf 的返回值。printf 输出答案，\\n 表示换行。\n本平台使用 GCC 按 C11 标准编译。先运行示例检查输入输出，再提交隐藏用例判题；只输出题目要求的答案，不输出提示语。",
                   "code":"#include <stdio.h>\nint main(void) {\n    int n;\n    if (scanf(\"%d\", &n) != 1) return 1;\n    printf(\"%d\\n\", n * 2);\n    return 0;\n}"},
                  {"id":"c-res-flow", "chapter_id":"c-ch-2", "name":"讲义：选择结构与循环累加", "kind":"图文讲义", "job_id":None,
                   "content":"if / else 根据条件选择分支，相等比较用 ==，赋值用 =。判断奇偶可检查 n % 2 是否为零。\nfor 循环依次执行初始化、条件判断、循环体、变量更新；while 循环也必须确保条件能够改变。累计结果应先初始化。\n循环求和时注意整数范围，可用 long long 保存累计值，并用 %lld 输出。出现超时可检查是否遗漏循环变量更新，再使用 AI Debug 分析。",
                   "code":"#include <stdio.h>\nint main(void) {\n    for (int i = 1; i <= 3; i++) {\n        printf(\"%d\\n\", i);\n    }\n    return 0;\n}"},
                  {"id":"c-res-array", "chapter_id":"c-ch-3", "name":"讲义：数组下标与遍历求值", "kind":"图文讲义", "job_id":None,
                   "content":"数组下标从 0 开始，长度为 n 的数组有效下标是 0 到 n-1。读取数据前需确认题目的最大长度，避免越界。\n寻找最大值时用第一个实际输入的元素初始化，不能一律从零开始，否则全负数会出错。只求最大值也可以逐个读取并更新，不必保存整个数组。\n依次处理 n 个数通常需要 O(n) 时间；只保留当前最大值时额外空间为 O(1)，保存所有数据时为 O(n)。提交通过后可查看 AI 时间、空间复杂度分析。",
                   "code":"#include <stdio.h>\nint main(void) {\n    int values[3] = {2, 4, 6};\n    for (int i = 0; i < 3; i++) printf(\"%d\\n\", values[i]);\n    return 0;\n}"}],
              "questions":[
                  question("c-q1", "c-ch-1", "c-kp-io", "C 程序的入口函数通常是？", ["main", "start", "print", "input"], 0, "程序从 main 函数开始执行。"),
                  question("c-q2", "c-ch-1", "c-kp-io", "已声明 int n，正确读取一个整数的语句是？", ['scanf("%d", &n);','scanf("%d", n);','input(n);','printf("%d", n);'], 0, "scanf 需要变量的地址，int 对应 %d。"),
                  question("c-q3", "c-ch-2", "c-kp-flow", "判断整数 n 是偶数的条件是？", ["n % 2 == 0", "n / 2 == 0", "n % 2 = 0", "n == 2"], 0, "偶数对 2 取余为零，相等比较使用 ==。"),
                  question("c-q4", "c-ch-2", "c-kp-flow", "for (int i=0; i<3; i++) 的循环体执行几次？", ["2", "3", "4", "无限次"], 1, "i 依次为 0、1、2，共执行三次。"),
                  question("c-q5", "c-ch-3", "c-kp-array", "int a[5] 的最后一个合法元素是？", ["a[5]", "a[4]", "a[6]", "a[-1]"], 1, "下标从 0 开始，最后一个下标为 4。"),
                  question("c-q6", "c-ch-3", "c-kp-array", "逐个读取 n 个整数并维护一个最大值，时间与额外空间复杂度是？", ["O(1)、O(n)", "O(n)、O(1)", "O(n²)、O(n)", "O(log n)、O(1)"], 1, "每个整数处理一次，只保存当前最大值。")],
              "programming_questions":[]}
    definitions = [
        ("hello", "c-ch-1", "输出 Hello, C!", "无输入。输出一行 Hello, C!，注意大小写、空格和标点。", [("", "Hello, C!\n")], []),
        ("sum", "c-ch-1", "两个整数之和", "输入：一行两个整数 a、b（-1000000 ≤ a,b ≤ 1000000）。\n输出：a+b 的值。", [("2 3\n","5\n"),("-8 1\n","-7\n")], [("0 0\n","0\n"),("1000000 1000000\n","2000000\n"),("-1000000 1000000\n","0\n")]),
        ("parity", "c-ch-2", "奇偶判断", "输入：一个整数 n（-1000000 ≤ n ≤ 1000000）。\n输出：偶数输出 even，奇数输出 odd。", [("4\n","even\n"),("7\n","odd\n")], [("0\n","even\n"),("-3\n","odd\n"),("-8\n","even\n")]),
        ("accumulate", "c-ch-2", "从 1 累加到 n", "输入：整数 n（0 ≤ n ≤ 100000）。\n输出：1+2+…+n，n=0 时输出 0。结果可能超出 32 位 int，请选择合适类型。", [("5\n","15\n"),("0\n","0\n")], [("1\n","1\n"),("100\n","5050\n"),("100000\n","5000050000\n")]),
        ("maximum", "c-ch-3", "求一组整数的最大值", "输入：第一行整数 n（1 ≤ n ≤ 1000）；第二行 n 个整数（-1000000 到 1000000）。\n输出：这组整数的最大值，注意全负数和只有一个数的情况。", [("5\n3 1 9 2 7\n","9\n"),("3\n-8 -2 -5\n","-2\n")], [("1\n-9\n","-9\n"),("4\n2 2 2 2\n","2\n"),("3\n0 1000000 -1000000\n","1000000\n")])]
    for key, chapter, title, description, examples, hidden in definitions:
        pairs = lambda rows:[{"input":source, "output":expected} for source,expected in rows]
        item = validate_question({"language":"c", "title":title, "description":description + "\n请使用 C11，从标准输入读取，只输出答案，不输出提示语。",
                                  "examples":pairs(examples), "test_cases":pairs(examples + hidden)})
        item.update(id="c-demo-"+key, chapter_id=chapter, demo=True)
        course["programming_questions"].append(item)
    return course


def seed_c_course(data, users):
    if data.get("demo_c_programming_version") == 1:
        return False
    teacher = next((u for u in users if u["id"] == "teacher-demo-1" and u["role"] == "teacher"), None)
    if not teacher:
        return False
    # Stable IDs and a migration marker mean edits, removals and roster changes survive restarts.
    if not any(c["id"] == COURSE_ID for c in data["courses"]):
        course = c_course(teacher)
        data["courses"].append(course)
        students = [u for u in users if u["role"] == "student"]
        ids = [u["id"] for u in students if u["id"] in {"student-demo-1", "student-demo-4", "student-demo-8"}
               and u.get("major_id") == "m-soft"]
        replace_roster(data, course, students, ids)
    data["demo_c_programming_version"] = 1
    return True
