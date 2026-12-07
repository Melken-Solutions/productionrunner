const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const input=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
try{const context=await browser.newContext({viewport:{width:768,height:1024}});await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);const page=await context.newPage();
await page.goto(input.base+'/parts/new');assert.equal(await page.locator('[name=part_type]').inputValue(),'standard');
await page.goto(input.base+'/parts/'+input.pid);await page.locator('[name=part_type]').selectOption('custom');await page.getByRole('button',{name:'Save part type',exact:true}).click();await page.getByRole('heading',{name:/Rev A · Custom/}).waitFor();
await page.goto(input.base+'/packing/'+input.tid);const header=page.getByRole('region',{name:'Current job'});assert.ok(await header.getByText('Custom',{exact:true}).isVisible());assert.ok(await header.getByRole('link',{name:/Open drawing/}).isVisible());assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.goto(input.base+'/tv/board');await page.locator('.tv-row h3').filter({hasText:'Rev A · Custom'}).first().waitFor();
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
