import {esc} from '/static/ui.js';
import {ensureApiKey, openApiKeyDialog} from '/static/ai-key.js';
import {quizActive} from '/static/ai-quiz.js';
import {resourceButton} from '/static/my-resources.js';

export function mountDocumentQuiz({api, config, user}) {
  const $ = id => document.getElementById('document-'+id);
  const localActive = new Set(['uploading','queued','running']);
  const url = (job, extra={}) => '/?'+new URLSearchParams({page:'ai-quiz',account:user.id,job,...extra});
  let selected, current, uploading=false, submitting=false, timer, stopped=false, lastError='';
  const request = async (path, options={}) => {
    const controller = new AbortController(), timeout=setTimeout(()=>controller.abort(),15000);
    try {return await api(path,{...options,signal:controller.signal});}
    catch(error){if(error.name==='AbortError'||error instanceof TypeError)throw new Error('无法连接本地服务，请检查启动窗口后重试。');throw error;}
    finally {clearTimeout(timeout);}
  };
  const error = (message, popup=true) => {
    $('error').hidden=false;$('error').textContent=message;
    if(popup&&lastError!==message){lastError=message;window.alert(message);}
  };
  function render(job) {
    current=job;
    const state=job?.quiz||{}, busy=localActive.has(job?.status)||quizActive.has(state.status);
    $('generate').disabled=uploading||submitting||busy||!job?.quiz_options?.ready;
    $('generate').textContent=quizActive.has(state.status)?'正在出题…':['failed','interrupted'].includes(state.status)?'重试出题':'一键出题';
    $('upload').disabled=uploading||submitting||busy||!selected;
    $('file').disabled=uploading||submitting||busy;
    $('selected').textContent=job?`${job.filename} · ${job.result?`${job.result.section_count} 段/页 · ${job.result.char_count} 字 · ${job.result.image_count} 张图片`:'正在准备文档'}`:'请选择文档并上传。';
    $('view').hidden=!state.available;$('view').href=job?url(job.id):'#';
    $('library').innerHTML=state.available&&state.status==='completed'?resourceButton({source:'ai_quiz',job_id:job.id,quiz_id:state.generation_id},'题组加入我的资源'):'';
    if(!job||uploading)return;
    $('status').hidden=false;
    $('message').textContent=state.status?state.message:job.message;
    const progress=state.status?state.progress:job.progress;
    if(progress==null)$('progress').removeAttribute('value');else $('progress').value=progress;
    if(job.status==='failed'||job.status==='interrupted'||['failed','interrupted'].includes(state.status))error(state.message||job.message);
    if(busy){clearTimeout(timer);timer=setTimeout(()=>poll(job.id),1000);}
  }
  async function poll(id){
    if(stopped)return;
    try{
      const job=await request('/api/jobs/'+id);
      if(current?.id!==id||stopped)return;
      render(job);
      if(!localActive.has(job.status)&&!quizActive.has(job.quiz?.status))await historyList(false);
    }catch(problem){error('读取文档进度失败：'+problem.message);if(![401,403,404].includes(problem.status))timer=setTimeout(()=>poll(id),3000);}
  }
  async function historyList(restore=false){
    const jobs=await request('/api/jobs?kind=document');
    if(stopped)return;
    $('history').innerHTML=jobs.map(job=>`<article class="document-task"><b>${esc(job.filename)}</b><small>${esc(job.quiz?.message||job.message)}</small><div class="actions"><button type="button" class="secondary" data-document-select="${job.id}">选择此文档</button>${job.quiz?.available?`<a class="secondary" href="${esc(url(job.id))}" target="_blank" rel="noopener">打开练习 ↗</a>`:''}<button type="button" class="ghost danger" data-document-delete="${job.id}" ${localActive.has(job.status)||quizActive.has(job.quiz?.status)?'disabled':''}>删除</button></div></article>`).join('')||'<p class="muted">还没有文档任务。</p>';
    $('history').querySelectorAll('[data-document-select]').forEach(button=>button.onclick=()=>{clearTimeout(timer);lastError='';$('error').hidden=true;const id=button.dataset.documentSelect;render(jobs.find(job=>job.id===id));const page=new URL(location.href);page.searchParams.set('document',id);history.replaceState(null,'',page);});
    $('history').querySelectorAll('[data-document-delete]').forEach(button=>button.onclick=async()=>{
      if(!confirm('删除此文档及生成的练习？已保存的作答与课程题库副本会保留。'))return;
      button.disabled=true;
      try{const id=button.dataset.documentDelete;await request('/api/jobs/'+id,{method:'DELETE'});if(current?.id===id){clearTimeout(timer);render(null);$('status').hidden=true;const page=new URL(location.href);for(const key of ['document','job'])if(page.searchParams.get(key)===id)page.searchParams.delete(key);history.replaceState(null,'',page);}await historyList();}catch(problem){error(problem.message);button.disabled=false;}
    });
    if(restore){const params=new URLSearchParams(location.search),requested=params.get('document')||params.get('job');let job=jobs.find(j=>j.id===requested)||jobs.find(j=>localActive.has(j.status)||quizActive.has(j.quiz?.status))||jobs[0];if(requested&&!jobs.some(j=>j.id===requested))job=await request('/api/jobs/'+encodeURIComponent(requested));if(job?.kind==='document')render(job);}
  }
  $('file').onchange=()=>{
    selected=$('file').files[0];$('error').hidden=true;lastError='';
    if(selected&&(!/\.(docx?|pptx?|pdf)$/i.test(selected.name)||selected.size>50*1024**2||!selected.size)){error('请选择有效的 Word、PPT 或 PDF 文档，文件大小需为 1 字节至 50 MB。');selected=null;$('file').value='';}
    $('upload').disabled=!selected||uploading;$('selected').textContent=selected?`已选择 ${selected.name}，请点击上传文档。`:'请选择文档并上传。';$('generate').disabled=true;
  };
  $('upload').onclick=()=>{
    if(!selected||uploading)return;
    clearTimeout(timer);uploading=true;current=null;render(null);$('error').hidden=true;$('status').hidden=false;$('progress').value=0;$('message').textContent='正在上传文档…';
    const xhr=new XMLHttpRequest();xhr.open('POST','/api/documents');xhr.setRequestHeader('X-Local-Token',config.token);xhr.setRequestHeader('X-Account-ID',user.id);xhr.setRequestHeader('X-Filename',encodeURIComponent(selected.name));xhr.timeout=120000;
    xhr.upload.onprogress=e=>{if(e.lengthComputable)$('progress').value=Math.round(e.loaded/e.total*100);$('message').textContent='正在上传文档至本机…';};
    xhr.onload=()=>{uploading=false;try{const body=JSON.parse(xhr.responseText);if(xhr.status<200||xhr.status>=300)throw new Error(body.detail||'文档上传失败');render(body);const page=new URL(location.href);page.searchParams.set('document',body.id);history.replaceState(null,'',page);historyList().catch(e=>error(e.message));}catch(problem){error(problem.message);render(null);}};
    xhr.onerror=xhr.ontimeout=()=>{uploading=false;render(null);error('文档上传失败或超时，请检查本地服务后重新上传。');};
    xhr.send(selected);
  };
  $('generate').onclick=async()=>{
    if(!current?.quiz_options?.ready||submitting)return;
    const job=current, practice=window.open(url(job.id,{wait:'start'}),'_blank');if(practice)practice.opener=null;
    submitting=true;$('error').hidden=true;lastError='';render(job);
    try{
      if(!(await ensureApiKey())){practice?.close();return;}
      const state=await request('/api/jobs/'+job.id+'/quiz',{method:'POST'});
      if(practice&&!practice.closed)practice.location.replace(url(job.id,{run:state.generation_id}));
      render({...job,quiz:state});
    }catch(problem){if(practice&&!practice.closed){if(problem.status)practice.close();else practice.location.replace(url(job.id,{wait:'recover'}));}error('无法出题：'+problem.message);timer=setTimeout(()=>poll(job.id),2000);}
    finally{submitting=false;render(current);}
  };
  $('key').onclick=()=>openApiKeyDialog();
  $('refresh').onclick=()=>historyList().catch(e=>error(e.message));
  historyList(true).catch(e=>error(e.message,false));
  window.addEventListener('pagehide',()=>{stopped=true;clearTimeout(timer);},{once:true});
}
