const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext();await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/admin/finish-profiles/'+i.profile+'/apply');
await page.locator('#finish-select-visible').click();assert.equal(await page.locator('[name=part_id]:checked').count(),2);
await page.locator('#finish-part-search').fill('OTHER');assert.equal(await page.locator('[name=part_id]:checked').count(),1);
await page.locator('#finish-part-search').fill('');await page.locator('#finish-select-visible').click();
for (const [n,pid] of i.parts.entries()){await page.locator('[name="material_'+pid+'"]').selectOption(String(i.material));await page.locator('[name="erp_'+pid+'"]').fill('CODE-'+n);}
await page.locator('#finish-apply-submit').click();await page.getByRole('status').filter({hasText:'Selected part assignments saved'}).waitFor();
for(const [n,pid] of i.parts.entries())assert.equal(await page.locator('[name="erp_'+pid+'"]').inputValue(),'CODE-'+n);
assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
