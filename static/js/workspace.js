(()=>{
const $=s=>document.querySelector(s);const STAGES=[['validation','Document validation'],['extraction','Text extraction'],['inventory','Clause and evidence identification'],['primary','Primary legal analysis'],['independent','Independent legal review'],['report','Deterministic report generation'],['mongo','MongoDB report storage'],['embeddings','Embedding generation'],['qdrant','Qdrant indexing'],['verification','Final verification']];
let contracts=[],active=null,pollTimer=null,clockTimer=null,quotaTimer=null,requestSeq=0,clockBase=0,clockAt=0,inflight=false,currentTab='summary';
function toast(s){const e=$('#toast');e.textContent=s;e.classList.add('show');setTimeout(()=>e.classList.remove('show'),3600)}
function node(tag,text,cls){const e=document.createElement(tag);e.textContent=String(text??'');if(cls)e.className=cls;return e}
function timeFmt(v){v=Math.max(0,Math.floor(v||0));const h=Math.floor(v/3600),m=Math.floor(v%3600/60),s=v%60;return h?`${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`:`${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`}
function durationRange(lo,hi,status){if(status==='stopped')return '';if(status==='Waiting for provider quota')return 'Estimate unavailable — waiting for provider quota';if(lo==null||hi==null)return 'Calculating estimated time...';const fmt=n=>n<60?`${n} seconds`:n<3600?`${Math.ceil(n/60)} minutes`:`${Math.ceil(n/3600)} hours`;return status==='after_cooldown'? `Estimated work after cooldown · ${fmt(lo)}–${fmt(hi)}` : `Estimated time remaining · ${fmt(lo)}–${fmt(hi)}`}
function stopPolling(){clearTimeout(pollTimer);pollTimer=null;clearInterval(clockTimer);clockTimer=null;clearInterval(quotaTimer);quotaTimer=null}
function schedulePoll(id,seq,delay=1200){clearTimeout(pollTimer);pollTimer=setTimeout(()=>pollProgress(id,seq),delay)}
function startClock(seconds){clockBase=seconds||0;clockAt=Date.now();clearInterval(clockTimer);clockTimer=setInterval(()=>{$('#elapsed-time').textContent=timeFmt(clockBase+Math.floor((Date.now()-clockAt)/1000))},1000);$('#elapsed-time').textContent=timeFmt(clockBase)}
async function init(){await LexAPI.init();try{const me=await LexAPI.request('/api/auth/me');$('#user-name').textContent=me.full_name;$('#user-email').textContent=me.email;$('#user-avatar').textContent=me.full_name.split(/\s+/).map(x=>x[0]).join('').slice(0,2).toUpperCase();await loadContracts()}catch{location.href='/login'}}
async function loadContracts(){contracts=await LexAPI.request('/api/contracts');$('#contract-count').textContent=contracts.length;renderList();if(active){const c=contracts.find(x=>x.id===active);if(c)await selectContract(active);else newContract()}}
function statusLabel(s){return ({queued:'Queued',claiming:'Starting',running:'In review',waiting_quota:'Waiting for quota',quota_scheduled:'Automatic resume scheduled',indexing:'Indexing report',complete:'Ready',partial:'Partial review',paused:'Review paused',incomplete:'Incomplete review',failed:'Interrupted',interrupted:'Interrupted',indexing_failed:'Report saved · indexing failed'})[s]||'New'}
const contractActions = node('div', '', 'contract-actions-menu');
contractActions.id = 'contract-actions-menu';
contractActions.hidden = true;
contractActions.setAttribute('role', 'group');
contractActions.setAttribute('aria-label', 'Contract actions');
document.body.append(contractActions);

let actionsTrigger = null;

function closeContractActions(restoreFocus = false) {
  if (!actionsTrigger) return;
  actionsTrigger.setAttribute('aria-expanded', 'false');
  if (restoreFocus) actionsTrigger.focus();
  actionsTrigger = null;
  contractActions.hidden = true;
}

async function renameContract(contract) {
  const title = prompt('New contract title', contract.title)?.trim();
  if (!title || title === contract.title) return;
  try {
    await apiAction(`/api/contracts/${contract.id}`, 'PATCH', {title});
    await loadContracts();
  } catch (error) {
    toast(error.message);
  }
}

async function deleteContract(contract) {
  if (!confirm(`Delete “${contract.title}” and its stored review?`)) return;
  try {
    await apiAction(`/api/contracts/${contract.id}`, 'DELETE');
    if (active === contract.id) newContract();
    await loadContracts();
  } catch (error) {
    toast(error.message);
  }
}

function openContractActions(trigger, contract) {
  if (actionsTrigger === trigger) {
    closeContractActions(true);
    return;
  }
  closeContractActions();
  actionsTrigger = trigger;
  trigger.setAttribute('aria-expanded', 'true');
  const rename = node('button', 'Rename');
  const remove = node('button', 'Delete', 'contract-action-delete');
  rename.onclick = () => { closeContractActions(true); renameContract(contract); };
  remove.onclick = () => { closeContractActions(true); deleteContract(contract); };
  contractActions.replaceChildren(rename, remove);
  contractActions.hidden = false;
  const anchor = trigger.getBoundingClientRect();
  const {offsetWidth: width, offsetHeight: height} = contractActions;
  contractActions.style.left = `${Math.max(8, Math.min(anchor.right - width, window.innerWidth - width - 8))}px`;
  contractActions.style.top = `${anchor.bottom + height + 12 <= window.innerHeight
    ? anchor.bottom + 4 : Math.max(8, anchor.top - height - 4)}px`;
  rename.focus();
}

document.addEventListener('click', event => {
  if (actionsTrigger && !actionsTrigger.contains(event.target) && !contractActions.contains(event.target)) {
    closeContractActions();
  }
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && actionsTrigger) {
    event.preventDefault();
    closeContractActions(true);
  }
});
contractActions.addEventListener('focusout', event => {
  if (event.relatedTarget && !contractActions.contains(event.relatedTarget) && event.relatedTarget !== actionsTrigger) {
    closeContractActions();
  }
});
window.addEventListener('resize', () => closeContractActions());
window.addEventListener('scroll', () => closeContractActions(), true);

const moreActions = $('#more-actions');
moreActions.hidden = true;
moreActions.setAttribute('aria-controls', contractActions.id);
moreActions.setAttribute('aria-expanded', 'false');
moreActions.onclick = () => {
  const contract = contracts.find(item => item.id === active);
  if (contract) openContractActions(moreActions, contract);
};

function renderList() {
  closeContractActions();
  moreActions.hidden = !active;
  const query = $('#history-search').value.toLowerCase();
  const list = $('#contract-list');
  list.replaceChildren();
  for (const contract of contracts.filter(item => item.title.toLowerCase().includes(query))) {
    const row = node('div', '', `contract-row${active === contract.id ? ' active' : ''}`);
    row.onclick = () => selectContract(contract.id);
    const label = node('span', '', 'contract-label');
    label.append(document.createTextNode(contract.title), node('small', statusLabel(contract.status)));
    const trigger = node('button', '···', 'row-menu');
    trigger.setAttribute('aria-label', `Actions for ${contract.title}`);
    trigger.setAttribute('aria-controls', contractActions.id);
    trigger.setAttribute('aria-expanded', 'false');
    trigger.onclick = event => {
      event.stopPropagation();
      openContractActions(trigger, contract);
    };
    row.append(node('span', '▤', 'contract-icon'), label, trigger);
    list.append(row);
  }
}
async function apiAction(url,method,data){return LexAPI.request(url,data?LexAPI.json(method,data):{method})}
function newContract(){active=null;requestSeq++;stopPolling();$('#crumb-title').textContent='New contract';$('#empty-state').hidden=false;$('#review-state').hidden=true;renderList()}
async function selectContract(id){active=id;requestSeq++;const seq=requestSeq;currentTab='summary';stopPolling();renderList();$('#empty-state').hidden=true;$('#review-state').hidden=false;$('#processing-panel').hidden=false;$('#report-content').hidden=true;$('#report-content').replaceChildren();delete $('#report-content').dataset.reportId;$('#chat-panel').hidden=true;$('#view-report').hidden=true;$('#download-report').hidden=true;$('#ask-ai').hidden=true;$('#assistant-tab').hidden=true;$('#retry-indexing').hidden=true;$('#quota-panel').hidden=true;$('#processing-error').hidden=true;$('#resume-review').hidden=true;try{const c=await LexAPI.request(`/api/contracts/${id}`);if(seq!==requestSeq||active!==id)return;$('#crumb-title').textContent=c.title;$('#review-title').textContent=c.title;$('#review-meta').textContent=`${c.original_filename||'Contract'} · ${c.contract_type||'Type pending'} · ${statusLabel(c.job?.status||c.status)}`;syncReport(c);if(!$('#ask-ai').hidden)await loadMessages(id,seq);if(seq!==requestSeq||active!==id)return;if(c.job)renderProgress(c.job);const processing=['queued','claiming','running','waiting_quota','quota_scheduled','indexing'].includes(c.status)||['queued','claiming','running','waiting_quota','quota_scheduled','indexing'].includes(c.job?.status);activateTab(currentTab);if(processing){$('#resume-review').hidden=true;if(c.job?.status!=='quota_scheduled')startClock(c.job?.elapsed_seconds||c.elapsed_seconds||0);schedulePoll(id,seq,300)}else{stopPolling();if(['paused','partial','incomplete','failed','interrupted'].includes(c.status)){ $('#resume-review').hidden=false;$('#processing-error').hidden=false;$('#processing-error').textContent=c.job?.error_message||c.error_message||'Review coverage is incomplete. Resume to continue from the saved checkpoint.'}if(c.status==='indexing_failed')showIndexRetry()}}catch(e){if(seq===requestSeq)toast(e.message)}}
function syncReport(contract) {
  const report = contract.report;
  const status = contract.job?.status || contract.status;
  const ready = status === 'complete' && report?.indexing_status === 'completed'
    && ['COMPLETE_INDEPENDENT_REVIEW', 'COMPLETE_WITH_UNRESOLVED_ISSUES'].includes(report.review_status);
  const content = $('#report-content');
  for (const selector of ['#view-report', '#download-report', '#ask-ai', '#assistant-tab']) {
    $(selector).hidden = !ready;
  }
  $('#chat-input').disabled = !ready;
  $('#send-chat').disabled = !ready;
  $('#retry-indexing').hidden = status !== 'indexing_failed';
  if (!ready) {
    content.replaceChildren();
    delete content.dataset.reportId;
    activateTab('summary');
    return;
  }
  if (content.dataset.reportId !== report.report_id) {
    renderReport(report.review_json, report);
    content.dataset.reportId = report.report_id;
    $('#chat-status').textContent = 'Ready · Indexed report';
    $('#chat-status').className = 'scope-chip chat-status ready';
    $('#assistant-tab').textContent = 'Ask AI · Ready';
    $('#ask-ai').textContent = 'Ask AI ↗';
    $('#partial-warning').hidden = true;
    renderSuggestions(report.review_json.contract_type);
  }
  activateTab(currentTab);
}
function renderSuggestions(contractType=''){const type=String(contractType).toLowerCase();let qs=['Summarize this contract.','What are the major legal risks?','What are my contractual obligations?','Which clauses should I negotiate?','What happens if I breach this agreement?','What is the contract duration?','Explain the termination conditions.','What protections are available to me?'];if(type.includes('non-disclosure')||type.includes('nda'))qs=['Summarize this NDA.','What are the confidentiality obligations?','How long does confidentiality last?','What happens if confidentiality is breached?','Which clauses should I negotiate?','Can either party terminate this agreement?','What protections are available to me?','What information is excluded?'];else if(type.includes('employment'))qs=['Summarize this employment agreement.','What are my compensation obligations?','What restrictions apply after employment?','How can this agreement be terminated?','What benefits are provided?','Which clauses should I negotiate?','What happens if I breach this agreement?','What protections are available to me?'];const box=$('#suggestions');box.replaceChildren();qs.forEach(q=>{const b=node('button',q);b.type='button';b.onclick=()=>sendQuestion(q);box.append(b)})}
async function loadMessages(id,seq){try{const rows=await LexAPI.request(`/api/contracts/${id}/messages`);if(seq!==requestSeq||active!==id)return;const box=$('#messages');box.replaceChildren();rows.forEach(m=>addMessage(m.role,m.content,m.citations,m.response_status,m.request_id));box.scrollTop=box.scrollHeight;$('#chat-welcome').hidden=rows.length>0}catch(e){toast(e.message)}}
function formatAnswer(bubble, answer) {
  const fragment = document.createDocumentFragment();
  for (const line of answer.split('\n')) {
    const heading = line.replace(/^\s*#{1,6}\s+/, '').replace(/\*\*/g, '');
    if (/^\s*\d+[.)]\s+\S/.test(heading)) {
      fragment.append(node('div', heading.trim(), 'answer-heading'));
    } else {
      const row = node('div', '', 'answer-line');
      for (const [index, part] of line.replace(/^\s*[-*]\s+/, '• ').split('**').entries()) {
        row.append(index % 2 ? node('strong', part) : document.createTextNode(part));
      }
      fragment.append(row);
    }
  }
  bubble.replaceChildren(fragment);
}

async function readChatStream(id, message, requestId, onDelta) {
  if (!LexAPI.csrf) await LexAPI.init();
  const options = LexAPI.json('POST', {message, request_id: requestId});
  const response = await fetch(`/api/contracts/${id}/chat`, {
    ...options, credentials: 'same-origin',
    headers: {...options.headers, 'X-CSRF-Token': LexAPI.csrf, Accept: 'application/x-ndjson'},
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.detail || 'Ask AI is temporarily unavailable.');
  }
  if (!response.headers.get('content-type')?.includes('application/x-ndjson')) {
    return response.json();
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const {done, value} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      const lines = buffer.split('\n');
      buffer = done ? '' : lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.event === 'delta') onDelta(event.text);
        if (event.event === 'done') return event;
        if (event.event === 'error') throw new Error(event.message);
      }
      if (done) throw new Error('The answer was interrupted. Please retry.');
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function addMessage(role,content,citations=[],status='completed',requestId=null){const wrap=node('div','',`chat-msg ${role}${status==='failed'?' failed':''}`);wrap.dataset.requestId=requestId||'';const bubble=node('div',content,'bubble');if(role==='assistant')formatAnswer(bubble,content);wrap.append(bubble);if(role==='assistant'&&citations?.length){const refs=citations.map(c=>{let suffix=(c.evidence_ids||[]).join(', ');return `${c.clause||'Clause reference'}${c.page_refs?.length?` · page ${c.page_refs.join(', ')}`:''}${suffix?` · ${suffix}`:''} · ${c.verification||''}`}).join(' | ');wrap.append(node('div',refs,'citation-row'));const copy=node('button','Copy response','copy-response');copy.type='button';copy.onclick=()=>navigator.clipboard?.writeText(content);wrap.append(copy)}if(role==='user'&&(status==='failed'||status==='pending')){if(status==='pending')wrap.append(node('small','Response pending…','citation-row'));const retry=node('button',status==='failed'?'Retry response':'Continue response','retry-response');retry.type='button';retry.onclick=()=>sendQuestion(content,requestId,wrap);wrap.append(retry)}$('#messages').append(wrap);return wrap}
async function sendQuestion(text, requestId = null, existing = null) {
  if (inflight || !active || $('#chat-input').disabled) return;
  const question = String(text || '').trim();
  if (!question) return;
  const id = active;
  const seq = requestSeq;
  const request = requestId || crypto.randomUUID();
  const stillActive = () => seq === requestSeq && active === id;
  const messages = $('#messages');
  const scroll = () => { messages.scrollTop = messages.scrollHeight; };
  inflight = true;
  $('#send-chat').disabled = true;
  $('#chat-input').disabled = true;
  $('#suggestions').hidden = true;
  const questionBubble = existing || addMessage('user', question, [], 'pending', request);
  questionBubble.classList.remove('failed');
  questionBubble.querySelector('.retry-response')?.remove();
  const pending = questionBubble.querySelector('small') || node('small', '', 'citation-row');
  pending.textContent = 'Response pending…';
  questionBubble.append(pending);
  const spinner = node('div', 'Searching the indexed contract evidence…', 'chat-loading');
  messages.append(spinner);
  scroll();

  let draft;
  let answer = '';
  try {
    const result = await readChatStream(id, question, request, delta => {
      if (!stillActive()) return;
      spinner.remove();
      if (!draft) draft = addMessage('assistant', '');
      answer += delta;
      formatAnswer(draft.querySelector('.bubble'), answer);
      scroll();
    });
    if (!stillActive()) return;
    spinner.remove();
    draft?.remove();
    pending.remove();
    addMessage('assistant', result.answer, result.citations);
    $('#chat-input').value = '';
    $('#chat-welcome').hidden = true;
    scroll();
  } catch (error) {
    if (stillActive()) {
      draft?.remove();
      questionBubble.classList.add('failed');
      pending.remove();
      const retry = node('button', 'Retry response', 'retry-response');
      retry.onclick = () => sendQuestion(question, request, questionBubble);
      questionBubble.append(retry);
      toast(error.message);
    }
  } finally {
    spinner.remove();
    inflight = false;
    const disabled = $('#ask-ai').hidden;
    $('#chat-input').disabled = disabled;
    $('#send-chat').disabled = disabled;
  }
}
function renderProgress(j){const sidebarContract=contracts.find(c=>c.id===active);if(sidebarContract&&j.status&&sidebarContract.status!==j.status){sidebarContract.status=j.status;renderList()}const pct=Math.max(0,Math.min(100,Number(j.overall_progress||0)));const selectedContract=contracts.find(c=>c.id===active);if(selectedContract)$('#review-meta').textContent=`${selectedContract.original_filename||'Contract'} · ${selectedContract.contract_type||'Type pending'} · ${statusLabel(j.status)}`;$('#overall-percent').textContent=`${pct}%`;$('#overall-bar').style.width=`${pct}%`;$('#overall-bar').className='overall-bar'+(j.status==='waiting_quota'||j.status==='paused'||j.status==='partial'?' waiting':j.status==='failed'||j.status==='indexing_failed'||j.status==='interrupted'?' failed':j.status==='complete'?' complete':'');$('#processing-stage').textContent=j.current_stage||'Review in progress';$('#processing-status').textContent=String(j.status||'queued').replaceAll('_',' ').toUpperCase();$('#processing-detail').textContent=j.status==='waiting_quota'?'Provider cooldown is active. Processing will resume automatically when the provider permits it.':j.status==='paused'?(j.error_message||'Review paused. The saved checkpoint is preserved.'):j.status==='failed'?(j.error_message||'Review failed. The saved checkpoint may be resumable.'):j.model_fallback_active?`Provider quota reached; continuing with configured fallback model ${j.current_model||''}.`:j.current_model?`${j.current_stage||'Processing'} · ${j.current_model} · validated checkpoint progress`:`${j.current_stage||'Processing'} · real progress from validated review checkpoints`;$('#stages-complete').textContent=`${j.completed_stages||0} of ${j.total_stages||10} stages completed`;$('#eta-label').textContent=durationRange(j.estimated_remaining_min_seconds,j.estimated_remaining_max_seconds,['queued','claiming','running','waiting_quota','quota_scheduled','indexing'].includes(j.status)?j.estimate_status:'stopped');const total=Number(j.total_clauses||0);for(const [key,prefix] of [['primary','primary'],['independent','independent']]){const done=Number(j[key+'_completed_clauses']||0),percent=total?Math.round(done/total*100):0;$('#'+prefix+'-label').textContent=total?`${done} / ${total} clauses — ${percent}%`:['queued','running','waiting_quota'].includes(j.status)?'Clause inventory preparing…':'Clause inventory unavailable';$('#'+prefix+'-bar').style.width=`${percent}%`;const batchesDone=j[prefix+'_completed_batches']||0,batchesTotal=j[prefix+'_total_batches']||0;$('#'+prefix+'-remaining').textContent=total?`Remaining clauses: ${Math.max(0,total-done)} · batches: ${batchesDone}/${batchesTotal} completed`:'Batch totals appear when clause inventory is ready'}
const stageList=$('#stage-list');stageList.replaceChildren();for(const [key,name] of STAGES){let state=j.stage_statuses?.[key]||'pending';if(state==='in_progress')state='in_progress';const item=node('div','',`stage-item ${state}`);item.append(node('i',state==='completed'?'✓':state==='in_progress'?'●':state==='failed'?'!':'○','stage-dot'),node('span',name));const duration=j.stage_durations?.[key];if(duration!=null)item.append(node('small',timeFmt(duration),'stage-duration'));stageList.append(item)}
const quota = ['waiting_quota','quota_scheduled'].includes(j.status);
$('#quota-panel').hidden = !quota;
clearInterval(quotaTimer);
quotaTimer = null;
if (quota) {
  const deadline = Date.parse(j.quota_wait_until);
  const timedReview = j.quota_retry_reason === 'time_budget';
  $('#quota-heading').textContent = timedReview ? 'Next review attempt' : 'Groq cooldown';
  $('#quota-estimate').textContent = 'Your progress is saved. The worker will resume automatically.';
  const tick = () => {
    const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    $('#quota-countdown').textContent = Number.isFinite(deadline)
      ? seconds ? timeFmt(seconds) : 'Resuming shortly'
      : 'Waiting for provider';
  };
  tick();
  quotaTimer = setInterval(tick, 1000);
}

if(j.elapsed_seconds!=null){clockBase=j.elapsed_seconds;clockAt=Date.now();$('#elapsed-time').textContent=timeFmt(clockBase);if(['queued','claiming','running','waiting_quota','quota_scheduled','indexing'].includes(j.status)){if(j.status==='quota_scheduled'){clearInterval(clockTimer);clockTimer=null}else if(!clockTimer)startClock(clockBase)}else{clearInterval(clockTimer);clockTimer=null}}
$('#processing-error').hidden=!j.error_message;$('#processing-error').textContent=j.error_message||'';$('#resume-review').hidden=!['paused','partial','failed','interrupted'].includes(j.status);if(['failed','indexing_failed','paused','partial','interrupted'].includes(j.status))$('#overall-bar').classList.add(['paused','partial'].includes(j.status)?'waiting':'failed')}
async function pollProgress(id,seq){if(seq!==requestSeq||id!==active)return;try{const current=await LexAPI.request(`/api/contracts/${id}`);if(seq!==requestSeq||id!==active)return;if(current.job)renderProgress(current.job);syncReport(current);const status=current.job?.status||current.status;if(['queued','claiming','running','waiting_quota','quota_scheduled','indexing'].includes(status)){schedulePoll(id,seq,['waiting_quota','quota_scheduled'].includes(status)?2500:1200);return}stopPolling();$('#review-meta').textContent=`${current.original_filename||'Contract'} · ${current.contract_type||'Type pending'} · ${statusLabel(current.job?.status||current.status)}`;if(['partial','paused','incomplete','failed','interrupted'].includes(status))$('#resume-review').hidden=false;if(status==='indexing_failed')showIndexRetry();if(!$('#ask-ai').hidden)await loadMessages(id,seq)}catch(e){if(seq===requestSeq&&id===active){$('#processing-detail').textContent='Connection interrupted. Reconnecting to the review status…';schedulePoll(id,seq,3000)}}}
function showIndexRetry(){$('#retry-indexing').hidden=false;$('#retry-indexing').onclick=async()=>{if(!active)return;$('#retry-indexing').disabled=true;try{const result=await apiAction(`/api/contracts/${active}/index/retry`,'POST',{});toast(result.resumed?'Review queued to resume.':'Indexing complete.');await selectContract(active)}catch(e){toast(e.message)}finally{$('#retry-indexing').disabled=false}}}
function safeMeta(v){if(v==null||v==='')return 'Not identified';if(typeof v==='object'){if(v.conflict||v.alternatives?.length)return `Conflicting evidence: ${[v.value,...(v.alternatives||[])].filter(Boolean).map(x=>typeof x==='object'?(x.value||x.raw||JSON.stringify(x)):x).join(' · ')}`;v=v.value??v.normalized??v.raw??v}if(Array.isArray(v))return v.map(x=>typeof x==='object'?(x.name||x.value||JSON.stringify(x)):x).join(', ');return String(v)}
function renderReport(r,meta){const root=$('#report-content');root.replaceChildren();$('#download-report').href=`/api/contracts/${active}/report/download`;const summary=document.createElement('div');summary.className='report-summary';summary.append(node('h2',r.risk||'Review status'),node('p',`Status: ${r.status||meta.review_status}. No findings is not a guarantee of safety.`));root.append(summary);const counts={critical:0,high:0,medium:0,low:0,informational:0};for(const group of ['verified','provisional','unresolved','unsupported'])for(const f of r[group]||[]){const level=String(f.severity||'informational').toLowerCase();if(counts[level]!=null)counts[level]++}const grid=document.createElement('div');grid.className='severity-grid';for(const [s,cl] of [['critical','critical-text'],['high','high-text'],['medium','medium-text'],['low','low-text'],['informational','info-text']]){const card=document.createElement('div');card.className='severity-card';card.append(node('b',String(counts[s]),cl),node('span',s.toUpperCase(),cl));grid.append(card)}root.append(grid);const md=r.metadata||{},parties=md.parties;const items=[['Contract type',r.contract_type||meta.contract_type],['Parties',parties],['Effective date',md.effective_date],['Duration',md.duration],['Survival period',md.survival],['Governing law',md.governing_law],['Venue',md.venue]];const mg=document.createElement('div');mg.className='metadata-grid';for(const [label,val] of items){const d=document.createElement('div');d.append(node('small',label),node('b',safeMeta(val)));mg.append(d)}root.append(mg);const cv=r.coverage||{};root.append(node('div',`Primary coverage ${cv.primary??0}/${cv.expected??0} · Independent coverage ${cv.independent??0}/${cv.expected??0} · ${r.status||meta.review_status}`,'coverage-banner'));for(const [group,title] of [['verified','Verified findings'],['provisional','Provisional findings'],['unresolved','Unresolved issues'],['unsupported','Unsupported findings']]){const list=r[group]||[];if(!list.length)continue;const section=document.createElement('section');section.className='finding-section';section.append(node('h2',`${title} · ${list.length}`));for(const f of list){const det=document.createElement('details');det.className='finding-card';const sum=document.createElement('summary'),sev=String(f.severity||'informational').toLowerCase();sum.append(node('span',sev.toUpperCase(),`severity ${sev==='medium'?'med':sev}`),node('b',f.title||'Finding'),node('small',(f.clauses||[]).join(', ')),node('span',group,'verify-tag'));det.append(sum);const body=document.createElement('div');body.className='finding-body';for(const [label,key] of [['Affected party','party'],['Legal concern','concern'],['Practical impact','impact'],['Recommended action','action'],['Suggested amendment','amendment'],['Verification note','review_reason']])if(f[key]){const p=document.createElement('p');p.append(node('strong',label+': '),document.createTextNode(String(f[key])));body.append(p)}for(const eid of f.evidence||[]){const ev=Array.isArray(r.evidence)?r.evidence.find(x=>x.id===eid):r.evidence?.[eid];if(ev){const q=node('div',`${eid}: ${ev.text||ev.quote||''}`,'finding-quote');body.append(q)}}det.append(body);section.append(det)}root.append(section)}}
function activateTab(tab){currentTab=tab;const ai=tab==='ai'&&!$('#assistant-tab').hidden;$('#assistant-tab').classList.toggle('active',ai);$('#summary-tab').classList.toggle('active',!ai);$('#report-content').hidden=ai||!$('#report-content').children.length;$('#chat-panel').hidden=!ai;$('#processing-panel').hidden=false;}
$('#new-contract').onclick=newContract;$('#mobile-menu').onclick=()=>$('#sidebar').classList.toggle('hidden-mobile');$('#collapse-side').onclick=()=>$('.app-shell').classList.toggle('sidebar-collapsed');$('#history-search').oninput=renderList;$('#logout').onclick=async()=>{try{await LexAPI.request('/api/auth/logout',{method:'POST'});location.href='/login'}catch(e){toast(e.message)}};
$('#summary-tab').onclick=()=>activateTab('summary');$('#assistant-tab').onclick=()=>activateTab('ai');$('#ask-ai').onclick=()=>activateTab('ai');$('#view-report').onclick=()=>{if(!active||$('#view-report').hidden)return;$('#pdf-frame').src=`/api/contracts/${active}/report/pdf`;$('#pdf-dialog').showModal()};$('#close-pdf').onclick=()=>{$('#pdf-dialog').close();$('#pdf-frame').src=''};$('#download-report').onclick=e=>{if(e.currentTarget.hidden)e.preventDefault()};$('#rename-contract').onclick=()=>{const contract=contracts.find(item=>item.id===active);if(contract)renameContract(contract);};$('#resume-review').onclick=async()=>{if(!active)return;try{const d=await LexAPI.request(`/api/contracts/${active}/resume`,LexAPI.json('POST',{}));await selectContract(active);const id=active,seq=requestSeq;schedulePoll(id,seq,500)}catch(e){toast(e.message)}};
$('#browse-file').onclick=()=>$('#file-input').click();const zone=$('#drop-zone');zone.ondragover=e=>{e.preventDefault();zone.classList.add('drag-over')};zone.ondragleave=()=>zone.classList.remove('drag-over');zone.ondrop=e=>{e.preventDefault();zone.classList.remove('drag-over');if(e.dataTransfer.files[0])uploadFile(e.dataTransfer.files[0])};$('#file-input').onchange=e=>{if(e.target.files[0])uploadFile(e.target.files[0])};async function uploadFile(file){if(!/\.(pdf|docx)$/i.test(file.name)){toast('Choose a PDF or DOCX file.');return}if(file.size>LexAPI.maxUploadMB*1024*1024){toast(`File exceeds the ${LexAPI.maxUploadMB} MB upload limit.`);return}$('#browse-file').disabled=true;$('#browse-file').textContent='Uploading 0%';try{await LexAPI.init();const fd=new FormData();fd.append('file',file);const result=await new Promise((resolve,reject)=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/contracts/upload');xhr.withCredentials=true;xhr.setRequestHeader('x-csrf-token',LexAPI.csrf);xhr.upload.onprogress=e=>{if(e.lengthComputable)$('#browse-file').textContent=`Uploading ${Math.round(e.loaded/e.total*100)}%`};xhr.onload=()=>{let data={};try{data=JSON.parse(xhr.responseText)}catch{};xhr.status>=200&&xhr.status<300?resolve(data):reject(new Error(data.detail||'Upload failed.'))};xhr.onerror=()=>reject(new Error('Upload connection failed.'));xhr.send(fd)});active=result.contract_id;await loadContracts()}catch(e){toast(e.message)}finally{$('#browse-file').disabled=false;$('#browse-file').textContent='Browse files';$('#file-input').value=''}}
$('#chat-form').onsubmit=e=>{e.preventDefault();sendQuestion($('#chat-input').value)};$('#chat-input').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();$('#chat-form').requestSubmit()}};$('#suggestions').onclick=e=>{if(e.target.tagName==='BUTTON')sendQuestion(e.target.textContent)};
init();})();
