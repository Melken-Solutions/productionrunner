const {chromium}=require('playwright');const fs=require('fs');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(fs.readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});const results=[];try{
const context=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await context.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await context.newPage();
fs.mkdirSync('/tmp/productionrunner-tablet-audit',{recursive:true});
for(const [name,path] of i.pages){for(const [width,height] of [[768,1024],[1024,768]]){
await page.setViewportSize({width,height});const response=await page.goto(i.base+path);assert.ok(response.ok(),name+': '+response.status());if(path==='/today' && await page.locator('script[src*="today.js"]').count())await page.waitForURL(url=>url.pathname==='/today'&&url.searchParams.has('day'));
const metrics=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth,short:[...document.querySelectorAll('main button,main a.button,main summary,main select,main input:not([type=hidden])')].filter(e=>e.getClientRects().length&&!e.disabled).filter(e=>{const r=e.getBoundingClientRect();return r.height<44&& !['checkbox','radio'].includes(e.type)}).map(e=>({text:(e.textContent||e.name).trim().slice(0,70),height:e.getBoundingClientRect().height})),heading:document.querySelector('h1')?.textContent}));
await page.locator('main details:not(.shop-menu)').evaluateAll(nodes=>nodes.forEach(node=>node.open=true));
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,name+' expanded controls overflow');
await page.locator('main details:not(.shop-menu)').evaluateAll(nodes=>nodes.forEach(node=>node.open=false));
await page.screenshot({path:`/tmp/productionrunner-tablet-audit/${name}-${width}.png`,fullPage:true});results.push({name,width,...metrics});
}}
fs.writeFileSync('/tmp/productionrunner-tablet-audit/'+i.kind+'.json',JSON.stringify(results,null,2));
{assert.ok(results.every(r=>!r.overflow),JSON.stringify(results.filter(r=>r.overflow)));assert.ok(results.every(r=>!r.short.length),JSON.stringify(results.filter(r=>r.short.length)));}
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
