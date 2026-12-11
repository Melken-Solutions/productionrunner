const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/stock/new');
await page.locator('[name=part_id]').selectOption(i.part);
if(i.default){
assert.equal(await page.locator('[name=variant_id]').inputValue(),i.variant);
await page.locator('[name=variant_id]').selectOption('');
assert.equal(await page.locator('[name=variant_version]').inputValue(),'');
}
await page.locator('[name=variant_id]').selectOption(i.variant);
assert.ok(await page.locator('[name=variant_version]').inputValue());
await page.getByRole('button',{name:'Add another part'}).click();
await page.locator('[name=part_id]').nth(1).selectOption(i.part);
if(i.default)assert.equal(await page.locator('[name=variant_id]').nth(1).inputValue(),i.variant);
await page.locator('[name=variant_id]').nth(1).selectOption(i.variant);
assert.ok(await page.locator('[name=variant_version]').nth(1).inputValue());
await page.locator('[data-remove-line]').nth(1).click();
await page.locator('[name=quantity]').fill('3');
await page.locator('[name=source_reference]').fill('SO-FINISH');
await page.locator('[name=destination]').fill('Customer');
await page.locator('[name=approved_stock]').check();
await page.getByRole('button',{name:'Create stock traveler',exact:true}).click();
await page.getByRole('heading',{name:'Pick from stock',exact:true}).waitFor();
assert.ok(await page.getByText('Finish / variant: '+(i.label||'Black'),{exact:false}).first().isVisible());
assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
