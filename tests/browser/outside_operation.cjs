const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});try{
const ctx=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await ctx.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/requests/new');await page.locator('.planner-progress [data-go="1"]').click();
await page.locator('[name=outside_required]').check();
await page.locator('[name=outside_vendor]').fill('Coater');await page.locator('[name=outside_service]').fill('Powder coat');
await page.locator('[name=outside_instructions]').fill('Coat black per drawing');await page.locator('[name=outside_inspection_requirements]').fill('Check coverage');
const plan=async()=>JSON.parse(await page.locator('#request-plan-json').inputValue());
let data=await plan();assert.equal(data.steps.filter(s=>s.outside).length,1);assert.equal(data.steps.at(-1).name,'Powder coat');assert.equal(data.steps.at(-1).criteria,'Check coverage');
await page.getByRole('button',{name:'+ Add production step',exact:true}).click();data=await plan();assert.equal(data.steps.at(-2).name,'Powder coat');assert.equal(data.steps.filter(s=>s.outside).length,1);
await page.locator('[name=outside_service]').fill('Clear coat');data=await plan();assert.equal(data.steps.at(-2).name,'Clear coat');
const outsideRow=page.locator('[data-field=outside]:checked').locator('xpath=ancestor::fieldset[1]');
await outsideRow.locator('[data-action=up]').click();assert.ok((await plan()).steps[0].outside);
await outsideRow.locator('[data-action=down]').click();assert.ok((await plan()).steps[1].outside);
await page.locator('[name=outside_required]').uncheck();assert.equal((await plan()).steps.filter(s=>s.outside).length,0);
await page.locator('[name=outside_required]').check();assert.equal((await plan()).steps.filter(s=>s.outside).length,1);
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
