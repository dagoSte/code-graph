'use strict';
/* "Ask your agent": a column that is always on screen. It turns what the dashboard shows (the project, an area,
   a selected function, a search) into ready requests, and runs them with Codex or Claude on request:
   - a question runs read-only (POST /api/ask) and its answer streams into the column;
   - a change is created (POST /api/changes) and its plan starts; editing still waits for approval in
     "Change with an agent".
   Nothing runs without a click and the session consent the change flow already asks for. */
/* One readable line per agent event, shared by the run window and "Change with an agent":
   a label in words and what happened, with code-graph tools named by what they do. */
window.cgEventText=(event,tr)=>{
  const outer=event||{},inner=outer.kind==='agent'&&outer.data&&outer.data.kind?outer.data:outer,d=inner.data||{},k=inner.kind||'other';
  const TOOLS={cg_search:'cerca nel codice',cg_find:'cerca nel codice',cg_locate:'cerca dove intervenire',cg_source:'legge il sorgente',cg_read:'legge il sorgente',
    cg_callers:'cerca chi la chiama',cg_callees:'cerca cosa chiama',cg_impact:'calcola l’impatto e i test',cg_prepare:'prepara il contesto',cg_verify_plan:'trova i test da lanciare',
    cg_show:'legge un simbolo',cg_flows:'legge la mappa funzionale',cg_index:'aggiorna l’indice',cg_review:'confronta prima e dopo',cg_check:'esegue i controlli',
    Read:'legge un file',Grep:'cerca nel testo',Glob:'elenca file',Edit:'modifica un file',Write:'scrive un file'};
  const short=(value,n=140)=>{const text=String(value??'').replace(/\s+/g,' ').trim();return text.length>n?text.slice(0,n-1)+'…':text;};
  const clock=seconds=>{const s=Math.max(0,Math.round(seconds));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');};
  const subject=input=>{if(!input||typeof input!=='object')return short(input,90);for(const key of ['query','q','pattern','symbol','name','id','path','file_path','file','selector','intent'])if(input[key])return short(input[key],90);return '';};
  const L=label=>tr(label);
  if(k==='tool'){const raw=String(d.name||''),name=raw.replace(/^mcp__[^_]+(?:-[^_]+)*__/,'').replace(/^code-graph__/,'');const what=TOOLS[name]?tr(TOOLS[name]):name;const about=subject(d.input);
    const state=d.status==='error'?' · '+tr('non riuscito'):'';return {kind:'tool',label:L('Strumento'),text:what+(about?' «'+about+'»':'')+state};}
  if(k==='file')return {kind:'file',label:L('File'),text:(d.change==='add'?tr('crea'):d.change==='delete'?tr('elimina'):tr('modifica'))+' '+short(d.path)};
  if(k==='command')return {kind:'command',label:L('Comando'),text:short(d.command)+(d.exit!==null&&d.exit!==undefined?' · '+tr('uscita')+' '+d.exit:'')};
  if(k==='usage'){const parts=[];if(d.input_tokens!=null)parts.push(tr('ingresso')+' '+d.input_tokens);if(d.output_tokens!=null)parts.push(tr('uscita')+' '+d.output_tokens);if(d.cached_input_tokens)parts.push(tr('in cache')+' '+d.cached_input_tokens);if(d.cost_usd!=null)parts.push(d.cost_usd+' USD');return {kind:'usage',label:L('Token'),text:parts.join(' · ')};}
  if(k==='start')return {kind:'start',label:L('Avvio'),text:(d.client==='claude'?'Claude':d.client==='codex'?'Codex':short(d.client))+(d.mode?' · '+(d.mode==='read'?tr('sola lettura'):d.mode==='write'?tr('scrittura nella copia isolata'):short(d.mode)):'')};
  if(k==='end')return {kind:'end',label:L('Fine'),text:(d.status==='done'?tr('completata'):d.status==='cancelled'?tr('fermata'):d.status==='failed'?tr('non riuscita'):short(d.status))+(d.duration_s!==undefined?' · '+clock(d.duration_s):'')};
  if(k==='message')return {kind:'message',label:L('Agente'),text:short(inner.text,600)};
  if(k==='reasoning')return {kind:'reasoning',label:L('Ragiona'),text:short(inner.text,300)};
  if(k==='error')return {kind:'error',label:L('Errore'),text:short(inner.text,400)};
  if(k==='state')return {kind:'state',label:L('Stato'),text:short(inner.text||d.state)};
  if(k==='test')return {kind:'test',label:L('Test'),text:short(inner.text)};
  if(k==='warning')return {kind:'warning',label:L('Avviso'),text:short(inner.text)};
  if(k==='step')return {kind:'step',label:L('Passo'),text:short(inner.text)};
  return {kind:'other',label:L('Evento'),text:short(inner.text||d.type||'')};
};
window.createCgAgent=({state,el,tr,api,showError,change})=>{
  const $=id=>document.getElementById(id);
  const it=()=>window.cgI18n&&window.cgI18n.language==='it';
  // Names come from the analysed project: only plain identifier and path characters reach a request.
  const safe=value=>{const text=String(value||'').trim();return /^[\w./:@+~\- ]{1,120}$/.test(text)?text:'';};
  const blank=()=>it()?'[descrivi la modifica]':'[describe the change]';
  const PLACEHOLDER=/\[(descrivi la modifica|describe the change)\]/;
  // The column keeps the last KEEP runs of this page; older ones are dropped, never silently replaced mid-run.
  const KEEP=20;
  // owned: the field holds what the person wrote (or emptied on purpose), so a refresh must not replace it.
  let selected=-1,kind='ask',runs=[],timer=0,clients=null,viewing=null,expanded=false,owned=false,chosenLabel='';

  function suggestions(){
    const items=[], detail=state.view==='graph'&&state.symbol!==null?state.detail:null, query=safe($('search')?.value);
    if(detail&&safe(detail.name)){
      const name=safe(detail.name), where=`${safe(detail.file)}:${detail.line}`;
      items.push(it()?
        [`Cosa si rompe se cambio ${name}?`,`Usa code-graph per mostrarmi cosa può rompersi se modifico ${name} (${where}): i chiamanti fino a tre livelli, i client HTTP che la raggiungono e i test da lanciare. Non modificare niente.`,'ask']:
        [`What breaks if I change ${name}?`,`Use code-graph to show me what could break if I change ${name} (${where}): its callers up to three levels, the HTTP clients that reach it and the tests to run. Do not edit anything.`,'ask']);
      items.push(it()?
        [`Spiegami ${name}`,`Usa code-graph per spiegarmi cosa fa ${name} (${where}), chi la chiama e cosa chiama, con riferimenti a file e riga.`,'ask']:
        [`Explain ${name}`,`Use code-graph to explain what ${name} (${where}) does, who calls it and what it calls, with file and line references.`,'ask']);
      items.push(it()?
        [`Modifica ${name}`,`Modifica ${name} (${where}): ${blank()}.`,'change']:
        [`Change ${name}`,`Change ${name} (${where}): ${blank()}.`,'change']);
    }else if(state.view==='graph'&&state.area&&state.area!=='.'){
      const area=safe($('area-name')?.textContent)||safe(state.area);
      if(area)items.push(it()?
        [`Spiegami l'area ${area}`,`Usa code-graph per spiegarmi l'area ${area}: i suoi file, i punti d'ingresso e il codice fuori dall'area che dipende da lei, con riferimenti a file e riga.`,'ask']:
        [`Explain the ${area} area`,`Use code-graph to explain the ${area} area: its files, entry points and the code outside it that depends on it, with file and line references.`,'ask']);
    }
    if(query)items.push(it()?
      [`Trova il codice per «${query}»`,`Usa code-graph per trovare il codice di questa richiesta: ${query}. Mostrami i punti candidati con file e riga, i loro chiamanti e i test da lanciare.`,'ask']:
      [`Find the code for “${query}”`,`Use code-graph to find the code for this request: ${query}. Show me the candidate places with file and line references, their callers and the tests to run.`,'ask']);
    // With a function selected the column is shared with its detail: keep its own requests and one general one.
    const general=(it()?[
      ['Spiegami questo progetto','Usa code-graph per spiegarmi come è organizzato questo progetto: le aree principali, i punti d\'ingresso e come si chiamano tra loro, con riferimenti a file e riga.','ask'],
      ['Dove intervengo per una richiesta?',`Usa code-graph per capire dove intervenire per questa richiesta: ${blank()}. Mostrami i punti con riferimenti a file e riga, cosa potrebbe esserne toccato e quali test lanciare. Non modificare niente.`,'ask'],
      ['Cosa va sistemato?','Usa code-graph per eseguire check su questo progetto. Raggruppa i rilievi di sicurezza e i possibili difetti, conferma ciascuno nel sorgente e proponi le correzioni più piccole con i test da lanciare. Non modificare niente.','ask'],
      ['Richieste HTTP senza endpoint','Usa code-graph per elencare le richieste HTTP di questo progetto che non raggiungono nessuna route e, per ciascuna, dimmi se l\'endpoint manca, è stato rinominato o sta in un altro servizio, con file e riga. Non modificare niente.','ask'],
      ['Rivedi la mia ultima modifica','Usa code-graph per rivedere cosa ha toccato la mia modifica rispetto a HEAD: firme cambiate, nuovi rilievi e test da lanciare.','ask'],
      ['Fai una modifica',`${blank()}.`,'change']
    ]:[
      ['Explain this project','Use code-graph to explain how this project is organised: its main areas, entry points and how they call each other, with file and line references.','ask'],
      ['Where do I change the code for a request?',`Use code-graph to find where to work for this request: ${blank()}. Show me the places with file and line references, what could be affected and which tests to run. Do not edit anything.`,'ask'],
      ['What needs fixing?','Use code-graph to run check on this project. Group the security findings and the possible defects, confirm each one in the source and propose the smallest fixes with the tests to run. Do not edit anything.','ask'],
      ['HTTP requests with no endpoint','Use code-graph to list the HTTP requests in this project that reach no route and, for each one, tell me whether the endpoint is missing, was renamed or lives in another service, with file and line references. Do not edit anything.','ask'],
      ['Review my last change','Use code-graph to review what my change touched compared with HEAD: changed signatures, new findings and the tests to run.','ask'],
      ['Make a change',`${blank()}.`,'change']
    ]);
    items.push(...(detail?general.slice(0,1):general));
    return items;
  }

  function mode(){
    const change=kind==='change';
    $('agent-run').textContent=change?tr('Crea la modifica e prepara il piano'):tr('Esegui con l’agente');
    for(const node of document.querySelectorAll('input[name=agent-kind]'))node.checked=node.value===kind;
    $('agent-prompt').placeholder=change?tr('Descrivi la modifica: cosa deve cambiare e dove.'):tr('Scrivi una domanda sul progetto, per esempio: come funziona il login? dove si calcolano i prezzi?');
    $('agent-mode').textContent=change?tr('Modifica: l’agente prepara il piano in una copia isolata; cambia i file solo dopo la tua approvazione in «Modifica con un agente».'):tr('Domanda in sola lettura: l’agente legge il codice con code-graph e non modifica niente.');
  }

  function choose(items,index,manual=false){
    selected=index;owned=false;kind=items[index][2];chosenLabel=manual?items[index][0]:'';
    $('agent-prompt').value=items[index][1];
    for(const [position,node] of [...$('agent-suggestions').children].entries())node.setAttribute('aria-pressed',String(position===index));
    $('agent-copied').textContent='';$('agent-status').textContent='';mode();
    const hole=PLACEHOLDER.exec(items[index][1]);
    if(hole&&kind==='change'){const box=$('agent-prompt');box.focus({preventScroll:true});box.setSelectionRange(hole.index,hole.index+hole[0].length);}
  }

  function refresh(){
    const box=$('agent-suggestions');if(!box)return;
    const items=suggestions(),keep=owned;
    box.replaceChildren(...items.map(([label,,type],index)=>{const node=el('button',label,'agent-suggestion'+(type==='change'?' change':''));node.type='button';node.setAttribute('aria-pressed','false');node.onclick=()=>choose(items,index,true);return node;}));
    // A suggestion the person clicked stays chosen while still on offer (a theme change or a redraw must not swap it).
    const label=selected>=0&&chosenLabel,again=label?items.findIndex(item=>item[0]===label):-1;
    if(!keep)choose(items,again>=0?again:0);
    loadClients();
  }

  async function loadClients(){
    if(clients||!change())return;
    try{
      const result=await change().agents();clients=result.clients||[];
      const select=$('agent-client'),usable=clients.filter(c=>c.available);
      select.replaceChildren(...clients.map(c=>{const o=el('option',(c.client==='codex'?'Codex':'Claude')+(c.available?'':' · '+tr('non disponibile')));o.value=c.client;o.disabled=!c.available;return o;}));
      if(usable.length)select.value=usable[0].client;
      $('agent-run').disabled=!usable.length;
      if(!usable.length)$('agent-status').textContent=tr('Nessun agente installato: installa e collega Codex o Claude Code.');
    }catch(error){clients=null;}
  }

  async function copy(){
    const text=$('agent-prompt').value;
    try{await navigator.clipboard.writeText(text);}
    catch{$('agent-prompt').select();document.execCommand('copy');}
    $('agent-copied').textContent=tr('Copiata: incollala nella chat dell’agente.');
  }

  async function post(path,body){return api(path,{method:'POST',body:JSON.stringify({generation:state.generation,...body})});}

  async function run(){
    const text=$('agent-prompt').value.trim(),client=$('agent-client').value;
    if(!text){$('agent-status').textContent=tr('Scrivi la richiesta.');return;}
    const hole=PLACEHOLDER.exec(text);
    if(hole){const box=$('agent-prompt');box.focus();box.setSelectionRange(box.value.indexOf(hole[0]),box.value.indexOf(hole[0])+hole[0].length);$('agent-status').textContent=tr('Completa la parte tra parentesi quadre prima di eseguire.');return;}
    if(!client){$('agent-status').textContent=tr('Nessun agente installato: installa e collega Codex o Claude Code.');return;}
    if(!await change().consent()){$('agent-status').textContent=tr('Serve il consenso per far partire un agente.');return;}
    $('agent-run').disabled=true;
    try{
      if(kind==='change'){
        const reviewer=client==='codex'?'claude':'codex';
        const created=await post('/api/changes',{intent:text,author:client,reviewer});
        await post('/api/change/action',{id:created.data.id,action:'plan'});
        $('agent-status').textContent=tr('Modifica creata: l’agente sta preparando il piano.');
        await change().show(created.data.id);
      }else{
        const detail=state.view==='graph'&&state.symbol!==null?state.detail:null;
        const result=await post('/api/ask',{client,question:text,...(detail?{symbol:`${detail.file}:${detail.line} ${detail.name}`}:{})});
        const item={run:result.run,client:result.client,question:text,status:result.status,events:[],next:0,result:null,started:Date.now()};
        runs.unshift(item);runs=runs.filter((run,index)=>index<KEEP||['starting','running'].includes(run.status));
        $('agent-status').textContent='';renderRuns();openRun(item);poll();
      }
    }finally{$('agent-run').disabled=false;}
  }

  // One line per run: status, time, agent and question; the answer opens in the run window.
  function renderRuns(){
    const box=$('agent-output'),section=$('agent-history');
    section.hidden=!runs.length;section.classList.toggle('expanded',expanded);
    $('agent-history-count').textContent=runs.length?`· ${runs.length}`:'';
    const toggle=$('agent-history-toggle');
    toggle.hidden=runs.length<2;toggle.setAttribute('aria-expanded',String(expanded));
    toggle.textContent=expanded?tr('Mostra solo l’ultima'):tr('Mostra tutte');
    $('agent-history-clear').hidden=!runs.some(item=>!['starting','running'].includes(item.status));
    box.replaceChildren(...runs.map(item=>{
      const row=el('button',undefined,'agent-row status-'+(['starting','running'].includes(item.status)?'running':item.status||'running'));row.type='button';
      row.setAttribute('aria-label',`${tr('Apri')}: ${item.question.slice(0,120)}`);
      const time=new Date(item.started||Date.now()).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
      const meta=el('span',undefined,'agent-row-meta');
      meta.append(el('span','', 'dot'),el('span',`${time} · ${item.client==='codex'?'Codex':'Claude'} · ${label(item.status)}`));
      row.append(meta,el('span',item.question,'agent-row-question'));
      const answer=item.result&&(item.result.text||item.result.summary);
      if(answer)row.append(el('span',String(answer).replace(/```[\s\S]*?(```|$)/g,' ').replace(/[#*`>]+/g,'').replace(/\s+/g,' ').trim().slice(0,280),'agent-row-preview'));
      else if(['starting','running'].includes(item.status)){const last=item.events.slice(-1)[0];row.append(el('span',last?window.cgEventText(last,tr).text.slice(0,160)||window.cgEventText(last,tr).label:tr('L’agente sta partendo…'),'agent-row-preview step'));}
      row.onclick=()=>openRun(item);
      const li=el('li');li.append(row);return li;
    }));
    renderDialog();
  }

  function label(status){return status==='done'?tr('completata'):['running','starting'].includes(status)?tr('in corso…'):status==='cancelled'?tr('fermata'):status==='failed'?tr('non riuscita'):tr(status||'');}
  function clock(ms){const s=Math.max(0,Math.round(ms/1000));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');}
  // The run window: every step of one run, for sessions longer than a glance at the column.
  function openRun(item){viewing=item;renderDialog();const dialog=$('agent-run-dialog');if(!dialog.open)dialog.showModal();}
  function renderDialog(){
    const dialog=$('agent-run-dialog');if(!viewing||!dialog)return;
    const item=viewing,active=['starting','running'].includes(item.status);
    const last=item.events.slice(-1)[0],elapsed=active?Date.now()-(item.started||Date.now()):(last&&last.kind==='end'&&last.data&&last.data.duration_s!==undefined?last.data.duration_s*1000:Date.now()-(item.started||Date.now()));
    $('agent-run-meta').textContent=`${item.client==='codex'?'Codex':'Claude'} · ${label(item.status)} · ${clock(elapsed)}`;
    $('agent-run-question').textContent=item.question;
    const list=$('agent-run-events'),stick=list.scrollTop+list.clientHeight>=list.scrollHeight-8;
    list.replaceChildren(...item.events.filter(event=>event.kind!=='other').slice(-400).map(event=>{const line=window.cgEventText(event,tr),li=el('li');li.append(el('time',typeof event.t==='string'?event.t.slice(11,19):''),el('span',line.label,'k '+line.kind),el('span',line.text,'x'));return li;}));
    if(!item.events.length)list.append(el('li',tr('in attesa del primo passo…'),'hint'));
    if(stick)list.scrollTop=list.scrollHeight;
    const answer=item.result&&(item.result.text||item.result.summary);
    const box=$('agent-run-answer'),key=answer?item.run+':'+String(answer).length:'';
    if(box.dataset.key!==key){box.dataset.key=key;box.hidden=!answer;box.replaceChildren(...(answer?markdown(String(answer)):[]));box.scrollTop=0;}
    // The steps stay open while the agent works and fold away once the answer is there.
    const steps=$('agent-run-steps'),phase=item.run+':'+(active?'active':'done');
    if(steps.dataset.phase!==phase){steps.dataset.phase=phase;steps.open=active||!answer;}
    $('agent-run-step-count').textContent=item.events.length?`· ${item.events.length}`:'';
    $('agent-run-stop').disabled=!active;$('agent-run-copy').disabled=!answer;
  }
  // A small Markdown reader for answers: headings, lists, code blocks, inline code and bold.
  // It builds nodes with textContent only, so nothing in an answer can become markup.
  function inline(text){
    const parts=[];const re=/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g;let at=0,match;
    while((match=re.exec(text))){if(match.index>at)parts.push(document.createTextNode(text.slice(at,match.index)));const token=match[0];parts.push(token[0]==='`'?el('code',token.slice(1,-1)):el('strong',token.slice(2,-2)));at=match.index+token.length;}
    if(at<text.length)parts.push(document.createTextNode(text.slice(at)));
    return parts;
  }
  function markdown(text){
    const out=[],lines=text.replace(/\r\n?/g,'\n').split('\n');let list=null,paragraph=[];
    const flush=()=>{if(paragraph.length){const p=el('p');p.append(...inline(paragraph.join(' ')));out.push(p);paragraph=[];}};
    const close=()=>{list=null;};
    for(let index=0;index<lines.length;index++){
      const line=lines[index];
      if(/^\s*```/.test(line)){flush();close();const code=[];while(++index<lines.length&&!/^\s*```/.test(lines[index]))code.push(lines[index]);const pre=el('pre');pre.append(el('code',code.join('\n')));out.push(pre);continue;}
      const heading=/^(#{1,4})\s+(.*)$/.exec(line);
      if(heading){flush();close();const h=el(heading[1].length<=2?'h3':'h4');h.append(...inline(heading[2]));out.push(h);continue;}
      const item=/^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/.exec(line);
      if(item){flush();const tag=item[1]?'ol':'ul';if(!list||list.tagName.toLowerCase()!==tag){list=el(tag);out.push(list);}const li=el('li');li.append(...inline(item[2]));list.append(li);continue;}
      if(!line.trim()){flush();close();continue;}
      if(list&&/^\s{2,}\S/.test(line)){list.lastChild.append(document.createTextNode(' '+line.trim()));continue;}
      close();paragraph.push(line.trim());
    }
    flush();return out;
  }

  async function poll(){
    clearTimeout(timer);const open=runs.filter(item=>['starting','running'].includes(item.status));if(!open.length)return;
    try{for(const item of open){const result=await api('/api/ask/events?'+new URLSearchParams({run:item.run,since:String(item.next)}));item.events.push(...result.events);item.next=result.events.length?result.events[result.events.length-1].seq:item.next;item.status=result.status;item.result=result.result;}renderRuns();}
    catch(error){showError(error);return;}
    timer=setTimeout(poll,1000);
  }
  // While a run is open in the window its clock keeps moving between two polls.
  setInterval(()=>{if(viewing&&$('agent-run-dialog').open&&['starting','running'].includes(viewing.status))renderDialog();},1000);

  $('agent-run-close').onclick=()=>$('agent-run-dialog').close();
  $('agent-run-copy').onclick=async()=>{const answer=viewing&&viewing.result&&(viewing.result.text||viewing.result.summary);const text=answer?String(answer):'';try{await navigator.clipboard.writeText(text);}catch{}};
  $('agent-run-stop').onclick=async()=>{if(!viewing)return;try{const result=await post('/api/ask/cancel',{run:viewing.run});viewing.status=['starting','running'].includes(result.status)?result.status:'running';renderRuns();poll();}catch(error){showError(error);}};
  // The kind is explicit: a free request keeps the kind shown here, whatever suggestion came before.
  for(const node of document.querySelectorAll('input[name=agent-kind]'))node.addEventListener('change',()=>{if(node.checked){kind=node.value;mode();}});
  // With a function selected the request folds into its title row, so the function detail is in view;
  // the toggle opens it again, and leaving the function opens it by itself.
  let folded=false;
  function fold(value){folded=value;$('agent-dock').classList.toggle('folded',folded);const toggle=$('agent-toggle');toggle.setAttribute('aria-expanded',String(!folded));toggle.textContent=folded?tr('Scrivi una richiesta'):tr('Riduci');}
  $('agent-toggle').onclick=()=>{fold(!folded);if(!folded)$('agent-prompt').focus({preventScroll:true});};
  let hadSymbol=$('workspace').classList.contains('has-symbol');
  new MutationObserver(()=>{const has=$('workspace').classList.contains('has-symbol');if(has!==hadSymbol){hadSymbol=has;fold(has);}}).observe($('workspace'),{attributes:true,attributeFilter:['class']});
  fold(hadSymbol);
  $('agent-clear').onclick=()=>{selected=-1;owned=true;kind='ask';$('agent-prompt').value='';for(const node of $('agent-suggestions').children)node.setAttribute('aria-pressed','false');$('agent-copied').textContent='';$('agent-status').textContent='';mode();$('agent-prompt').focus();};
  $('agent-history-toggle').onclick=()=>{expanded=!expanded;renderRuns();};
  $('agent-history-clear').onclick=()=>{runs=runs.filter(item=>['starting','running'].includes(item.status));expanded=false;renderRuns();};
  $('agent-copy').onclick=()=>copy().catch(()=>{$('agent-copied').textContent=tr('Copia non riuscita: seleziona il testo e copialo a mano.');});
  $('agent-run').onclick=()=>run().catch(error=>{$('agent-run').disabled=false;showError(error);});
  $('agent-prompt').addEventListener('input',()=>{selected=-1;owned=true;$('agent-copied').textContent='';$('agent-status').textContent='';});
  let typing=0;
  $('search').addEventListener('input',()=>{clearTimeout(typing);typing=setTimeout(refresh,350);});
  // A theme or language change keeps what the person wrote, where the cursor was and the request type.
  // Only a request that is still an untouched suggestion is rewritten, in the new language.
  let language=it();
  window.addEventListener('cg-preferences',()=>{
    const changed=language!==it();language=it();fold(folded);
    if(!changed){mode();renderRuns();return;}
    const box=$('agent-prompt'),start=box.selectionStart,end=box.selectionEnd;
    if(owned){refresh();mode();if(document.activeElement===box)box.setSelectionRange(start,end);}
    else{const index=selected;refresh();const nodes=$('agent-suggestions').children;if(index>=0&&index<nodes.length)nodes[index].click();}
    renderRuns();
  });
  // Other views hand a request to the column: it shows there, with its type, and runs on the same path
  // (consent, history, run window). run:false only fills the field and focuses it.
  async function send({text='',kind:type='ask',run:go=true}={}){
    fold(false);
    const box=$('agent-prompt');box.value=text;selected=-1;owned=true;chosenLabel='';kind=type==='change'?'change':'ask';
    for(const node of $('agent-suggestions').children)node.setAttribute('aria-pressed','false');
    $('agent-copied').textContent='';$('agent-status').textContent='';mode();
    $('agent-dock').scrollIntoView({block:'nearest',behavior:'smooth'});box.focus({preventScroll:true});
    if(go&&text.trim())await run().catch(error=>{$('agent-run').disabled=false;showError(error);});
  }
  return {refresh,send};
};
