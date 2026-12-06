const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
 try {
  const context=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});
  await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);
  const page=await context.newPage();
  await page.addInitScript(()=>{window.cspViolations=[];document.addEventListener('securitypolicyviolation',e=>window.cspViolations.push(e.violatedDirective));});
  await page.goto(input.base+input.work);
  const form=page.locator('[data-complete-form]');
  const submit=form.getByRole('button',{name:'Confirm 50 pieces completed',exact:true});
  assert.ok(await submit.isVisible());
  assert.ok((await submit.boundingBox()).height>=56);
  assert.equal(await form.locator('input[type=checkbox][name=confirm]').count(),0);
  await form.locator('[name=verification_result]').selectOption('measurements');
  assert.ok(await form.locator('textarea').isVisible());
  assert.equal(await form.locator('textarea').getAttribute('required'),'');
  await form.locator('[name=verification_result]').selectOption('checks_passed');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await submit.click();
  await page.getByRole('heading',{name:'Completion recorded',exact:true}).waitFor();
  assert.equal(new URL(page.url()).pathname,input.receipt);
  assert.deepEqual(await page.evaluate(()=>window.cspViolations),[]);
  await page.reload();
  await page.locator('[data-next-station-task]').click();
  await page.waitForURL(input.base+input.next);
  assert.ok(await page.getByRole('button',{name:'Start work',exact:true}).isVisible());
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
