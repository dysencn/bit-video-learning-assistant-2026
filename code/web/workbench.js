import {esc, icon, number, assignmentSubmissionText} from "/static/ui.js";
import {dashboardPlan} from "/static/learning-plan.js";

const dateTime = new Intl.DateTimeFormat("zh-CN", {month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit"});
const courseIcons = {python:"code", c:"code", web:"browser", "deep-learning":"network", "machine-learning":"network"};

function illustration() {
  return `<svg class="workbench-illustration" viewBox="0 0 180 75" aria-hidden="true" fill="none">
    <path d="M8 53h28l15-16m91 14h19l10-10" stroke="currentColor" opacity=".42" stroke-dasharray="4 4"/>
    <rect class="workbench-art-back" x="41" y="14" width="82" height="48" rx="10" transform="rotate(-10 82 38)"/>
    <rect class="workbench-art-front" x="61" y="12" width="84" height="50" rx="10"/>
    <path d="M74 27h33m-33 10h24m-24 10h17m17-5 7 6 15-19" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
    <circle cx="10" cy="53" r="3" fill="currentColor"/><circle cx="171" cy="40" r="3" fill="currentColor" opacity=".7"/>
  </svg>`;
}

function metrics(ctx, teacher, courses, overview, assignments, due) {
  const items = teacher
    ? [[courses.length,"我的教学班","book","#workbench-classes"],
      [overview.student_count,"班级学生","user","records"],
      [overview.submission_count,"课程作答","check","#workbench-activity"],
      [number(overview.average_score),"平均成绩","chart","records"]]
    : [[courses.length,"我的课程","book","#workbench-classes"],
      [assignments.length,"待完成作业","check","#workbench-assignments"],
      [due,"今日待复习","review","review-center",{tab:"today"}],
      [number(overview.average_score),"平均成绩","chart","learning-center"]];
  return `<div class="workbench-metrics" role="group" aria-label="${teacher ? "教学概况" : "学习概况"}">${items.map(([value,label,graphic,target,extras]) => {
    const content = `<span class="workbench-icon">${icon(graphic)}</span><span class="workbench-metric-copy"><b>${value}</b><span>${label}</span></span>`;
    return target.startsWith("#") ? `<a class="workbench-metric" href="${target}">${content}</a>`
      : ctx.link(target, content, "workbench-metric", extras);
  }).join("")}</div>`;
}

function coursePanel(ctx, courses, entries, teacher, resume) {
  const status = {published:"已发布", draft:"草稿", archived:"已归档"};
  const order = {published:0, draft:1, archived:2};
  const sorted = [...courses].sort((a,b) => teacher ? order[a.status] - order[b.status]
    : Number(b.id === resume?.id) - Number(a.id === resume?.id));
  const rows = sorted.map(course => {
    const submissions = entries.get(course.id) || [];
    const chapterIds = new Set(submissions.flatMap(record => [record.chapter_id, ...(record.details || []).map(detail => detail.chapter_id)]));
    const completed = course.chapters.filter(chapter => chapterIds.has(chapter.id)).length;
    const details = teacher ? [course.teaching_class, course.term].filter(Boolean).join(" · ") : course.teacher;
    const progress = teacher
      ? `<span class="tag ${course.status === "published" ? "published" : "neutral"}">${status[course.status] || "草稿"}</span>`
      : `<span class="workbench-course-progress">已练习 ${completed} / ${course.chapters.length} 章
        <progress max="${Math.max(1, course.chapters.length)}" value="${completed}" aria-label="${esc(course.title)}章节练习进度"></progress></span>`;
    return `<li class="workbench-course"><span class="workbench-icon">${icon(courseIcons[course.category] || "book")}</span>
      <div class="workbench-row-copy"><b>${esc(course.title)}</b>${details ? `<small>${esc(details)}</small>` : ""}</div>
      <div class="workbench-course-actions">${progress}${ctx.link(teacher ? "edit-course" : "course",
        teacher ? (course.status === "archived" ? "查看归档" : "管理") : "进入课程",
        "secondary small", {course:course.id})}</div></li>`;
  });
  const count = 4;
  const more = rows.length - count;
  return `<section class="workbench-panel workbench-classes" id="workbench-classes" aria-labelledby="workbench-classes-title">
    <div class="workbench-panel-head"><h2 id="workbench-classes-title">${teacher ? "我的教学班" : "我的课程"}</h2>
    ${teacher ? ctx.link("teaching", "课程管理", "text-link") : ""}</div>
    ${rows.length ? `<ul class="workbench-list">${rows.slice(0,count).join("")}</ul>` : `<p class="workbench-empty">${teacher ? "暂无教学班。" : "暂无可学习的课程，请联系任课教师。"}</p>`}
    ${more > 0 ? `<details class="workbench-disclosure" data-workbench-details="classes"><summary>${teacher ? "其余教学班" : "其余课程"} <span>${more}</span></summary>
    <ul class="workbench-list">${rows.slice(count).join("")}</ul></details>` : ""}</section>`;
}

function submissionDeadline(item) {
  const deadline = Date.parse(item.state === "late" && item.close_at ? item.close_at : item.due_at);
  return Number.isFinite(deadline) ? deadline : Infinity;
}

function assignmentPanel(ctx, assignments) {
  const rows = [...assignments].sort((a,b) => submissionDeadline(a) - submissionDeadline(b))
    .map(item => {
      const deadline = submissionDeadline(item);
      const timing = Number.isFinite(deadline) ? `${item.state === "late" && !item.close_at ? "原截止" : "截止"} ${dateTime.format(deadline)}` : "未设截止时间";
      return `<li class="workbench-assignment">
        <div class="workbench-row-copy"><b>${esc(item.title)}</b><small>${esc(item.course_name)}</small>
          <span class="workbench-row-meta">${item.state === "late" ? '<span class="tag attention">迟交中</span>' : ""}${timing} · ${assignmentSubmissionText(item)}</span>
        </div>${ctx.link("assignment", item.attempts ? "继续作答" : "去完成", "secondary small", {assignment:item.id})}</li>`;
    });
  return `<section class="workbench-panel" id="workbench-assignments" aria-labelledby="workbench-assignments-title">
    <div class="workbench-panel-head"><h2 id="workbench-assignments-title">待完成作业</h2>${ctx.link("assignments", "全部作业", "text-link")}</div>
    ${rows.length ? `<ul class="workbench-list">${rows.slice(0,3).join("")}</ul>` : '<p class="workbench-empty">暂无待完成作业。</p>'}
    ${rows.length > 3 ? `<details class="workbench-disclosure" data-workbench-details="upcoming-assignments"><summary>其余待完成作业 <span>${rows.length - 3}</span></summary>
    <ul class="workbench-list">${rows.slice(3).join("")}</ul></details>` : ""}</section>`;
}

function noticesPanel(ctx, notices) {
  const rows = notices.slice(0,2).map(item => `<details class="workbench-disclosure workbench-notice" data-workbench-details="notice-${esc(item.id)}">
    <summary><span class="workbench-row-copy"><b>${esc(item.title)}</b><small>${esc(item.course_name)}</small></span>
    ${item.pinned ? '<span class="tag attention">置顶</span>' : !item.read ? '<span class="tag neutral">未读</span>' : ""}</summary>
    <p>${esc(item.body)}</p>
    ${item.knowledge_review ? ctx.link("knowledge-review", item.knowledge_review.completed ? "查看复习结果" : "开始复习", "text-link", {announcement:item.id}) : ""}
    </details>`).join("");
  return `<section class="workbench-panel" aria-labelledby="workbench-notices-title">
    <div class="workbench-panel-head"><h2 id="workbench-notices-title">最新公告</h2>${ctx.link("announcements", "全部公告", "text-link")}</div>
    ${rows || '<p class="workbench-empty">暂无公告。</p>'}</section>`;
}

function studentHistory(ctx, logs) {
  const groups = [["自主练习","practice",logs.filter(item => !item.assignment_id)],["作业记录","assignments",logs.filter(item => item.assignment_id)]];
  return `<section class="workbench-panel workbench-records" aria-labelledby="workbench-history-title">
    <div class="workbench-panel-head"><h2 id="workbench-history-title">最近学习记录</h2></div>
    ${groups.map(([label,tab,items]) => `<details class="workbench-disclosure" data-workbench-details="${tab}"><summary><b>${label}</b></summary>
      ${ctx.recordList(items.slice(0,5))}<div class="workbench-record-link">${ctx.link("learning-center", "全部" + label, "text-link", {tab})}</div></details>`).join("")}</section>`;
}

export function renderWorkbench(ctx, {courses, logs, extra, assignments, inbox, plan, due}) {
  const expanded = new Set([...ctx.root.querySelectorAll("[data-workbench-details][open]")]
    .map(section => section.dataset.workbenchDetails));
  const teacher = ctx.user.role === "teacher";
  const title = `${ctx.user.name}的工作台`;
  const open = assignments.filter(item => item.can_start);
  const entries = new Map(courses.map(course => [course.id, []]));
  for (const record of logs) entries.get(record.course_id)?.push(record);
  const recentCourseId = logs.find(record => entries.has(record.course_id))?.course_id;
  const resume = teacher ? null : courses.find(course => course.id === recentCourseId) || courses[0];
  const mainAction = teacher ? ctx.link("new-course", `${icon("plus")}新建教学班`, "primary")
    : resume ? ctx.link("course", `${icon("book")}继续学习`, "secondary", {course:resume.id}) : "";
  const classes = coursePanel(ctx, courses, entries, teacher, resume);
  ctx.layout(`<div class="workbench">
    <header class="workbench-heading"><h1>${esc(title)}</h1><div class="workbench-entry">
      ${illustration()}${mainAction}<button id="refresh" type="button" class="ghost small" aria-label="刷新工作台" title="刷新工作台">${icon("refresh")}</button></div></header>
    ${metrics(ctx, teacher, courses, teacher ? extra.overview : extra.profile, open, due)}
    ${teacher ? `<div class="workbench-grid workbench-teacher">${classes}
      <section class="workbench-panel workbench-records" id="workbench-activity" aria-labelledby="workbench-activity-title">
      <div class="workbench-panel-head"><h2 id="workbench-activity-title">最近提交</h2>${ctx.link("records", "学情总览", "text-link")}</div>
      ${ctx.recordList(logs.slice(0,4),true)}</section></div>`
      : `<div class="workbench-grid workbench-student">${dashboardPlan(plan, ctx.link, due)}
      <div class="workbench-stack">${classes}${noticesPanel(ctx, inbox.items || [])}</div>
      ${assignmentPanel(ctx, open)}${studentHistory(ctx, logs)}</div>`}
    </div>`, title);
  for (const section of ctx.root.querySelectorAll("[data-workbench-details]")) {
    section.open = expanded.has(section.dataset.workbenchDetails);
  }
}
