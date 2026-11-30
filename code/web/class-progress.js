import {esc, icon, progressBar} from "/static/ui.js";
import {statusName} from "/static/teaching-courses.js";

function metric(label, data, unit, empty) {
  const hasData = data.value !== null;
  return `<div class="class-progress-metric">
    <div class="class-progress-metric-heading"><span>${esc(label)}</span><b>${hasData ? `${data.value}%` : "—"}</b></div>
    ${hasData ? `${progressBar(data.value, label)}<small>${data.numerator} / ${data.denominator} ${unit}</small>` : `<small>${esc(empty)}</small>`}
  </div>`;
}

function classRow(item) {
  const empty = item.status === "draft" ? "等待发布" : item.student_count ? "" : "暂无学生";
  return `<article class="class-progress-row">
    <div class="class-progress-summary">
      <div class="class-progress-identity">
        <div><h2>${esc(item.teaching_class || "默认教学班")}</h2><span class="tag ${item.status === "published" ? "published" : "neutral"}">${esc(statusName(item.status))}</span></div>
        <p class="muted">${esc(item.term || "未设置学期")} · ${item.student_count} 人</p>
      </div>
      ${metric("章节练习覆盖率", item.practice, "人次", empty || "暂无可练习章节")}
      ${metric("作业提交率", item.assignments, "份", empty || "暂无已开放作业")}
    </div>
    ${item.chapters.length ? `<details class="class-progress-chapters">
      <summary>章节明细</summary>
      <div class="class-progress-chapter-list">${item.chapters.map(chapter => metric(chapter.title, chapter, "人", "暂无学生")).join("")}</div>
    </details>` : ""}
  </article>`;
}

export async function classProgressPage(ctx) {
  const {api, href, layout, params, root, tell, user} = ctx;
  if (user.role !== "teacher") throw new Error("请使用教师账号查看教学班进度");
  const id = params.get("course");
  if (!id) throw new Error("请从课程与作业打开班级进度");
  const data = await api(`/api/courses/${encodeURIComponent(id)}/class-progress`);
  const classes = data.classes.sort((a,b) => (b.term || "").localeCompare(a.term || "", "zh-CN")
    || (a.teaching_class || "").localeCompare(b.teaching_class || "", "zh-CN", {numeric:true}));
  const terms = [...new Set(classes.map(item => item.term || ""))];
  const selected = terms.indexOf(params.get("term"));
  layout(`<div class="page-heading class-progress-heading">
    <div><h1>教学班进度</h1><p class="muted">${esc([data.title, data.course_code].filter(Boolean).join(" · "))}</p></div>
    <div class="actions"><a class="secondary small" href="${esc(href("teaching"))}">返回课程与作业</a>
    <button class="ghost small" type="button" id="class-progress-refresh">${icon("refresh")}刷新</button></div>
    </div>
    ${terms.length > 1 ? `<div class="class-progress-filter"><label>学期<select id="class-progress-term">
      <option value="-1">全部学期</option>${terms.map((term,index) => `<option value="${index}" ${index === selected ? "selected" : ""}>${esc(term || "未设置学期")}</option>`).join("")}
    </select></label></div>` : ""}
    <div class="class-progress-list" id="class-progress-list" aria-live="polite"></div>
    <details class="class-progress-method"><summary>统计口径</summary>
      <p class="muted">按当前班级名单统计。章节练习覆盖率以有可用练习的章节为范围，每人每章计一次。作业提交率以已开放的作业为范围，每人每份作业计一次。</p>
    </details>`, "教学班进度");

  const filter = root.querySelector("#class-progress-term");
  function renderRows() {
    const term = terms[Number(filter?.value ?? -1)];
    const rows = term === undefined ? classes : classes.filter(item => (item.term || "") === term);
    root.querySelector("#class-progress-list").innerHTML = rows.map(classRow).join("");
  }
  if (filter) filter.onchange = () => {
    const term = terms[Number(filter.value)];
    const url = new URL(location.href);
    if (term === undefined) { params.delete("term"); url.searchParams.delete("term"); }
    else { params.set("term", term); url.searchParams.set("term", term); }
    history.replaceState(null, "", url);
    renderRows();
  };
  const refresh = root.querySelector("#class-progress-refresh");
  refresh.onclick = async () => {
    refresh.disabled = true;
    try {
      await classProgressPage(ctx);
      root.querySelector("#class-progress-refresh")?.focus({preventScroll:true});
    } catch (error) { tell(error.message); }
    finally { refresh.disabled = false; }
  };
  renderRows();
}
