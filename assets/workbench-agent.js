'use strict';
/* "Ask your agent": a column that is always on screen. It turns what the dashboard shows (the project, an area,
   a selected function, a search) into ready requests for Claude Code or Codex. Nothing is sent from here: the
   person reads, completes and copies the request into the agent chat. */
window.createCgAgent=({state,el,tr})=>{
  const $=id=>document.getElementById(id);
  const it=()=>window.cgI18n&&window.cgI18n.language==='it';
  // Names come from the analysed project: only plain identifier and path characters reach a request.
  const safe=value=>{const text=String(value||'').trim();return /^[\w./:@+~\- ]{1,120}$/.test(text)?text:'';};
  const blank=()=>it()?'[descrivi la modifica]':'[describe the change]';
  let selected=-1;

  function suggestions(){
    const items=[], detail=state.view==='graph'&&state.symbol!==null?state.detail:null, query=safe($('search')?.value);
    if(detail&&safe(detail.name)){
      const name=safe(detail.name), where=`${safe(detail.file)}:${detail.line}`;
      items.push(it()?
        [`Cosa si rompe se cambio ${name}?`,`Usa code-graph per mostrarmi cosa può rompersi se modifico ${name} (${where}): i chiamanti fino a tre livelli, i client HTTP che la raggiungono e i test da lanciare. Non modificare ancora niente.`]:
        [`What breaks if I change ${name}?`,`Use code-graph to show me what could break if I change ${name} (${where}): its callers up to three levels, the HTTP clients that reach it and the tests to run. Do not edit yet.`]);
      items.push(it()?
        [`Spiegami ${name}`,`Usa code-graph per spiegarmi cosa fa ${name} (${where}), chi la chiama e cosa chiama, con riferimenti a file e riga.`]:
        [`Explain ${name}`,`Use code-graph to explain what ${name} (${where}) does, who calls it and what it calls, with file and line references.`]);
      items.push(it()?
        [`Modifica ${name}`,`Usa code-graph per preparare questa modifica a ${name} (${where}): ${blank()}. Mostrami i punti da cambiare, l'impatto e i test da lanciare, poi il piano prima di modificare.`]:
        [`Change ${name}`,`Use code-graph to prepare this change to ${name} (${where}): ${blank()}. Show me the places to edit, the impact and the tests to run, then the plan before editing.`]);
    }else if(state.view==='graph'&&state.area&&state.area!=='.'){
      const area=safe($('area-name')?.textContent)||safe(state.area);
      if(area)items.push(it()?
        [`Spiegami l'area ${area}`,`Usa code-graph per spiegarmi l'area ${area}: i suoi file, i punti d'ingresso e il codice fuori dall'area che dipende da lei, con riferimenti a file e riga.`]:
        [`Explain the ${area} area`,`Use code-graph to explain the ${area} area: its files, entry points and the code outside it that depends on it, with file and line references.`]);
    }
    if(query)items.push(it()?
      [`Trova il codice per «${query}»`,`Usa code-graph per trovare il codice di questa richiesta: ${query}. Mostrami i punti candidati con file e riga, i loro chiamanti e i test da lanciare.`]:
      [`Find the code for “${query}”`,`Use code-graph to find the code for this request: ${query}. Show me the candidate places with file and line references, their callers and the tests to run.`]);
    // With a function selected the column is shared with its detail: keep its own requests and one general one.
    const general=(it()?[
      ['Dove intervengo per una richiesta?',`Usa code-graph per indagare questa modifica: ${blank()}. Mostrami dove intervenire con riferimenti a file e riga, cosa potrebbe esserne toccato e quali test lanciare. Mostrami il piano prima di modificare.`],
      ['Cosa va sistemato?','Usa code-graph per eseguire check su questo progetto. Raggruppa i rilievi di sicurezza e i possibili difetti, conferma ciascuno nel sorgente e proponi le correzioni più piccole con i test da lanciare. Non modificare ancora niente.'],
      ['Richieste HTTP senza endpoint','Usa code-graph per elencare le richieste HTTP di questo progetto che non raggiungono nessuna route e, per ciascuna, dimmi se l\'endpoint manca, è stato rinominato o sta in un altro servizio, con file e riga. Non modificare ancora niente.'],
      ['Rivedi la mia ultima modifica','Usa code-graph per rivedere cosa ha toccato la mia modifica rispetto a HEAD: firme cambiate, nuovi rilievi e test da lanciare.'],
      ['Spiegami questo progetto','Usa code-graph per spiegarmi come è organizzato questo progetto: le aree principali, i punti d\'ingresso e come si chiamano tra loro, con riferimenti a file e riga.']
    ]:[
      ['Where do I change the code for a request?',`Use code-graph to investigate this change: ${blank()}. Show me where to intervene with file and line references, what could be affected and which tests to run. Show me the plan before editing.`],
      ['What needs fixing?','Use code-graph to run check on this project. Group the security findings and the possible defects, confirm each one in the source and propose the smallest fixes with the tests to run. Do not edit yet.'],
      ['HTTP requests with no endpoint','Use code-graph to list the HTTP requests in this project that reach no route and, for each one, tell me whether the endpoint is missing, was renamed or lives in another service, with file and line references. Do not edit yet.'],
      ['Review my last change','Use code-graph to review what my change touched compared with HEAD: changed signatures, new findings and the tests to run.'],
      ['Explain this project','Use code-graph to explain how this project is organised: its main areas, entry points and how they call each other, with file and line references.']
    ]);
    items.push(...(detail?general.slice(0,1):general));
    return items;
  }

  function choose(items,index){
    selected=index;
    $('agent-prompt').value=items[index][1];
    for(const [position,node] of [...$('agent-suggestions').children].entries())node.setAttribute('aria-pressed',String(position===index));
    $('agent-copied').textContent='';
  }

  function refresh(){
    const box=$('agent-suggestions');if(!box)return;
    const items=suggestions(),keep=$('agent-prompt').value&&selected<0;
    box.replaceChildren(...items.map(([label],index)=>{const node=el('button',label,'agent-suggestion');node.type='button';node.setAttribute('aria-pressed','false');node.onclick=()=>choose(items,index);return node;}));
    if(!keep)choose(items,0);
  }

  async function copy(){
    const text=$('agent-prompt').value;
    try{await navigator.clipboard.writeText(text);}
    catch{$('agent-prompt').select();document.execCommand('copy');}
    $('agent-copied').textContent=tr('Copiata: incollala nella chat dell’agente.');
  }

  $('agent-copy').onclick=()=>copy().catch(()=>{$('agent-copied').textContent=tr('Copia non riuscita: seleziona il testo e copialo a mano.');});
  $('agent-prompt').addEventListener('input',()=>{selected=-1;$('agent-copied').textContent='';});
  let timer=0;
  $('search').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(refresh,350);});
  window.addEventListener('cg-preferences',()=>{selected=0;$('agent-prompt').value='';refresh();});
  return {refresh};
};
