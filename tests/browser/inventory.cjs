const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const i=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});try{
const context=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});await context.addCookies([{name:'session',value:i.cookie,url:i.base}]);const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(i.base+'/inventory');await page.getByText('Receive stock / adjust count',{exact:true}).click();
await page.locator('#inventory-adjust [name=part_id]').selectOption(i.part);await page.locator('#inventory-adjust [name=quantity]').fill('12');await page.getByRole('button',{name:'Save stock movement',exact:true}).click();
await page.locator('[data-inventory-row]').first().waitFor();assert.ok((await page.locator('[data-inventory-row]').first().innerText()).includes('12'));
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.screenshot({path:'/tmp/pr-inventory-tablet.png',fullPage:true});
for(const width of [768,1440,390]){
  await page.setViewportSize({width,height:900});
  await page.locator('[data-adjust]').first().click({timeout:3000});
  assert.equal(await page.locator('#inventory-adjust [name=part_id]').inputValue(),i.part);
  assert.match(await page.locator('#stock-guide').innerText(),/On hand now: 12/);
  assert.equal(await page.evaluate(()=>document.querySelector('#stock-dialog').scrollWidth>document.querySelector('#stock-dialog').clientWidth),false);
  await page.locator('#cancel-adjust').click();
  await page.locator('#inventory-search').fill('not-in-catalog');
  assert.ok(await page.locator('#stock-empty').isVisible());
  await page.locator('#inventory-search').clear();
}
await page.setViewportSize({width:768,height:1024});
await page.goto(i.base+'/stock/new');await page.locator('[name=part_id]').selectOption(i.part);
await page.getByText('12 pieces available in Main stock.',{exact:false}).waitFor();
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:'/tmp/pr-inventory-stock-request.png',fullPage:true});assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
