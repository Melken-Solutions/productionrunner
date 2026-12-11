const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
 try {
  const context=await browser.newContext({viewport:{width:768,height:1024}});
  await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);
  const page=await context.newPage();
  await page.addInitScript(()=>{window.cspViolations=[];document.addEventListener('securitypolicyviolation',e=>window.cspViolations.push(e.violatedDirective));});
  const response=await page.goto(input.base+input.job);
  assert.match(response.headers()['content-security-policy'],/style-src 'self'/);
  const panel=page.getByRole('region',{name:'Job overview'});
  await panel.waitFor();
  assert.equal(await panel.locator('[data-job-quantity="ordered"]').textContent(),'100');
  const action=panel.locator('[data-job-next-action]');
  assert.equal(await action.textContent(),'Open station task');
  assert.ok((await action.boundingBox()).height>=56);
  assert.equal(await panel.getByRole('link',{name:'Outside processing'}).count(),0);
  for(const width of [768,1024]) {
   await page.setViewportSize({width,height:1024});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  }
  assert.deepEqual(await page.evaluate(()=>window.cspViolations),[]);
  await action.click();
  await page.waitForURL('**/work/**');
  assert.equal(new URL(page.url()).pathname,input.work);
 } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
