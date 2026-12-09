const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:1920,height:1080}});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/tv/metrics');await page.getByRole('status').filter({hasText:'LIVE'}).waitFor();assert.equal(await page.locator('#metric-periods tr').count(),5);
assert.equal(await page.locator('#metric-periods tr').first().locator('td').first().innerText(),'0');
for(const size of [{width:1920,height:1080},{width:1080,height:1920}]){await page.setViewportSize(size);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:'/tmp/pr-metrics-'+size.width+'.png'});assert.ok(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight),JSON.stringify(await page.evaluate(()=>({height:innerHeight,scroll:document.documentElement.scrollHeight}))));}
await page.route('**/tv/metrics/data*',route=>route.abort());await page.getByRole('status').filter({hasText:'RECONNECTING'}).waitFor({timeout:25000});assert.ok(await page.locator('body').evaluate(e=>e.classList.contains('stale')));assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
