const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const ctx=await browser.newContext({viewport:{width:1440,height:1000}});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/parts');await page.locator('#select-visible-parts').check();await page.locator('#category-move [name=category]').selectOption(i.category);await page.getByRole('button',{name:'Move selected (2)',exact:true}).click();await page.waitForURL('**/parts?category='+i.category);
assert.equal(await page.locator('tbody tr').count(),2);await page.getByRole('link',{name:/All Strikes/}).click();assert.equal(await page.locator('tbody tr').count(),2);
await page.getByLabel('Part type',{exact:true}).selectOption('custom');await page.getByRole('button',{name:'Search',exact:true}).click();assert.ok(await page.getByText('No matching part revisions yet.',{exact:true}).isVisible());
await page.getByLabel('Part type',{exact:true}).selectOption('standard');await page.getByLabel('Find PN or description').fill('STRIKE');await page.getByRole('button',{name:'Search',exact:true}).click();assert.equal(await page.locator('tbody tr').count(),2);
for(const viewport of [{width:1024,height:768},{width:768,height:1024}]){await page.setViewportSize(viewport);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));}
await page.getByRole('link',{name:'Add PN / drawing revision',exact:true}).click();await page.getByLabel('Category (optional)',{exact:true}).selectOption(i.category);assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
