const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:1920,height:1080}});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();
await page.goto(i.base+'/tv/board');const label=page.locator('#board .tv-finish-attention').first();await label.waitFor();assert.equal(await label.textContent(),'FINISH: Shared blue');
for(const size of [{width:1920,height:1080},{width:1080,height:1920}]){await page.setViewportSize(size);await page.waitForTimeout(200);assert.ok(await label.isVisible());assert.ok(await label.evaluate(el=>el.scrollWidth<=el.clientWidth));}
await page.setViewportSize({width:1024,height:768});await page.goto(i.base+'/tickets/'+i.tid);await page.locator('.finish-attention').first().waitFor();assert.ok(await page.locator('.finish-attention').first().getByText('Finish / variant: Shared blue',{exact:true}).isVisible());
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
