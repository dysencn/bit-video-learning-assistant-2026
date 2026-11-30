import {esc, icon} from '/static/ui.js';
import {initializeApiKey, ensureApiKey} from '/static/ai-key.js';

const categories = {document:'文档', video:'视频', question:'单道题', question_group:'题组'};
const saved = new Map();
const size = bytes => bytes >= 1024**3 ? (bytes/1024**3).toFixed(2)+' GB' : bytes >= 1024**2 ? (bytes/1024**2).toFixed(1)+' MB' : bytes >= 1024 ? (bytes/1024).toFixed(1)+' KB' : bytes+' B';
export function resourceButton(payload, label='加入我的资源', {disabled=false, title=''}={}) {
  const key = JSON.stringify(payload), state = saved.get(key);
  return `<button type="button" class="secondary library-add" data-library-import="${esc(key)}" ${disabled||state?'disabled':''} title="${esc(title)}">${state==='pending'?'正在加入…':state==='saved'?'已加入我的资源':esc(label)}</button>`;
}

export function bindResourceImports(root, context) {
  root.addEventListener('click', async event => {
    const button = event.target.closest('[data-library-import]');
    if (!button || button.disabled) return;
    event.preventDefault(); event.stopPropagation();
    const key = button.dataset.libraryImport, ctx = context();
    saved.set(key,'pending');button.disabled=true;button.textContent='正在加入…';
    const controller = new AbortController(), timer=setTimeout(()=>controller.abort(),120000);
    try {
      const result = await ctx.api('/api/my-resources/import',{method:'POST',signal:controller.signal,headers:{'Content-Type':'application/json'},body:key});
      saved.set(key,'saved');
      root.querySelectorAll('[data-library-import]').forEach(node=>{if(node.dataset.libraryImport===key){node.disabled=true;node.textContent='已加入我的资源';}});
      ctx.tell(result.added?'已加入我的资源，可从顶部导航打开查看。':'该资源已在我的资源中，无需重复加入。');
    } catch(error) {
      saved.delete(key);button.disabled=false;button.textContent='重试加入我的资源';
      const message=error.name==='AbortError'?'加入资源超时，请刷新“我的资源”确认是否已保存，再重试。':error instanceof TypeError?'无法连接本地服务，请检查启动窗口后重试。':error.message;
      ctx.tell(message);window.alert(message);
    } finally {clearTimeout(timer);}
  });
}

export async function myResourcesPage(ctx) {
  const {api, layout, root, user, config, fileUrl, link, tell, params} = ctx;
  const id = params.get('resource');
  const fileLink = (id, preview=false) => fileUrl(`/api/my-resources/${encodeURIComponent(id)}/${preview?'view':'file'}`);
  if (id) {
    const item=await api('/api/my-resources/'+encodeURIComponent(id));
    const questions=item.content?.questions;
    if (!questions) {
      if (item.preview) {location.replace(fileLink(id,true));return;}
      layout(`<div class="study-card library-file-detail"><span class="eyebrow">MY RESOURCES</span><h1>${esc(item.name)}</h1><p class="muted">${esc(categories[item.category])} · ${esc(item.extension.slice(1).toUpperCase())} · ${size(item.size)}</p><p>此格式需要使用本地应用打开，请下载后查看。</p><div class="actions"><a class="primary" href="${esc(fileLink(id))}" download>下载文件</a>${link('my-resources','返回我的资源')}</div></div>`,item.name);
      return;
    }
    layout(`<div class="page-heading"><div><span class="eyebrow">MY RESOURCES</span><h1>${esc(item.name)}</h1><p class="muted">${esc(item.source_label)} · ${questions.length} 道题 · 保存时的内容版本</p></div><div class="actions">${link('my-resources','返回我的资源')}<a class="secondary" href="${esc(fileLink(id))}" download>下载 JSON</a></div></div>
      <div class="library-question-list">${questions.map((q,index)=>`<article class="study-card library-question"><span class="tag">${q.options?'单选题':(q.language||q.type)==='c'?'C 编程题':'Python 编程题'}</span><h2>${index+1}. ${esc(q.text||q.title)}</h2>${q.options?`<ol type="A">${q.options.map(option=>`<li>${esc(option)}</li>`).join('')}</ol>${Number.isInteger(q.answer)?`<details><summary>查看答案与解析</summary><p>正确答案：${String.fromCharCode(65+q.answer)}. ${esc(q.options[q.answer])}</p><p>${esc(q.explanation||'暂无解析')}</p></details>`:'<p class="muted">这份快照不包含答案。</p>'}`:`<p class="library-pre">${esc(q.description)}</p>${(q.examples||[]).map((sample,i)=>`<div><b>示例 ${i+1}</b><pre>输入：\n${esc(sample.input)}\n输出：\n${esc(sample.output)}</pre></div>`).join('')}${q.reference_code||q.explanation?`<details><summary>参考代码与解析</summary><pre>${esc(q.reference_code||'')}</pre><p>${esc(q.explanation||'')}</p></details>`:''}`}</article>`).join('')}</div>`,item.name);
    return;
  }

  let data=await api('/api/my-resources'), filter='all', pointFilter='', search='', order='recent', uploading=false, xhr;
  let selected, draft=[], editorToken=0, disposed=false, menuScroll={x:0,y:0};
  layout(`<div class="page-heading"><div><span class="eyebrow">PERSONAL RESOURCE LIBRARY</span><h1>我的资源</h1><p class="muted">${esc(user.name)}的资源库</p></div><div class="actions library-header-actions"><button type="button" class="primary" id="library-upload">${icon('plus')}上传文件</button><button type="button" class="secondary" id="library-refresh">${icon('refresh')}刷新</button></div></div>
    <input id="library-files" type="file" hidden multiple accept=".doc,.docx,.ppt,.pptx,.html,.htm,.pdf,.txt,.md,.rtf,.xls,.xlsx,.csv,.json,.mp4,.mov,.mkv,.avi,.webm,.m4v,.ts,.mts,.ogv">
    <div id="library-progress-box" role="status" hidden><span id="library-upload-message"></span><progress id="library-progress" max="100" value="0" aria-label="资源上传进度"></progress><button type="button" class="ghost danger" id="library-cancel" hidden>取消上传</button></div><p id="library-error" class="error-box" role="alert" hidden></p>
    <section class="study-card library-browser" id="library-drop"><div class="library-toolbar"><div id="library-categories" class="library-categories" role="group" aria-label="资源类别"></div><div class="library-search"><input id="library-search" type="search" placeholder="搜索名称、来源或知识点" aria-label="搜索我的资源"><select id="library-point-filter" aria-label="按知识点筛选"></select><select id="library-sort" aria-label="资源排序"><option value="recent">最近加入</option><option value="name">名称排序</option><option value="size">文件大小</option></select></div></div><div class="library-count muted" id="library-count"></div><div id="library-items" class="library-grid" aria-label="我的资源文件"></div></section>
    <div id="library-menu" class="library-menu" role="menu" aria-label="资源操作" hidden></div>
    <dialog id="library-rename-dialog" class="library-dialog" aria-labelledby="library-rename-title"><form id="library-rename-form"><h2 id="library-rename-title">重命名资源</h2><label>名称<input name="name" maxlength="180" required></label><p id="library-rename-error" class="error-box" hidden></p><div class="actions"><button type="button" class="secondary" id="library-rename-cancel">取消</button><button type="submit" class="primary">保存名称</button></div></form></dialog>
    <dialog id="library-knowledge-dialog" class="library-dialog" aria-labelledby="library-knowledge-title"><form id="library-knowledge-form" novalidate><div class="library-editor-heading"><div><span class="eyebrow">KNOWLEDGE POINTS</span><h2 id="library-knowledge-title">编辑知识点</h2></div><button type="button" class="secondary" id="library-ai">${icon('target')}AI 智能添加</button></div><p id="library-knowledge-name" class="muted"></p><div id="library-ai-status" role="status" hidden><span class="library-spinner" aria-hidden="true"></span><span id="library-ai-message"></span></div><div id="library-point-rows"></div><div class="library-point-add"><input id="library-point-input" placeholder="输入知识点，例如 Python" aria-label="新知识点" autocomplete="off"><button type="button" class="secondary" id="library-add-point">${icon('plus')}添加</button></div><p id="library-point-count" class="muted"></p><p class="library-editor-help muted">保存最多 5 个，每项 1–10 个字符。AI 推荐先填入草稿，可继续修改。</p><p id="library-knowledge-error" class="error-box" role="alert" hidden></p><div class="actions"><button type="button" class="secondary" id="library-knowledge-cancel">取消</button><button type="submit" class="primary" id="library-knowledge-save">保存知识点</button></div></form></dialog>`,'我的资源');
  const $=id=>root.querySelector('#library-'+id);
  const problem=message=>{$('error').textContent=message;$('error').hidden=false;window.alert(message);};
  const destination=item=>item.preview&&item.preview!=='question'?fileLink(item.id,true):ctx.href('my-resources',{resource:item.id});
  const points=item=>item.knowledge_points||[];
  function closeMenu(focus=false) {
    $('menu').hidden=true;
    const tile=$('items').querySelector('.library-selected');
    tile?.classList.remove('library-selected');
    if(focus)tile?.focus({preventScroll:true});
  }
  function render() {
    closeMenu();
    $('categories').innerHTML=[['all','全部'],...Object.entries(categories)].map(([key,label])=>`<button type="button" class="${filter===key?'primary':'ghost'}" data-library-filter="${key}" aria-pressed="${filter===key}">${label} <b>${key==='all'?data.items.length:data.counts[key]}</b></button>`).join('');
    const tags=[...new Set(data.items.flatMap(points))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
    if(pointFilter.startsWith('point:')&&!tags.includes(pointFilter.slice(6)))pointFilter='';
    $('point-filter').innerHTML='<option value="">全部知识点</option><option value="none">未标注</option>'+tags.map(tag=>`<option value="${esc('point:'+tag)}">${esc(tag)} (${data.items.filter(i=>points(i).includes(tag)).length})</option>`).join('');
    $('point-filter').value=pointFilter;
    const items=data.items.filter(item=>(filter==='all'||item.category===filter)&&(!pointFilter||(pointFilter==='none'?!points(item).length:points(item).includes(pointFilter.slice(6))))&&(!search||(item.name+' '+item.source_label+' '+points(item).join(' ')).toLowerCase().includes(search)));
    items.sort((a,b)=>order==='name'?a.name.localeCompare(b.name,'zh-CN'):order==='size'?b.size-a.size:b.created_at.localeCompare(a.created_at));
    $('count').textContent=`${items.length} / ${data.items.length} 项 · ${size(data.total_bytes)} · 左键查看，右键管理`;
    $('items').innerHTML=items.map(item=>{
      const label=item.category==='video'?'VIDEO':item.category==='question'?'题':item.category==='question_group'?'题组':item.extension.slice(1).toUpperCase();
      const tone=item.category==='video'?'video':item.category.startsWith('question')?'quiz':['.ppt','.pptx','.pdf'].includes(item.extension)?'warm':'document';
      return `<a class="library-tile" data-resource="${item.id}" href="${esc(destination(item))}" target="_blank" rel="noopener" aria-haspopup="menu" title="${esc(item.name+'\n'+item.source_label+'\n'+(points(item).join(' · ')||'未标注知识点'))}"><span class="library-file-icon library-icon-${tone}">${icon(item.category==='video'?'video':item.category.startsWith('question')?'target':'book')}<b>${esc(label)}</b></span><span class="library-tile-title">${esc(item.name)}</span><small>${item.question_count?item.question_count+' 道题':size(item.size)}</small>${points(item).length?`<span class="library-tile-tags">${points(item).map(tag=>`<span>${esc(tag)}</span>`).join('')}</span>`:''}</a>`;
    }).join('')||`<div class="empty">${data.items.length?'没有符合条件的资源。':'资源库还是空的。上传文件，或从课程与资源处理页面加入资源。'}</div>`;
    $('categories').querySelectorAll('[data-library-filter]').forEach(button=>button.onclick=()=>{filter=button.dataset.libraryFilter;render();});
  }
  async function refresh(){data=await api('/api/my-resources');render();}
  function showMenu(tile,x,y) {
    closeMenu();selected=data.items.find(row=>row.id===tile.dataset.resource);tile.classList.add('library-selected');
    $('menu').innerHTML=`<a role="menuitem" href="${esc(destination(selected))}" target="_blank" rel="noopener">${icon('book')}查看 ↗</a><button type="button" role="menuitem" data-action="knowledge">${icon('target')}知识点</button>${points(selected).map(tag=>`<button type="button" class="library-menu-point" role="menuitem" data-point="${esc(tag)}"><span>#</span>${esc(tag)}</button>`).join('')}<hr role="separator"><a role="menuitem" href="${esc(fileLink(selected.id))}" download>${icon('arrow')}下载</a><button type="button" role="menuitem" data-action="rename">${icon('book')}重命名</button><button type="button" class="danger" role="menuitem" data-action="delete">${icon('plus')}删除</button>`;
    $('menu').hidden=false;
    const box=$('menu').getBoundingClientRect();
    $('menu').style.left=Math.max(8,Math.min(x,innerWidth-box.width-8))+'px';
    $('menu').style.top=Math.max(8,Math.min(y,innerHeight-box.height-8))+'px';
    menuScroll={x:scrollX,y:scrollY};
    $('menu').querySelector('[role=menuitem]').focus({preventScroll:true});
  }
  $('items').oncontextmenu=event=>{const tile=event.target.closest('[data-resource]');if(!tile)return;event.preventDefault();showMenu(tile,event.clientX,event.clientY);};
  $('items').onkeydown=event=>{if(event.key==='ContextMenu'||(event.shiftKey&&event.key==='F10')){const tile=event.target.closest('[data-resource]');if(!tile)return;event.preventDefault();const b=tile.getBoundingClientRect();showMenu(tile,b.left+25,b.top+25);}};
  const outside=event=>{if(!event.target.closest('#library-menu'))closeMenu();};
  const scroll=event=>{
    if(event?.type==='scroll'){
      if($('menu').contains(event.target))return;
      // Focus/scroll-into-view may dispatch a queued event after opening the menu.
      // Only an actual viewport movement should dismiss it.
      if(event.target===document&&scrollX===menuScroll.x&&scrollY===menuScroll.y)return;
    }
    closeMenu();
  };
  document.addEventListener('pointerdown',outside);window.addEventListener('resize',scroll);document.addEventListener('scroll',scroll,true);
  window.addEventListener('pagehide',()=>{disposed=true;editorToken++;document.removeEventListener('pointerdown',outside);window.removeEventListener('resize',scroll);document.removeEventListener('scroll',scroll,true);});
  $('menu').onkeydown=event=>{
    const buttons=[...$('menu').querySelectorAll('[role=menuitem]')],index=buttons.indexOf(document.activeElement);
    if(event.key==='Escape'){event.preventDefault();closeMenu(true);}
    if(event.key==='Tab')closeMenu();
    if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){event.preventDefault();buttons[event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length]?.focus({preventScroll:true});}
  };
  $('menu').onclick=async event=>{
    const button=event.target.closest('[role=menuitem]');if(!button)return;
    const item=selected;closeMenu();
    if(button.dataset.point!==undefined){pointFilter='point:'+button.dataset.point;render();return;}
    if(button.dataset.action==='knowledge'){openKnowledge(item);return;}
    if(button.dataset.action==='rename'){
      const form=$('rename-form');form.dataset.resource=item.id;form.elements.name.value=item.name;$('rename-error').hidden=true;$('rename-dialog').showModal();form.elements.name.focus();form.elements.name.select();return;
    }
    if(button.dataset.action==='delete'){
      if(!confirm('从我的资源删除此项？其他账号、课程和原处理任务中的资源会保留。'))return;
      try{await api('/api/my-resources/'+item.id,{method:'DELETE'});await refresh();tell('已从我的资源删除。');}catch(error){problem(error.message);}
    }
  };
  $('refresh').onclick=async()=>{try{await refresh();tell('资源列表已刷新。');}catch(error){problem(error.message);}};
  $('search').oninput=event=>{search=event.target.value.trim().toLowerCase();render();};
  $('sort').onchange=event=>{order=event.target.value;render();};
  $('point-filter').onchange=event=>{pointFilter=event.target.value;render();};
  $('rename-cancel').onclick=()=>$('rename-dialog').close();
  $('rename-form').onsubmit=async event=>{
    event.preventDefault();const form=event.currentTarget,button=form.querySelector('[type=submit]');button.disabled=true;
    try{await api('/api/my-resources/'+form.dataset.resource,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:form.elements.name.value})});$('rename-dialog').close();await refresh();tell('名称已更新。');}catch(error){$('rename-error').textContent=error.message;$('rename-error').hidden=false;window.alert(error.message);}finally{button.disabled=false;}
  };
  function editorError(message){$('knowledge-error').textContent=message;$('knowledge-error').hidden=false;window.alert(message);}
  function pointError(value){return !value||Array.from(value).length>10||/[\p{C}\p{Zl}\p{Zp}]/u.test(value)?'每个知识点须为 1–10 个字符，不能包含换行或控制字符。':'';}
  function countDraft(){const over=draft.length>5;$('point-count').textContent=`已添加 ${draft.length} 个${over?'，超过 5 个，请删改后保存':''}`;$('point-count').classList.toggle('library-over-limit',over);}
  function renderDraft(){
    $('point-rows').innerHTML=draft.map((value,i)=>`<div class="library-point-row"><span>${i+1}</span><input data-point-index="${i}" aria-label="知识点 ${i+1}" value="${esc(value)}" autocomplete="off"><button type="button" class="ghost danger" data-remove-point="${i}" aria-label="删除知识点 ${i+1}">移除</button></div>`).join('')||'<p class="library-no-points muted">尚未添加知识点</p>';
    countDraft();
  }
  function openKnowledge(item){
    editorToken++;selected=item;draft=[...points(item)];$('knowledge-form').dataset.resource=item.id;$('knowledge-name').textContent=item.name;$('knowledge-error').hidden=true;$('point-input').value='';$('ai-status').hidden=true;$('ai').disabled=false;$('knowledge-save').disabled=false;renderDraft();$('knowledge-dialog').showModal();$('point-input').focus();
  }
  $('point-rows').oninput=event=>{if(event.target.dataset.pointIndex!==undefined)draft[Number(event.target.dataset.pointIndex)]=event.target.value;};
  $('point-rows').onclick=event=>{const button=event.target.closest('[data-remove-point]');if(button){draft.splice(Number(button.dataset.removePoint),1);renderDraft();}};
  function addPoint(){const value=$('point-input').value.trim(),error=pointError(value);if(error){editorError(error);return false;}if(draft.some(p=>p.trim().toLocaleLowerCase()===value.toLocaleLowerCase())){editorError('该知识点已在草稿中。');return false;}draft.push(value);$('point-input').value='';$('knowledge-error').hidden=true;renderDraft();$('point-input').focus();return true;}
  $('add-point').onclick=addPoint;
  $('point-input').onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();addPoint();}};
  $('knowledge-cancel').onclick=()=>$('knowledge-dialog').close();
  $('knowledge-dialog').addEventListener('close',()=>{editorToken++;});
  $('knowledge-form').onsubmit=async event=>{
    event.preventDefault();if($('knowledge-save').disabled)return;
    if($('point-input').value.trim()&&!addPoint())return;
    if(draft.length>5){editorError('最多保存 5 个知识点，请手工删改后再保存。');return;}
    const values=draft.map(p=>p.trim()),invalid=values.map(pointError).find(Boolean);
    if(invalid){editorError(invalid);return;}
    if(new Set(values.map(p=>p.toLocaleLowerCase())).size!==values.length){editorError('知识点不能重复，请删改后保存。');return;}
    $('knowledge-save').disabled=true;
    try{await api('/api/my-resources/'+event.currentTarget.dataset.resource,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({knowledge_points:values})});$('knowledge-dialog').close();await refresh();tell('知识点已保存。');}catch(error){editorError(error.message);}finally{$('knowledge-save').disabled=false;}
  };
  async function knowledgeRequest(url, options={}){
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
    try{return await api(url,{...options,signal:controller.signal});}
    catch(error){if(error.name==='AbortError')throw new Error('连接本地服务超时，请检查启动窗口，稍后重新点击 AI 智能添加。');throw error;}
    finally{clearTimeout(timer);}
  }
  $('ai').onclick=async()=>{
    const token=editorToken,entryId=$('knowledge-form').dataset.resource;
    const current=()=>!disposed&&token===editorToken&&$('knowledge-dialog').open;
    $('ai').disabled=true;$('knowledge-save').disabled=true;$('ai-status').hidden=false;$('ai-message').textContent='正在检查 DeepSeek 密钥…';$('knowledge-error').hidden=true;
    try{
      await initializeApiKey(config,user,{prompt:false});if(!await ensureApiKey()||!current())return;
      let run=await knowledgeRequest(`/api/my-resources/${entryId}/knowledge-points/ai`,{method:'POST'});
      const deadline=Date.now()+30*60*1000;
      while(current()){
        $('ai-message').textContent=run.message;
        if(run.status==='failed')throw new Error(run.message);
        if(run.status==='completed'){
          const known=new Set(draft.map(p=>p.trim().toLocaleLowerCase()));
          for(const value of run.knowledge_points){if(!known.has(value.toLocaleLowerCase())){draft.push(value);known.add(value.toLocaleLowerCase());}}
          renderDraft();tell('AI 推荐已加入草稿，请确认后保存。');return;
        }
        if(Date.now()>deadline)throw new Error('等待分析时间较长，请稍后重新点击 AI 智能添加查看进度。');
        await new Promise(resolve=>setTimeout(resolve,1000));if(!current())return;
        run=await knowledgeRequest(`/api/my-resources/${entryId}/knowledge-points/ai/${run.id}`);
      }
    }catch(error){if(current())editorError(error instanceof TypeError?'无法连接本地服务，请检查启动窗口和网络后重试。':error.message);}
    finally{if(current()){$('ai').disabled=false;$('knowledge-save').disabled=false;$('ai-status').hidden=true;}}
  };
  $('upload').onclick=()=>$('files').click();
  $('files').onchange=()=>uploadFiles([...$('files').files]);
  $('drop').ondragover=event=>{event.preventDefault();$('drop').classList.add('library-dragging');};
  $('drop').ondragleave=()=>$('drop').classList.remove('library-dragging');
  $('drop').ondrop=event=>{event.preventDefault();$('drop').classList.remove('library-dragging');uploadFiles([...event.dataTransfer.files]);};
  $('cancel').onclick=()=>xhr?.abort();
  async function uploadFiles(files){
    if(uploading||!files.length)return;uploading=true;$('upload').disabled=true;$('files').disabled=true;$('cancel').hidden=false;$('error').hidden=true;$('progress-box').hidden=false;
    let completed=0;
    try{
      for(const file of files){
        const video=/\.(mp4|mov|mkv|avi|webm|m4v|ts|mts|ogv)$/i.test(file.name),valid=/\.(docx?|pptx?|html?|pdf|txt|md|rtf|xlsx?|csv|json|mp4|mov|mkv|avi|webm|m4v|ts|mts|ogv)$/i.test(file.name);
        if(!valid||!file.size||file.size>(video?8*1024**3:50*1024**2))throw new Error(`${file.name}：格式不支持、文件为空或超过大小限制（文档 50 MB / 视频 8 GB）。`);
        $('progress').value=0;$('upload-message').textContent=`正在上传 ${completed+1}/${files.length}：${file.name}`;
        await new Promise((resolve,reject)=>{
          xhr=new XMLHttpRequest();xhr.open('POST','/api/my-resources/upload');xhr.timeout=600000;xhr.setRequestHeader('X-Local-Token',config.token);xhr.setRequestHeader('X-Account-ID',user.id);xhr.setRequestHeader('X-Filename',encodeURIComponent(file.name));
          xhr.upload.onprogress=event=>{if(event.lengthComputable)$('progress').value=Math.round(event.loaded/event.total*100);};
          xhr.upload.onload=()=>{$('progress').removeAttribute('value');$('upload-message').textContent=`正在保存并核对重复内容：${file.name}…`;};
          xhr.onload=()=>{try{const result=JSON.parse(xhr.responseText);if(xhr.status<200||xhr.status>=300)throw new Error(result.detail||'上传失败');resolve(result);}catch(error){reject(error);}};
          xhr.onerror=()=>reject(new Error('上传连接失败，请检查本地服务后重试。'));xhr.ontimeout=()=>reject(new Error('上传超时，请重试。'));xhr.onabort=()=>reject(new Error('已取消当前上传；此前成功上传的文件会保留。'));xhr.send(file);
        });completed++;
      }
      $('progress').value=100;$('upload-message').textContent=`已完成 ${completed} 个文件的上传。`;
    }catch(error){problem(error.message);$('upload-message').textContent=`本次已成功处理 ${completed} 个文件。`;}
    finally{uploading=false;xhr=null;$('cancel').hidden=true;$('files').disabled=false;$('files').value='';$('upload').disabled=false;try{await refresh();}catch(error){problem(error.message);}}
  }
  render();
}
