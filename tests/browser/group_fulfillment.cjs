const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const input=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
try{const context=await browser.newContext({viewport:{width:768,height:1024}});await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);const page=await context.newPage();
await page.goto(input.base+'/pack-together/'+input.gid);assert.equal(await page.locator('[name=job]:checked').count(),2);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
if(!input.manifest){await page.getByRole('button',{name:'Pack selected jobs together',exact:true}).click();await page.getByText('Saved: 2 jobs packed, 2 pieces.',{exact:true}).waitFor();assert.equal(await page.locator('[name=job]:checked').count(),2);
await page.getByLabel('Shipment / transfer / pickup reference').fill('GROUP-TEST-123');}await page.getByRole('button',{name:'Confirm selected jobs shipped',exact:true}).click();await page.getByText('All grouped quantities have departed.',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Confirm selected jobs shipped',exact:true}).count(),0);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
