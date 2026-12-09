const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+i.path);const finish=page.getByLabel('Finish being picked');assert.equal(await finish.inputValue(),'');await finish.selectOption(i.variant);
assert.ok(await page.locator('[name=variant_version]').inputValue());for(const name of ['identity','quantity','condition'])await page.locator('[name='+name+']').check();
await page.getByRole('button',{name:'Confirm pick → Pack',exact:true}).click();await page.waitForURL(/\/packing\//);
assert.ok(await page.getByText('Finish / variant: Black',{exact:false}).first().isVisible());assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
