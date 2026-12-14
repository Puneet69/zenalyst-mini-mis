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
  if(t===3)assert.equal(count,d.standard.filter(r=>r[2].startsWith(m)).length);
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
