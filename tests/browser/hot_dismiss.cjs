const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});try{
const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();await page.clock.install();
let alerts=[{id:100,priority:1,pn:'HOT-PART',quantity:100,ticket_id:'JR-TEST',stations:[]}];let acknowledged=0;
await page.route('**/hot-alerts?*',route=>route.fulfill({json:{alerts,cursor:alerts.at(-1).id,chime:false,station:null}}));
await page.route('**/hot-alerts/*/acknowledge',route=>{acknowledged++;return route.fulfill({json:{ok:true}});});
await page.goto(i.base+'/shop-floor');const notice=page.locator('#hot-notice');await notice.waitFor({state:'visible'});
const close=page.getByRole('button',{name:'Close HOT notification'});assert.ok((await close.boundingBox()).height>=56);await close.click();assert.ok(await notice.isHidden());
await page.reload();await page.clock.runFor(11000);assert.ok(await notice.isHidden());
alerts.push({...alerts[0],id:101,pn:'NEW-HOT'});await page.clock.runFor(10000);await notice.waitFor({state:'visible'});assert.equal(await page.locator('#hot-items>div').count(),1);assert.ok(!await page.locator('body').evaluate(el=>el.classList.contains('hot-pulse')));
await page.clock.runFor(8100);assert.ok(await notice.isHidden());await page.reload();await page.clock.runFor(11000);assert.ok(await notice.isHidden());assert.equal(acknowledged,0);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
