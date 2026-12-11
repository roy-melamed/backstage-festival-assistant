/* Runs on the configured team's Jira board only. No access to sign-in pages or cookies. */
(() => {
  'use strict';
  const p = MICHAEL_BOARD_PLAN;
  const path = new RegExp('^/jira/software/(?:c/)?projects/' + p.projectKey + '/boards/([0-9]+)/*$');
  const id = location.pathname.match(path)?.[1];
  if (!id || location.origin !== 'https://' + p.site || p.action !== 'add-missing-columns' || p.allowDelete !== false) return;
  const sameBoard = () => {
    if (location.pathname.match(path)?.[1] !== id) throw Error('Board changed. Stopped.');
  };
  const delay = ms => new Promise(r => setTimeout(r,ms));
  const visible = el => el && !!el.getClientRects().length && !el.disabled && el.getAttribute('aria-disabled') !== 'true';
  const find = (root, selector) => [...root.querySelectorAll(selector)].filter(visible);
  const name = x => (x || '').trim().replace(/\s+/g,' ').toLowerCase();
  const label = b => name(b.getAttribute('aria-label') || b.title || b.textContent);
  const panel = document.createElement('aside');
  const view = panel.attachShadow({mode:'open'});
  const status = document.createElement('div');
  const button = document.createElement('button');
  panel.style.cssText='position:fixed;right:18px;bottom:60px;z-index:2147483646;width:310px';
  status.style.cssText='background:#10284a;color:white;border-radius:10px 10px 0 0;padding:14px;font:14px/1.5 system-ui;white-space:pre-line';
  button.style.cssText='width:100%;background:#1464d4;color:white;padding:12px;border:0;border-radius:0 0 10px 10px;cursor:pointer;font:bold 14px system-ui';
  button.textContent='Run Michael’s board setup';
  status.textContent='Michael v5 · '+p.projectKey+'\nVerify columns and correct categories only for this setup’s project statuses. No cards will move.';
  view.append(status,button);
  document.body.append(panel);
  async function read(url) {
    sameBoard();
    const res = await fetch(url,{method:'GET',cache:'no-store',redirect:'error',headers:{Accept:'application/json'}});
    if(!res.ok)throw Error('Jira returned '+res.status+' for '+url.split('?')[0]);
    return res.json();
  }
  const agile='/rest/agile/1.0/board/'+id;
  const project='/rest/api/3/project/'+p.projectKey;
  async function account() {
    const who=await read('/rest/api/3/myself');
    if(who.accountId!==p.account || !who.active)throw Error('Open this board as Agents. No other account is allowed.');
  }
  const categories = new Map([
    ...['Code Review','Ready For Testing','Testing','QA Failed','Evidence Review','Approved'].map(n=>[n,'IN_PROGRESS']),
    ...['Deployed to Production','Removed from MVP','Demo verified'].map(n=>[n,'DONE'])
  ]);
  const confirmed = new Map(Object.entries(p.confirmedIds || {}));
  async function audit() {
    const [config,types]=await Promise.all([read(agile+'/configuration'),read(project+'/statuses')]);
    const cols=config.columnConfig?.columns;
    const list=types.find(t=>t.name==='Task')?.statuses;
    if(!cols?.length || !list?.length)throw Error('Cannot confirm board or Task workflow.');
    const missing=[],check=[],mapped=new Map();
    for(const n of p.columns){
      const c=cols.filter(x=>name(x.name)===name(n));
      const s=list.filter(x=>name(x.name)===name(n));
      if(!c.length&&!s.length)missing.push(n);
      else if(c.length!==1||s.length!==1||!c[0].statuses.some(x=>String(x.id)===String(s[0].id)))check.push(n);
      else mapped.set(n,s[0]);
    }
    return {missing,check,mapped,order:cols.map(x=>x.name)};
  }
  // Local markers can only stop a write. They never confer authority to edit.
  const prefix='squad-it:board:'+p.projectId+':'+id+':';
  const pending=n=>localStorage.getItem(prefix+n)!==null;
  function reserve(n){
    if(pending(n))throw Error('Still awaiting Jira confirmation for '+n+'. Read-only check.');
    localStorage.setItem(prefix+n,'pending');
  }
  const clearPending=n=>localStorage.removeItem(prefix+n);
  async function reconcile(current) {
    const selected=[];
    for(const [n,row] of current.mapped){
      if(!categories.has(n))continue;
      const key=String(row.id);
      if(confirmed.get(n)===key && /^[0-9]+$/.test(key))selected.push([n,key]);
    }
    if(!selected.length)return;
    const url='/rest/api/3/statuses';
    const query=new URLSearchParams(selected.map(([,key])=>['id',key]));
    async function differences(){
      const rows=await read(url+'?'+query);
      const changes=[];
      for(const [n,key] of selected){
        const match=rows.filter(x=>String(x.id)===key);
        const r=match[0];
        if(match.length!==1 || r.name!==n || r.scope?.type!=='PROJECT' ||
           String(r.scope.project?.id)!==p.projectId)throw Error('Cannot verify project scope for '+n+'. Stopped.');
        if(r.statusCategory===categories.get(n))continue;
        if(r.statusCategory!=='TODO')throw Error('Unexpected category for '+n+'. Stopped.');
        changes.push({id:key,name:n,description:r.description??'',statusCategory:categories.get(n)});
      }
      return changes;
    }
    const statuses=await differences();
    if(!statuses.length){
      for(const [n] of selected)clearPending('category:'+n);
      return;
    }
    for(const {name:n} of statuses){
      if(pending('category:'+n))throw Error('Still awaiting category confirmation for '+n+'. Read-only check.');
    }
    status.textContent='Michael v5 · Checking '+statuses.length+' category corrections…';
    await account();
    sameBoard();
    for(const {name:n} of statuses)reserve('category:'+n);
    const response=await fetch(url,{method:'PUT',redirect:'error',headers:{Accept:'application/json','Content-Type':'application/json'},body:JSON.stringify({statuses})});
    if(response.status!==204)throw Error('Jira returned '+response.status+' updating project categories. No card changes requested.');
    for(let i=0;i<6;i++){
      await delay(1000);
      if(!(await differences()).length){
        for(const [n] of selected)clearPending('category:'+n);
        return;
      }
    }
    throw Error('Category update not confirmed. Stopped before retry.');
  }
  const buttons='button,[role="button"]';
  let picked=null, waiting=null;
  const controls='button,[role=button],[tabindex="0"],[data-testid*="create-column"],[data-testid*="create-status"]';
  const meta=b=>name([label(b),b.dataset.testid,b.getAttribute('aria-label'),b.title,
    ...Array.from(b.querySelectorAll('svg title,[aria-label],[data-testid]')).slice(0,6).map(e=>
      [e.getAttribute('aria-label'),e.dataset.testid,e.tagName.toLowerCase()==='title'?e.textContent:''].join(' '))].join(' '));
  function headerControls(){
    const headers=find(document,'h2,h3,h4,h5,span,div,[role=heading],[data-testid*="column-title"]')
      .filter(x=>x.childElementCount<4&&p.columns.some(k=>name(x.textContent).replace(/\s*\d+$/,'')===name(k)))
      .map(x=>x.getBoundingClientRect()).filter(r=>r.width>8&&r.width<370&&r.height>5&&r.height<70);
    const anchor=headers.filter(a=>headers.some(b=>Math.abs(a.top-b.top)<17&&Math.abs(a.left-b.left)>125))
        .sort((a,b)=>b.left-a.left)[0];
    if(!anchor)return [];
    return find(document,controls).filter(b=>{
      const r=b.getBoundingClientRect(), dy=Math.abs((r.top+r.bottom-anchor.top-anchor.bottom)/2);
      return r.width>=22&&r.width<=52&&r.height>=22&&r.height<=52&&dy<18&&
        r.left>anchor.left+150&&r.left<anchor.left+460&&
        !/more actions|issue|work item|menu|filter|collapse|expand/.test(label(b))&&
        (b.querySelector('svg')||label(b)==='+');
    });
  }
  function unique(els){return els.filter(el=>!els.some(o=>o!==el&&o.contains(el)))}
  async function plus(){
    if(picked?.isConnected&&visible(picked))return picked;
    const els=find(document,controls);
    const candidates=unique(els.filter(b=>/\b(create|add)(?:[ ._-]+(?:a|new))?[ ._-]+(?:column|status)\b/i.test(meta(b))&&
      !/create (issue|work item)|delete|remove|rename|edit status|configure/.test(label(b))));
    if(candidates.length===1)return (picked=candidates[0]);
    const near=unique(headerControls());
    if(near.length===1)return (picked=near[0]);
    status.textContent='Michael · Point to the small + beside the last column, then hold the mouse there for two seconds. I will open it and fill in the names.';
    return new Promise((resolve,reject)=>{
      let hover;
      function clear(){document.removeEventListener('mouseover',onover,true);clearTimeout(timer);clearTimeout(hover)}
      function onover(e){
        clearTimeout(hover);
        const b=e.target.closest(controls);
        if(!b||!visible(b))return;
        const r=b.getBoundingClientRect();
        if(r.width<20||r.width>55||r.height<20||r.height>55||!b.querySelector('svg')||/menu|more|filter|work item|issue|settings|search/.test(label(b)))return;
        hover=setTimeout(()=>{
          if(!b.matches(':hover'))return;
          const hints=Array.from(document.querySelectorAll('[role=tooltip]')).map(label).join(' ');
          if(!/column|status/.test(meta(b)+' '+hints)){
            status.textContent='Michael · Click once on the + beside the last column to show me the correct control. I will handle all names.';
            b.addEventListener('click',ev=>{ev.preventDefault();ev.stopImmediatePropagation();clear();resolve(picked=b)},{once:true,capture:true});
            return;
          }
          clear();resolve(picked=b);
        },1750);
      }
      document.addEventListener('mouseover',onover,true);
      const timer=setTimeout(()=>{clear();reject(Error('Could not confirm the + button. Click Check again.'))},60000);
    });
  }
  const clean = t=>name(t).replace(/[‘’"'“”]/g,'').replace(/\s+/g,' ');
  function choose(el){
    el.scrollIntoView({block:'nearest'});
    for(const type of ['mousedown','mouseup','click']){
      if(!el.isConnected)break;
      el.dispatchEvent(new MouseEvent(type,{bubbles:true,cancelable:true,view:window,button:0}));
    }
  }
  async function findOption(expected) {
    for(let i=0;i<28;i++){
      const match=e=>clean(e.textContent)===clean(expected);
      const options=find(document,'[role=option],[id*="-option-"],[role=menuitem],button').filter(match);
      if(options.length)return options[0];
      const rows=find(document,'span,div,li').filter(el=>el.childElementCount<6&&match(el));
      if(rows.length)return rows[rows.length-1];
      await delay(100);
    }
    return null;
  }
  async function saveStatus(field,n,dialog) {
    status.textContent='Michael · Selecting Create '+n+' status…';
    const expected='Create '+n+' status';
    const saveButtons=()=>find(dialog,buttons).filter(b=>/^(submit|add|add status|create|create status|save)$/.test(label(b)));
    const selected=()=>!dialog.isConnected||saveButtons().length===1||/status category/i.test(dialog.textContent);
    const combo=()=>dialog.querySelector('input[role=combobox],input[type=text],input:not([type])')||field;
    async function ensureMenu(){
      const box=combo();box.focus();
      if(box.value!==n){
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(box,n);
        box.dispatchEvent(new InputEvent('input',{data:n,inputType:'insertText',bubbles:true}));
      }
      await delay(400);
      return findOption(expected);
    }
    for(const method of ['click','keyboard','pointer','guided']){
      if(selected())break;
      const opt=await ensureMenu();
      if(selected())break;
      if(!opt)throw Error('No exact create option for '+n+'. No save attempted.');
      sameBoard();
      const rect=opt.getBoundingClientRect();
      const x=rect.left+rect.width/2,y=rect.top+rect.height/2;
      const hit=document.elementFromPoint?.(x,y);
      const target=hit&&opt.contains(hit)?hit:opt;
      if(method==='click'){
        target.click();
      }else if(method==='keyboard'){
        const box=combo();
        const press=(key,code)=>box.dispatchEvent(new KeyboardEvent('keydown',{key,code:key,which:code,keyCode:code,bubbles:true,cancelable:true}));
        if(!box.getAttribute('aria-activedescendant'))press('ArrowDown',40);
        await delay(160);
        const focus=document.getElementById(box.getAttribute('aria-activedescendant')||'');
        if(!focus || clean(focus.textContent)===clean(expected))press('Enter',13);
      }else if(method==='pointer'){
        for(const type of ['pointerover','mouseover','mousemove','pointerdown','mousedown','pointerup','mouseup','click']){
          if(!target.isConnected||selected())break;
          const EventClass=type.startsWith('pointer')?PointerEvent:MouseEvent;
          target.dispatchEvent(new EventClass(type,{view:window,bubbles:true,cancelable:true,button:0,clientX:x,clientY:y,pointerType:'mouse',isPrimary:true}));
        }
      }else{
        status.textContent='Michael · Jira reset the choice. Click the highlighted Create '+n+' status option once. I’ll handle Submit and continue.';
        opt.style.outline='3px solid #318bff';
        for(let i=0;i<480&&!selected();i++)await delay(250);
      }
      await delay(650);
    }
    if(!dialog.isConnected)return;
    if(!selected())throw Error('Jira did not retain the selected option. No save attempted.');
    const category=categories.get(n)==='DONE'?'Done':'In Progress';
    const controls=find(dialog,'[role=combobox],select').filter(c=>c!==field && !c.contains(field));
    if(/category/i.test(dialog.textContent)&&controls.length===1){
      const box=controls[0];
      if(box.tagName==='SELECT'){
        const option=[...box.options].find(o=>name(o.textContent)===name(category));
        if(!option)throw Error('Missing '+category+' category.');
        box.value=option.value;box.dispatchEvent(new Event('change',{bubbles:true}));
      }else{
        box.focus();choose(box);await delay(250);
        const option=find(document,'[role=option],[id*="-option-"]').find(o=>name(o.textContent)===name(category));
        if(!option && !name(dialog.textContent).includes(name(category)))throw Error('Could not select '+category+' category. Send the visible form.');
        if(option)choose(option);await delay(300);
      }
    }
    for(let i=0;i<24;i++){
      if(!dialog.isConnected)return;
      const saves=find(dialog,buttons).filter(b=>/^(submit|add|add status|create|create status|save)$/.test(label(b)));
      if(saves.length===1){
        sameBoard();
        if(!clean(dialog.textContent).includes(clean(n)) && !find(dialog,'input').some(e=>name(e.value)===name(n)))throw Error('Jira did not keep the selected name. Send the form.');
        status.textContent='Michael · Submitting '+n+'…';
        saves[0].click();return;
      }
      await delay(125);
    }
    throw Error('Submit stayed disabled after selecting '+n+'. Send the form.');
  }
  async function add(n) {
    sameBoard();
    const inputs='input:not([type]),input[type=text],input[type=search],[contenteditable=true],[contenteditable=plaintext-only],textarea';
    const old=new Set(find(document,inputs));
    const plusButton=await plus();sameBoard();
    plusButton.scrollIntoView({block:'nearest',inline:'nearest'});plusButton.click();
    let field;
    for(let i=0;i<30;i++){
      await delay(100);
      const choices=find(document,inputs).filter(e=>!old.has(e)&&!name(e.value||e.textContent));
      if(choices.length===1 && (document.activeElement===choices[0]||
        /column|status/i.test([choices[0].placeholder,choices[0].getAttribute('aria-label'),choices[0].dataset.testid].join(' ')))){field=choices[0];break}
    }
    if(!field)throw Error('I opened the control but could not find a unique name field. Send the open form.');
    const dialog=field.closest('[role=dialog],[aria-modal=true]') || find(document,'[role=dialog],[aria-modal=true]').find(d=>d.contains(field));
    const statusDialog=dialog && /add a status|status name/i.test(dialog.textContent);
    if(!statusDialog && /issue|work item|summary|description|search/i.test([field.placeholder,field.getAttribute('aria-label'),field.dataset.testid].join(' ')))throw Error('This control is not a column editor. Stopped.');
    sameBoard();field.focus();
    if(field.isContentEditable)field.textContent=n;
    else Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field),'value').set.call(field,n);
    field.dispatchEvent(new Event('input',{bubbles:true}));
    await delay(350);sameBoard();
    if((field.value||field.textContent)!==n)throw Error('Jira did not accept the column name.');
    if(statusDialog){await saveStatus(field,n,dialog);return;}
    const form=field.closest('form,[role=dialog],[data-testid*="inline-edit"]') || field.parentElement.parentElement.parentElement;
    const option=find(document,'[role=option],[id*="-option-"],button,span,div').find(e=>e.childElementCount<5&&clean(e.textContent)===clean('Create '+n+' status'));
    if(option){await saveStatus(field,n,field.closest('section')||form);return;}
    const submit=find(form,buttons).filter(b=>/^(add|create|save|confirm|submit|add column|create column|create status|save changes|confirm changes|confirm edit|submit changes)$/.test(label(b))||b.getAttribute('type')==='submit');
    if(submit.length===1)submit[0].click();
    else if(form.tagName==='FORM'&&submit.length===0)form.requestSubmit();
    else if(field===document.activeElement)field.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true,cancelable:true}));
    else throw Error('Could not identify a save control. Stopped.');
  }
  async function run(){
    await account();
    const [b,s,permissions]=await Promise.all([read(agile),read(project),read('/rest/api/3/mypermissions?projectKey='+p.projectKey+'&permissions=ADMINISTER_PROJECTS')]);
    if(s.key!==p.projectKey||String(s.id)!==p.projectId||String(b.location?.projectId)!==p.projectId||b.location?.projectKey!==p.projectKey)throw Error('Unexpected project. Stopped.');
    if(!permissions.permissions.ADMINISTER_PROJECTS?.havePermission)throw Error('Agents needs the Administrator role in '+p.projectKey+' only.');
    let current=await audit();
    for(const [n,key] of confirmed){
      if(String(current.mapped.get(n)?.id)!==key)throw Error('Saved ID or mapping changed for '+n+'. No changes made.');
    }
    for(const n of p.columns){
      if(pending('column:'+n)){
        if(!current.mapped.has(n))throw Error('Still awaiting '+n+' and its mapping. Read-only check.');
        clearPending('column:'+n);
      }
    }
    for(const n of p.columns){
      if(!current.missing.includes(n))continue;
      status.textContent='Michael · '+p.projectKey+'\nAdding '+n+'…';
      await account();
      current=await audit();
      if(!current.missing.includes(n))continue;
      reserve('column:'+n);
      await add(n);status.textContent='Michael · Verifying '+n+' in Jira…';
      for(let tick=0;tick<20;tick++){
        await delay(1200);current=await audit();
        if(!current.missing.includes(n)&&!current.check.includes(n))break;
      }
      if(current.missing.includes(n)||current.check.includes(n))throw Error('Jira did not confirm '+n+' and its mapping. Stopped before retry.');
      clearPending('column:'+n);
      confirmed.set(n,String(current.mapped.get(n).id));
    }
    current=await audit();
    if(current.check.length||current.missing.length)throw Error('Check mapping for '+current.check.concat(current.missing).join(', '));
    await reconcile(current);
    current=await audit();
    if(current.check.length||current.missing.length)throw Error('Board changed. Check mappings again.');
    const mismatches=[...current.mapped].filter(([n,r])=>categories.has(n)&&
      name(r.statusCategory?.name)!==(categories.get(n)==='DONE'?'done':'in progress')).map(([n])=>n);
    const ordered=current.order.map(name).join('|')===p.columns.map(name).join('|');
    status.textContent='Michael · '+p.projectKey+'\nVerified '+p.columns.length+' columns and Task mappings. '+(ordered?'Order verified.':'Order differs.')+(mismatches.length?'\nCategories unconfirmed: '+mismatches.join(', '):' Categories verified.');
    button.textContent='Recheck board';
  }
  button.onclick=async()=>{
    if(button.disabled)return;
    button.disabled=true;
    status.textContent='Michael v5 · checking project, account and board…';
    try{
      if(navigator.locks)await navigator.locks.request(prefix,run);
      else await run();
    }catch(e){status.textContent='Michael · '+p.projectKey+'\n'+e.message;button.textContent='Check again'}
    finally{button.disabled=false}
  };
})();
