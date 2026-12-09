const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const input=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
try{const context=await browser.newContext({viewport:{width:768,height:1024}});await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);const page=await context.newPage();
await page.goto(input.base+'/tickets/'+input.a+'/pack-together');await page.getByLabel('Group reference').fill('Browser cousins');if(input.existing_plan){assert.equal(await page.locator('select[name=destination_id]').count(),0);assert.ok(await page.getByText('Ship to Customer A',{exact:true}).isVisible());}else{await page.getByLabel('Ship these jobs to').selectOption('1');}await page.locator('[name=job][value="'+input.b+'"]').check();await page.locator('[name="quantity_'+input.a+'"]').fill('1');await page.locator('[name="quantity_'+input.b+'"]').fill('1');
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.getByRole('button',{name:'Create pack-together group'}).click();await page.getByRole('heading',{name:'Pack together · Browser cousins'}).waitFor();assert.ok(await page.getByText(/Waiting for 2 related/).isVisible());
await page.goto(input.base+'/packing/'+input.a);await page.getByRole('link',{name:'Pack / ship together'}).click();await page.getByRole('heading',{name:'Pack together · Browser cousins'}).waitFor();
await page.goto(input.base+'/tv/board');await page.locator('.tv-row').getByText('Pack together · Browser cousins',{exact:true}).first().waitFor();
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
