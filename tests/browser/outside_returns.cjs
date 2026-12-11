const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
if(i.station){await page.goto(i.base+'/shop-floor?station=1');await page.getByRole('link',{name:'Review & approve return',exact:true}).click();}
else{await page.goto(i.base+'/outside/returns');await page.getByRole('link',{name:'Review returned parts',exact:true}).click();}
const form=page.locator('form').filter({has:page.locator('[name=touch_return]')});
await form.locator('[name=return_check]').selectOption('checks_passed');
assert.equal(await form.locator('[name=plan_evidence]').inputValue(),'');
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await form.getByRole('button',{name:'Accept returned parts',exact:true}).click();
await page.getByRole('link',{name:'Continue job',exact:true}).waitFor();
assert.equal(await page.getByRole('button',{name:'Accept returned parts',exact:true}).count(),0);
await page.getByRole('link',{name:'Continue job',exact:true}).click();
assert.ok(!await page.getByText('Forbidden',{exact:true}).count());
await page.goto(i.base+'/outside/returns');assert.ok(await page.getByText('No returned parts are waiting for inspection.',{exact:true}).isVisible());
assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
