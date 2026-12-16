const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});try{
const ctx=await browser.newContext();await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();
for(const width of [1440,768,390]){await page.setViewportSize({width,height:1000});await page.goto(i.base+'/management/results');await page.getByRole('heading',{name:'Management overview',exact:true}).waitFor();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);}
await page.setViewportSize({width:1440,height:1000});await page.screenshot({path:'/tmp/productionrunner-management-role.png'});
const nav=page.getByRole('navigation',{name:'Main navigation',exact:true});assert.deepEqual(await nav.locator('a').allTextContents(),['Overview','Jobs','Reports','Messages 0']);
await nav.getByRole('link',{name:'Reports',exact:true}).click();await page.getByRole('heading',{name:'Management reports',exact:true}).waitFor();await page.getByRole('link',{name:'View station time',exact:true}).click();await page.getByRole('heading',{name:'Station time & interruption report',exact:true}).waitFor();
await page.getByRole('navigation',{name:'Main navigation',exact:true}).getByRole('link',{name:'Jobs',exact:true}).click();assert.equal(new URL(page.url()).pathname,'/');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1)});
