// Run with Node and jsdom available. All browser and Jira activity is simulated.
const {JSDOM}=require("jsdom");
const fs=require('node:fs'),assert=require('node:assert/strict');
const plan={projectKey:'SAMPLE',projectId:'90001',action:'add-missing-columns',allowDelete:false,columns:require('../workflow.json'),site:'demo.atlassian.net',account:'Agents'};
const source=fs.readFileSync(__dirname+'/board.js','utf8');
async function test(who,admin,mode){
 const {window:w}=new JSDOM('<main><span>To Do 2</span><span>In Progress 1</span><span>Done 2</span><button id="right"><svg /></button><button id="below"><svg /></button></main>',{runScripts:'outside-only',url:'https://demo.atlassian.net/jira/software/projects/SAMPLE/boards/32'});
 w.HTMLElement.prototype.getClientRects=()=>[1];w.HTMLElement.prototype.scrollIntoView=()=>{};
 w.HTMLElement.prototype.getBoundingClientRect=function(){
   const left=this.tagName==='SPAN'?({'To Do 2':359,'In Progress 1':651,'Done 2':943})[this.textContent]:this.id==='right'?1219:645;
   const top=this.id==='below'?550:242;
   return {left,top,width:32,height:32,bottom:top+32};
 };
 w.setTimeout=fn=>queueMicrotask(fn);
 let created=[],cols=['To Do','In Progress','Done'];
 let writes=0,checks=0;
 const categories=new Map();
 const partial=['resume','other-scope','stale-id','wrong-name','unverified','denied','lag','disconnect','mismatch'].includes(mode);
 if(partial)cols=[...plan.columns];
 const confirmedIds=partial&&mode!=='unverified'?Object.fromEntries(cols.slice(2,-1).map((n,i)=>[n,String(i+2)])):{};
 if(mode==='stale-id')confirmedIds.Testing='1000';
 w.document.querySelector('button').onclick=()=>{
   const form=w.document.createElement('form');
   form.setAttribute('role','dialog');
   form.innerHTML='<h2>Add a status</h2><label>Status name</label><input role="combobox" placeholder="Search or create"><button type="submit" disabled>Submit</button>';
   const inp=form.querySelector('input');
   inp.oninput=()=>{const x=w.document.createElement('div');x.setAttribute('role','option');x.textContent="Create '"+inp.value+"' status";form.append(x);x.onclick=()=>{x.remove();const label=w.document.createElement('span');label.textContent=inp.value;form.append(label);form.querySelector('button').disabled=false}};

   w.document.body.append(form);form.querySelector('input').focus();
   form.onsubmit=e=>{e.preventDefault();const n=form.querySelector('input').value;created.push(n);if(mode!=='uncertain')cols.splice(-1,0,n);form.remove()};
 };
 w.fetch=async(url,opt)=>{
  if(opt.method==='PUT'){
    assert.equal(url,'/rest/api/3/statuses');
    const {statuses}=JSON.parse(opt.body);
    writes++;
    for(const r of statuses){
      assert.equal(r.description,'preserved');
      assert.ok(plan.columns.slice(2,-1).includes(r.name));
      assert.equal(r.statusCategory,plan.columns.indexOf(r.name)<8?'IN_PROGRESS':'DONE');
      assert.equal(cols[Number(r.id)],r.name);
      if(!['denied','lag','disconnect'].includes(mode))categories.set(r.name,r.statusCategory);
    }
    if(mode==='disconnect')throw Error('simulated connection loss');
    return {status:mode==='denied'?403:204};
  }
  assert.equal(opt.method,'GET');
  if(url.startsWith('/rest/api/3/statuses?')){
    checks++;
    return {ok:true,json:async()=>new URL(url,w.location).searchParams.getAll('id').map(id=>({
      id,name:mode==='wrong-name'?'Different':cols[id],description:'preserved',
      scope:{type:'PROJECT',project:{id:mode==='other-scope'?'10111':'90001'}},
      statusCategory:categories.get(cols[id])||'TODO'
    }))};
  }
  const all=cols.map((name,id)=>({name,id:String(id),statusCategory:{name:({IN_PROGRESS:'In Progress',DONE:'Done'})[categories.get(name)]||'To Do'}}));
  const data=url.endsWith('myself')?{accountId:who,active:true}:url.endsWith('configuration')?{columnConfig:{columns:all.map(x=>({...x,statuses:mode==='mismatch'&&x.name==='Testing'?[]:[x]}))}}:
   url.endsWith('statuses')?[{name:'Task',statuses:all}]:url.includes('permissions')?{permissions:{ADMINISTER_PROJECTS:{havePermission:admin}}}:
   url.includes('agile')?{location:{projectKey:'SAMPLE',projectId:mode==='other'?12:90001}}:{key:'SAMPLE',id:'90001'};
  return {ok:true,json:async()=>data};
 };
 w.eval('const MICHAEL_BOARD_PLAN='+JSON.stringify({...plan,confirmedIds})+';'+source);
 const root=w.document.querySelector('aside').shadowRoot;
 const btn=root.querySelector('button');await btn.onclick();
 if(mode==='normal'||mode==='resume'){
  assert.deepEqual(cols,plan.columns);await btn.onclick();
  assert.equal(created.length,partial?0:9);
  assert.equal(writes,1);assert.equal(categories.size,9);
  assert.match(root.textContent,/Order verified.*Categories verified/);
 }else{
  if(['uncertain','denied','lag','disconnect'].includes(mode)){
    await btn.onclick();
    assert.match(root.textContent,/Read-only check/);
  }
  assert.equal(created.length,mode==='uncertain'?1:0);
  assert.equal(writes,['denied','lag','disconnect'].includes(mode)?1:0);
  assert.ok(!categories.has('Testing'));
  assert.doesNotMatch(root.textContent,/Categories verified/);
 }
 console.log(mode,created.length,writes,root.textContent.slice(0,90));w.close();
}
(async()=>{
 for(const mode of ['normal','resume','other-scope','wrong-name','stale-id','unverified','denied','lag','disconnect','mismatch','wrong-account','not-admin','other','uncertain']){
  await test(mode==='wrong-account'?'Roy':'Agents',mode!=='not-admin',mode);
 }
})()
