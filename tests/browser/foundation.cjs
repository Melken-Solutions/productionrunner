const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{ });
 try{
  const context=await browser.newContext({viewport:{width:768,height:1024}});
  await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);
  const page=await context.newPage();const violations=[];
  await page.addInitScript(()=>{window.cspViolations=[];document.addEventListener('securitypolicyviolation',e=>window.cspViolations.push(e.violatedDirective));});
  const response=await page.goto(input.base+input.conversation);
  assert.match(response.headers()['content-security-policy'],/style-src 'self'/);
  await page.locator('[data-live-status]').filter({hasText:'Live'}).waitFor();
  const dimensions=await page.locator('[data-message-history]').evaluate(el=>({height:getComputedStyle(el).maxHeight,overflow:getComputedStyle(el).overflowY}));
  assert.notEqual(dimensions.height,'none');assert.equal(dimensions.overflow,'auto');
  await page.getByText('Reply with a snippet or other details',{exact:true}).click();
  await page.locator('select[name="snippet_id"]').selectOption('other');
  await page.locator('textarea[name="note"]').fill('Draft remains while replies arrive');
  // Another authenticated page sends a real reply; the first page must update in place.
  const sender=await context.newPage();await sender.goto(input.base+input.conversation);
  await sender.getByRole('button',{name:'Working on it',exact:true}).click();
  await page.locator('[data-message-history]').getByText('Working on it.',{exact:true}).waitFor();
  assert.equal(await page.locator('textarea[name="note"]').inputValue(),'Draft remains while replies arrive');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  violations.push(...await page.evaluate(()=>window.cspViolations));
  await page.goto(input.base+'/tv/board');
  await page.getByText('Switch view',{exact:true}).click();
  await page.getByRole('navigation',{name:'Switch view',exact:true}).getByRole('link',{name:'Today',exact:true}).click();
  await page.waitForURL('**/today');assert.equal(new URL(page.url()).pathname,'/today');
  violations.push(...await page.evaluate(()=>window.cspViolations));
  assert.deepEqual(violations,[]);
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
