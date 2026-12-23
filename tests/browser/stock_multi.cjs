const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/stock/new');
await page.locator('[name=part_id]').selectOption(i.parts[0]);await page.locator('[name=quantity]').fill('5');
await page.getByRole('button',{name:'Add another part'}).click();
await page.locator('[name=part_id]').nth(1).selectOption(i.parts[1]);await page.locator('[name=quantity]').nth(1).fill('8');
await page.locator('[name=source]').selectOption('erp');await page.getByLabel('Source / ERP order reference').fill('SO-TABLET');await page.locator('[name=destination_id]').selectOption('1');
if(i.newDestination){
await page.locator('[name=destination_id]').selectOption('new');
await page.getByLabel('Recipient / location name').fill('Tablet customer');
await page.getByLabel('Full ship-to address').fill('42 Shipping Lane');
await page.locator('[name=purpose]').selectOption('stock');
}
assert.equal(await page.locator('[name=destination]').isVisible(),false);
await page.locator('[name=approved_stock]').check();
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.getByRole('button',{name:'Create pick list',exact:true}).click();await page.getByRole('heading',{name:'Stock pick list',exact:true}).waitFor();
await page.waitForLoadState('load');
assert.equal(await page.locator('[name=job]').count(),2);
await page.getByLabel('Select all ready picks').check();
assert.equal(await page.locator('[name=job]:checked').count(),2);await page.getByRole('button',{name:'Confirm selected picks',exact:true}).click();
await page.getByRole('heading',{name:'Pack together · SO-TABLET'}).waitFor();
assert.ok(await page.getByRole('button',{name:'Pack selected jobs together',exact:true}).isVisible());
assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
