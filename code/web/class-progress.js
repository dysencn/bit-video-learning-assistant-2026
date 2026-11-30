import {esc, icon, progressBar, resourceKinds} from "/static/ui.js";
import {statusName} from "/static/teaching-courses.js";

const dateLabel = new Intl.DateTimeFormat("zh-CN", {month:"numeric", day:"numeric", timeZone:"UTC"});
const percent = value => value === null ? "—" : `${value}%`;

function metric(label, data, unit, empty) {
  const hasData = data.value !== null;
  return `<div class="class-progress-metric">
    <div class="class-progress-metric-heading"><span>${esc(label)}</span><b>${percent(data.value)}</b></div>
    ${hasData ? `${progressBar(data.value, label)}<small>${data.numerator} / ${data.denominator} ${unit}</small>` : `<small>${esc(empty)}</small>`}
  </div>`;
}

function teachingProgress(item, weekLabel) {
  const {recorded, chapter_titles:chapters, cumulative} = item.weekly;
  return `<div class="class-progress-teaching">
    <div class="class-progress-metric-heading"><span>累计教学进度</span>
      <b>${cumulative.value === null ? "—" : `${cumulative.numerator} / ${cumulative.denominator} 章`}</b></div>
    ${cumulative.value === null ? "" : progressBar(cumulative.value, "累计教学进度")}
    <div class="class-progress-week-heading"><strong>${weekLabel}</strong>
      ${item.own && item.status !== "archived" ? `<button class="secondary small" type="button" data-teaching-week="${esc(item.course_id)}" aria-haspopup="dialog">${recorded ? "编辑章节" : "登记章节"}</button>` : ""}
    </div>
    ${chapters.length ? `<ul class="class-progress-chips">${chapters.map(title => `<li>${esc(title)}</li>`).join("")}</ul>`
      : `<p class="muted">${recorded ? "当周未授课" : "尚未登记"}</p>`}
  </div>`;
}

function resourcesSummary(resources) {
  const kinds = [...new Set([...resourceKinds, ...Object.keys(resources.by_kind)])];
  return `<div class="class-progress-resources">
    <div class="class-progress-metric-heading"><span>已添加资料</span><b>${resources.total} 份</b></div>
    <ul class="class-progress-chips">${kinds.map(kind => `<li>${esc(kind)} <strong>${resources.by_kind[kind] ?? 0}</strong></li>`).join("")}</ul>
    ${resources.linked_pdfs ? `<p class="muted">已关联 PDF ${resources.linked_pdfs} 份</p>` : ""}
  </div>`;
}

function classRow(item, weekLabel) {
  const empty = item.status === "draft" ? "等待发布" : item.student_count ? "" : "暂无学生";
  return `<article class="class-progress-row${item.own ? " is-owned" : ""}">
    <div class="class-progress-summary">
      <div class="class-progress-identity">
        <div><h2>${esc(item.teaching_class || "默认教学班")}</h2>${item.own ? '<span class="tag published">本人授课</span>' : ""}</div>
        <p class="muted">${esc([item.teacher, item.term || "未设置学期", item.own ? `${item.student_count} 人` : ""].filter(Boolean).join(" · "))}</p>
        ${item.status !== "published" ? `<span class="tag neutral">${esc(statusName(item.status))}</span>` : ""}
      </div>
      ${teachingProgress(item, weekLabel)}${resourcesSummary(item.resources)}
    </div>
    ${item.own ? `<details class="class-progress-chapters">
      <summary><span>学生练习与作业</span><span class="class-progress-student-totals">
        <span>练习覆盖 <b>${percent(item.practice.value)}</b></span><span>作业提交 <b>${percent(item.assignments.value)}</b></span>
      </span></summary>
      <div class="class-progress-student">
        ${metric("章节练习覆盖率", item.practice, "人次", empty || "暂无可练习章节")}
        ${metric("作业提交率", item.assignments, "份", empty || "暂无已开放作业")}
      </div>
      ${item.chapters.length ? `<div class="class-progress-chapter-list">${item.chapters.map(chapter => metric(chapter.title, chapter, "人", "暂无学生")).join("")}</div>` : ""}
    </details>` : ""}
  </article>`;
}

export async function classProgressPage(ctx) {
  const {api, href, layout, params, root, tell, user} = ctx;
  if (user.role !== "teacher") throw new Error("请使用教师账号查看教学班进度");
  const id = params.get("course");
  if (!id) throw new Error("请从课程与作业打开班级进度");
  const data = await api(`/api/courses/${encodeURIComponent(id)}/class-progress?${new URLSearchParams({week_start:params.get("week_start") || ""})}`);
  const classes = [...data.classes.map(item => ({...item, own:true})), ...data.peer_classes]
    .sort((a,b) => (b.term || "").localeCompare(a.term || "", "zh-CN") || Number(Boolean(b.own)) - Number(Boolean(a.own))
    || (a.teaching_class || "").localeCompare(b.teaching_class || "", "zh-CN", {numeric:true}));
  const terms = [...new Set(classes.map(item => item.term || ""))];
  const selected = terms.indexOf(params.get("term"));
  const isCurrentWeek = data.week_start === data.current_week;
  const weekLabel = isCurrentWeek ? "本周教学章节" : "当周教学章节";
  const range = [data.week_start, data.week_end].map(day => dateLabel.format(new Date(`${day}T00:00:00Z`))).join("至");
  const currentUrl = new URL(location.href);
  currentUrl.searchParams.delete("week_start");
  layout(`<div class="page-heading class-progress-heading">
    <div><h1>教学班进度</h1><p class="muted">${esc([data.title, data.course_code].filter(Boolean).join(" · "))}</p></div>
    <div class="actions"><a class="secondary small" href="${esc(href("teaching"))}">返回课程与作业</a>
    <button class="ghost small" type="button" id="class-progress-refresh">${icon("refresh")}刷新</button></div>
    </div>
    <div class="class-progress-filter">
      <div class="class-progress-week-picker"><label>教学周<input id="class-progress-week" type="date" value="${esc(data.week_start)}"></label>
        <span class="muted">${esc(range)}</span>${isCurrentWeek ? "" : `<a class="text-link" href="${esc(currentUrl.pathname + currentUrl.search)}">回到本周</a>`}</div>
      ${terms.length > 1 ? `<label>学期<select id="class-progress-term">
      <option value="-1">全部学期</option>${terms.map((term,index) => `<option value="${index}" ${index === selected ? "selected" : ""}>${esc(term || "未设置学期")}</option>`).join("")}
      </select></label>` : ""}
    </div>
    <div class="class-progress-list" id="class-progress-list" aria-live="polite"></div>
    <details class="class-progress-method"><summary>统计口径</summary>
      <p class="muted">累计教学进度统计截至所选周登记的章节，同一章节计一次。资料按当前班级已添加的条目统计。学生数据按当前名单统计，章节练习每人每章计一次，作业按已开放的作业每人每份计一次。</p>
    </details>
    <dialog class="platform-dialog teaching-week-dialog" id="teaching-week-dialog" aria-labelledby="teaching-week-title">
      <form id="teaching-week-form">
        <h2 id="teaching-week-title">登记教学章节</h2><p id="teaching-week-context"></p>
        <fieldset><legend>${weekLabel}</legend><div id="teaching-week-chapters"></div></fieldset>
        <p>当周未授课可以留空保存。</p><p id="teaching-week-error" role="alert" hidden></p>
        <div class="actions"><button class="ghost" id="teaching-week-cancel" type="button">取消</button><button class="primary" type="submit">保存</button></div>
      </form>
    </dialog>`, "教学班进度");

  const filter = root.querySelector("#class-progress-term");
  const weekInput = root.querySelector("#class-progress-week");
  const list = root.querySelector("#class-progress-list");
  function renderRows() {
    const term = terms[Number(filter?.value ?? -1)];
    const rows = term === undefined ? classes : classes.filter(item => (item.term || "") === term);
    list.innerHTML = rows.map(item => classRow(item, weekLabel)).join("");
  }
  weekInput.onchange = () => {
    if (!weekInput.value) { weekInput.value = data.week_start; return; }
    const url = new URL(location.href);
    url.searchParams.set("week_start", weekInput.value);
    location.href = url;
  };
  if (filter) filter.onchange = () => {
    const term = terms[Number(filter.value)];
    const url = new URL(location.href);
    if (term === undefined) { params.delete("term"); url.searchParams.delete("term"); }
    else { params.set("term", term); url.searchParams.set("term", term); }
    history.replaceState(null, "", url);
    currentUrl.search = url.search;
    currentUrl.searchParams.delete("week_start");
    const currentLink = root.querySelector(".class-progress-week-picker a");
    if (currentLink) currentLink.href = currentUrl.pathname + currentUrl.search;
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
  const dialog = root.querySelector("#teaching-week-dialog");
  const form = root.querySelector("#teaching-week-form");
  const save = form.querySelector('[type="submit"]');
  const cancel = root.querySelector("#teaching-week-cancel");
  const errorText = root.querySelector("#teaching-week-error");
  let editing;
  list.onclick = event => {
    const button = event.target.closest("[data-teaching-week]");
    if (!button) return;
    editing = classes.find(item => item.own && item.course_id === button.dataset.teachingWeek);
    const selected = new Set(editing.weekly.chapter_ids);
    root.querySelector("#teaching-week-context").textContent = `${editing.teaching_class || "默认教学班"} · ${range}`;
    root.querySelector("#teaching-week-chapters").innerHTML = editing.teaching_chapters.map(chapter =>
      `<label><input type="checkbox" name="chapter_ids" value="${esc(chapter.id)}" ${selected.has(chapter.id) ? "checked" : ""}><span>${esc(chapter.title)}</span></label>`).join("");
    errorText.hidden = true;
    dialog.showModal();
  };
  cancel.onclick = () => dialog.close();
  dialog.oncancel = event => { if (save.disabled) event.preventDefault(); };
  form.onsubmit = async event => {
    event.preventDefault();
    if (save.disabled) return;
    const classId = editing.course_id;
    const chapter_ids = new FormData(form).getAll("chapter_ids");
    save.disabled = cancel.disabled = true;
    errorText.hidden = true;
    try {
      editing.weekly = await api(`/api/courses/${encodeURIComponent(classId)}/teaching-weeks/${data.week_start}`, {
        method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify({chapter_ids}),
      });
      dialog.close();
      renderRows();
      list.querySelector(`[data-teaching-week="${CSS.escape(classId)}"]`)?.focus({preventScroll:true});
      tell("教学章节已保存");
    } catch (error) {
      errorText.textContent = error.message;
      errorText.hidden = false;
    } finally { save.disabled = cancel.disabled = false; }
  };
  renderRows();
}
