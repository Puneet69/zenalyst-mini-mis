// Run on synthetic fixtures in CI. A recording never includes desktop UI or secrets.
const {chromium,webkit}=require('playwright'), fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const dir=path.resolve('output/browser'),file=pathToFileURL(path.join(dir,'dashboard.html')).href;
async function run(engine,record){
 const browser=await engine.launch();
 try{
 const ctx=await browser.newContext({viewport:{width:1440,height:1000},...(record?{recordVideo:{dir:'output/video',size:{width:1440,height:1000}}}:{})});
 const page=await ctx.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const pause=async(ms=2000)=>{if(record)await page.waitForTimeout(ms)};
 page.setDefaultTimeout(8000);
 if(record){
 await page.setContent('<body style="background:#102d40;color:white;padding:90px;font:27px system-ui"><small style="color:#50dbbe">PUNEET GUPTA · SYNTHETIC DEMONSTRATION</small><h1>Zenalyst Mini MIS</h1><pre style="font-size:20px;white-space:pre-wrap" id="log"></pre></body>');
 const args=['--input','output/example','--output','output/browser','--plan','output/example/plan.json'];
 await page.locator('#log').evaluate((n,t)=>n.textContent=t,'$ ./run '+args.join(' '));
 await pause();
 const result=execFileSync('./run',args,{encoding:'utf8'}).split('\n')[0];
 await page.locator('#log').evaluate((n,t)=>n.textContent+='\n\n'+t,result);
 await pause(3000)
 }
 await page.goto(file);
 const summary=JSON.parse(fs.readFileSync(path.join(dir,'mis_summary.json')));
 const select=page.locator('#month');
 for(const m of Object.keys(summary)){
 await select.selectOption(m);
 assert.equal(await page.locator('#summary .cards').first().locator('article').count(),8);
 assert((await page.locator('#summary').innerText()).includes(summary[m].revenue.toLocaleString('en-IN',{style:'currency',currency:'INR'})));
 await pause(1200)
 }
 const nav=page.locator('nav button');
 await page.locator('summary').first().click();await pause();
 await nav.nth(1).click();await pause(3000);
 await page.locator('#score').selectOption({label:'85%'});
 await pause();
 await page.locator('#reset').click();
 await page.locator('#table [data-id]').first().click();
 await page.locator('dialog[open]').waitFor();await pause(3200);
 await page.locator('#detail button').first().click();
 await page.locator('#table th button').first().click();
 await nav.nth(2).click();await pause();
 await page.locator('#table [data-id]').first().click();
 await page.locator('#note').fill('Confirm with accounts');
 await page.locator('#save').click();await pause();
 assert((await page.locator('#table').innerText()).includes('Reviewed'));
 const decision=page.waitForEvent('download');await page.locator('[data-export=reviews]').click();
 assert.equal((await decision).suggestedFilename(),'decisions.json');
 const download=page.waitForEvent('download');await page.locator('#csv').click();
 assert((await download).suggestedFilename().endsWith('.csv'));
 await nav.nth(3).click();
 await page.locator('summary').first().click();await pause(2300);
 await page.locator('summary').first().click();
 await page.locator('#search').fill('ZZZZZ');assert.equal(await page.locator('#count').innerText(),'0 records');
 await page.locator('#reset').click();await pause();
 await nav.first().click();await pause();
 await page.locator('summary').nth(1).click();
 await page.getByText('Adjustments since opening').scrollIntoViewIfNeeded();
 await pause(2600);
 await page.locator('summary').nth(1).click();
 await page.locator('header').scrollIntoViewIfNeeded();
 await pause(1500);
 await page.setViewportSize({width:390,height:840});
 for(let i=0;i<4;i++){
 await nav.nth(i).click();
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),'Mobile overflow '+i)
 }
 await page.setViewportSize({width:1440,height:1000});
 await nav.first().click();
 await page.locator('header').scrollIntoViewIfNeeded();
 await pause(1600);
 assert.deepEqual(errors,[]);
 await ctx.close();
 console.log(engine.name(),'Passed dashboard checks')
 }finally{await browser.close()}
}
(async()=>{await run(chromium,true);await run(webkit,false)})().catch(e=>{console.error(e);process.exitCode=1})
