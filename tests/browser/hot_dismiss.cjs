const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});try{
const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();await page.clock.install();
let alerts=[{id:99,priority:1,pn:'HOT-PART',quantity:100,ticket_id:'JR-TEST',stations:[]}];let acknowledged=0;
await ctx.route('**/hot-alerts?*',route=>route.fulfill({json:{alerts,cursor:alerts.at(-1).id,chime:false,station:null}}));
await ctx.route('**/hot-alerts/*/acknowledge',route=>{acknowledged++;return route.fulfill({json:{ok:true}});});
await page.goto(i.base+'/shop-floor');const notice=page.locator('#hot-notice');await page.clock.runFor(11000);assert.ok(await notice.isHidden());
alerts.push({...alerts[0],id:100});await page.clock.runFor(10000);await notice.waitFor({state:'visible'});
const close=page.getByRole('button',{name:'Close HOT notification'});assert.ok((await close.boundingBox()).height>=56);await close.click();assert.ok(await notice.isHidden());
await page.reload();await page.clock.runFor(11000);assert.ok(await notice.isHidden());
alerts.push({...alerts[0],id:101,pn:'NEW-HOT'});await page.clock.runFor(10000);await notice.waitFor({state:'visible'});assert.equal(await page.locator('#hot-items>div').count(),1);assert.ok(!await page.locator('body').evaluate(el=>el.classList.contains('hot-pulse')));
await page.clock.runFor(8100);assert.ok(await notice.isHidden());await page.reload();await page.clock.runFor(11000);assert.ok(await notice.isHidden());assert.equal(acknowledged,0);
// Dismissal follows the operator across shop pages and a second open tab.
await page.goto(i.base+'/today');await page.clock.runFor(11000);assert.ok(await notice.isHidden());
const other=await ctx.newPage();await other.clock.install();await other.goto(i.base+'/shop-floor');assert.ok(await other.locator('#hot-notice').isHidden());
alerts.push({...alerts[0],id:102,pn:'CROSS-TAB-HOT'});
await page.evaluate(()=>window.dispatchEvent(new Event('online')));await notice.waitFor({state:'visible'});
await other.evaluate(()=>window.dispatchEvent(new Event('online')));await other.locator('#hot-notice').waitFor({state:'visible'});
await page.getByRole('button',{name:'Close HOT notification'}).click();
await other.locator('#hot-notice').waitFor({state:'hidden'});
await other.clock.runFor(11000);assert.ok(await other.locator('#hot-notice').isHidden());await other.close();
// Even a large backlog in landscape keeps Close within the visible viewport.
await page.setViewportSize({width:1024,height:768});
alerts=Array.from({length:20},(_,n)=>({...alerts[0],id:200+n,pn:'HOT-'+n}));
await page.clock.runFor(10000);await notice.waitFor({state:'visible'});
const bounds=await page.getByRole('button',{name:'Close HOT notification'}).boundingBox();
assert.ok(bounds.x>=0&&bounds.y>=0&&bounds.x+bounds.width<=1024&&bounds.y+bounds.height<=768);
await page.keyboard.press('Escape');assert.ok(await notice.isHidden());
await page.reload();await page.clock.runFor(11000);assert.ok(await notice.isHidden());assert.equal(acknowledged,0);
// Previously unseen backlog at another station must not interrupt navigation.
alerts.push({...alerts[0],id:300,pn:'EXISTING-AT-PACKING'});
await page.goto(i.base+'/shop-floor?station=1');await page.clock.runFor(11000);assert.ok(await notice.isHidden());
await page.goto(i.base+'/shop-floor?station=2');await page.clock.runFor(21000);assert.ok(await notice.isHidden());
alerts.push({...alerts[0],id:301,pn:'NEW-AT-PACKING'});await page.clock.runFor(10000);await notice.waitFor({state:'visible'});
assert.equal(await page.locator('#hot-items>div').count(),1);assert.ok((await notice.innerText()).includes('NEW-AT-PACKING'));
// Switching away without dismissing must not replay it, even with a saved cursor.
await page.goto(i.base+'/shop-floor?station=1');await page.clock.runFor(11000);assert.ok(await notice.isHidden());
await page.goto(i.base+'/shop-floor?station=2');await page.clock.runFor(11000);assert.ok(await notice.isHidden());assert.equal(acknowledged,0);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
