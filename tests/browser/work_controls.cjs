const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const input=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
try{const context=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);const page=await context.newPage();
await page.goto(input.base+'/shop-floor/work/'+input.code);await page.getByRole('link',{name:'Start / pause / stop controls ↓',exact:true}).click();
await page.getByRole('button',{name:'Start work',exact:true}).click();await page.getByRole('heading',{name:'Work in progress',exact:true}).waitFor();
const workUrl=page.url();
const navigation=page.getByRole('navigation',{name:'Shop Floor navigation',exact:true});
for(const name of ['Today','Station jobs','Change station','Messages']){
 const link=navigation.getByRole('link',{name:new RegExp('^'+name)});assert.ok(await link.isVisible());assert.ok((await link.boundingBox()).height>=64);
}
await page.evaluate(()=>window.scrollTo(0,document.body.scrollHeight));
assert.ok((await navigation.boundingBox()).y>=0);
await navigation.getByRole('link',{name:'Change station',exact:true}).click();
assert.equal(await page.locator('#choose-station').getAttribute('open'),'');
await page.getByRole('navigation',{name:'Choose working station'}).getByRole('link',{name:'Laser 1',exact:true}).click();
await page.goto(workUrl);await page.getByRole('heading',{name:'Work in progress',exact:true}).waitFor();
await navigation.getByRole('link',{name:'Today',exact:true}).click();await page.waitForURL(url=>url.pathname==='/today' && url.searchParams.has('day'));assert.ok(page.url().includes('/today'));
await page.goto(workUrl);
await navigation.getByText('More',{exact:true}).click();assert.ok(await navigation.getByRole('link',{name:'All jobs',exact:true}).isVisible());
await page.screenshot({path:'/tmp/productionrunner-tablet-navigation.png',fullPage:false});
await navigation.getByText('More',{exact:true}).click();
await page.setViewportSize({width:390,height:844});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.setViewportSize({width:768,height:1024});
const stop=page.getByRole('button',{name:'Stop — not finished',exact:true});await stop.waitFor({state:'visible'});assert.ok(await stop.isVisible());assert.equal(await stop.evaluate(el=>Boolean(el.closest('details:not([open])'))),false);
await page.locator('.pause-drawer select[name=reason]').selectOption('Break');await page.getByRole('button',{name:'Pause',exact:true}).click();await page.getByRole('heading',{name:'Paused',exact:true}).waitFor();
await page.getByRole('button',{name:'Resume work',exact:true}).click();await page.getByRole('heading',{name:'Work in progress',exact:true}).waitFor();
await page.locator('.pause-drawer select[name=reason]').selectOption('Shift end');await page.getByRole('button',{name:'Stop — not finished',exact:true}).click();await page.getByRole('button',{name:'Start work',exact:true}).waitFor();
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
