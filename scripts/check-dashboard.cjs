// Dependency-free checks of the embedded JS and payload, separate from actual browser tests.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const dir=process.argv[2]||'output/final',html=fs.readFileSync(dir+'/dashboard.html','utf8'),code=html.split('<script>')[1].split('</script>')[0];
const summary=JSON.parse(fs.readFileSync(dir+'/mis_summary.json'));
class Node {
 constructor(){this.value='';this.innerHTML='';this.dataset={}}
 setAttribute(k,v){this[k]=v}
 set selectedIndex(i){this.value=Array.from(this.innerHTML.matchAll(/value="([^"]+)"/g))[i]?.[1]||''}
 showModal(){this.open=true}
 close(){this.open=false}
 click(){}
}
const ids=Object.fromEntries(Array.from(html.matchAll(/id="([a-zA-Z]+)"/g),m=>[m[1],new Node()]));
const buttons=Array.from({length:4},()=>new Node()),store=new Map(),blobs=[];
let ctx=vm.createContext({document:{getElementById:k=>ids[k],querySelectorAll:()=>buttons,createElement:()=>new Node(),addEventListener(){}},localStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)},setTimeout(){},Blob,URL:{createObjectURL:b=>blobs.push(b)}});
const exec=s=>vm.runInContext(s,ctx);
exec(code);
const d=exec('d');
assert.equal(JSON.stringify(summary),JSON.stringify(d.months));
for(const [m,x] of Object.entries(summary)){
 ids.month.value=m;
 for(let t=0;t<4;t++){
  buttons[t].onclick();
  const count=exec('view.length');
  if(!t){
   for(let v of Object.values(x))if(typeof v==='number'&&v!==x.unreconciled_count)assert(ids.summary.innerHTML.includes(exec('money('+v+')')));
   for(const v of x.top_5_vendors)assert(ids.summary.innerHTML.includes(exec('esc('+JSON.stringify(v.vendor)+')')));
  }
  if(t===1){
   ids.score.value='85%';exec('filter()');assert(exec("view.every(v=>v.score==='85%')"));ids.reset.onclick()
  }
  if(t===2)assert.equal(count,d.errors.filter(r=>d.records[r[0]+'/'+r[1]][0].startsWith(m)).length);
  if(t===3){
   assert.equal(count,d.standard.filter(r=>r[2].startsWith(m)).length);
   if(!d.plan)assert(ids.summary.innerHTML.includes('No policy applied'));
   if(d.meta.provider==='local')assert(ids.summary.innerHTML.includes('Offline rules'));
   if(d.meta.provider==='reviewed')assert(ids.summary.innerHTML.includes('Reviewed plan'));
  }
  if(count){
   exec('trace(view[0].k)');assert(ids.trace.innerHTML.includes('Evidence'));ids.detail.close();
   ids.search.value='NO-SUCH-ROW-177777';ids.search.oninput();assert.equal(exec('view.length'),0);
   ids.reset.onclick();assert.equal(exec('view.length'),count);
   exec('sort=1;filter()');if(count>30){ids.next.onclick();assert.equal(exec('page'),1);ids.prev.onclick()}
  }
  ids.csv.onclick();
 }
 console.log(m,'4 sections OK')
}
for(const k of ['bridge','adjustments','all','alloc','errors','standard','reviews','audit','mis'])exec('exportReport("'+k+'")');
assert(blobs.length>=9);
assert(exec(`quote('=SUM(1)').includes("'=")`));
console.log(blobs.length,'exports generated')

// Compare each rendered section against the embedded records and test exact filters.
for(const [month,summaryRow] of Object.entries(summary)){
 ids.month.value=month;
 buttons[0].onclick();
 const amounts=Array.from(ids.summary.innerHTML.matchAll(/<b class="[^"]*">([^<]+)<\/b>/g),match=>match[1]);
 const fmt=n=>n===null?'Unknown':n.toLocaleString('en-IN',{style:'currency',currency:'INR'});
 assert.deepEqual(amounts,[
   ...['revenue','expenses','net_cash_flow','closing_bank_balance','receivables_outstanding','payables_outstanding'].map(k=>fmt(summaryRow[k])),
   String(summaryRow.unreconciled_count),fmt(summaryRow.unreconciled_amount),...d.bridge[month].slice(2).map(fmt)
 ]);
 for(const vendor of summaryRow.top_5_vendors)assert(ids.summary.innerHTML.includes(fmt(vendor.net_amount)));
 for(let t=0;t<4;t++){
  buttons[t].onclick();
  const all=exec('rows');
  const dateOf=k=>d.records[k][0];
  const expectedLinks=d.links.filter(l=>dateOf(l[3]+'/'+l[4]).startsWith(month)||(l[1]==='tally'&&dateOf(l[1]+'/'+l[2]).startsWith(month)));
  if(t===1){
   assert.equal(all.length,expectedLinks.length);
   all.forEach(({cells},i)=>{
    const r=expectedLinks[i];
    assert.equal(cells[7],r[5]);assert.equal(cells[8],Math.round(r[6]*100)+'%');assert.equal(cells[10],r[7]);
   });
   const group=all.find(r=>d.links.filter(l=>l[0]===r.cells[0]).length>1);
   if(group){
    exec('trace('+JSON.stringify(group.k)+')');
    for(const link of d.links.filter(l=>l[0]===group.cells[0]&&l[5]!=='review')){
     assert(ids.trace.innerHTML.includes(link[2]));assert(ids.trace.innerHTML.includes(link[4]));
    }
    ids.detail.close()
   }
  }
  if(t===2)for(const r of all){
   const delta=d.adjustments.find(a=>a[0]===month&&a[2].split(',').includes(r.cells[1].label));
   if(delta)assert.equal(r.cells[6],fmt(delta[3]));
  }
  if(!all.length)continue;
  const picked=all.flatMap(r=>r.cells.filter(c=>c?.k).map(c=>dateOf(c.k))).find(v=>v.startsWith(month));
  ids.day.value=picked;ids.day.oninput();
  assert.equal(exec('view.length'),all.filter(r=>r.cells.some(c=>c?.k&&dateOf(c.k)===picked)).length);
  ids.source.value=all[0].src[0];ids.source.oninput();
  assert(exec('view').every(r=>r.src.includes(ids.source.value)));
  ids.reset.onclick();assert.equal(exec('view.length'),all.length);
  if(t===3){
   const flag=all.flatMap(r=>r.cells[8].split(';')).find(Boolean);
   if(flag){
    ids.flag.value=flag;ids.flag.oninput();
    assert.equal(exec('view.length'),all.filter(r=>r.cells[8].split(';').includes(flag)).length);
    ids.reset.onclick()
   }
  }
 }
}
for(const prefix of ['+','-','=','@','  ='])assert(exec('quote('+JSON.stringify(prefix+'unsafe')+')').startsWith('"\''));
assert.equal(exec('quote(\'a"b\')'),'"a""b"');
console.log('Cards, confidence, traces, adjustments, date and flag filters verified');
