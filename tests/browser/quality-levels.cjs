const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
 try {
  const context=await browser.newContext({viewport:{width:768,height:1024},hasTouch:true});
  await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);
  const page=await context.newPage();
  await page.goto(input.base+input.work);
  for(let n=0;n<2;n++){
   const start=page.getByRole('button',{name:'Start Job',exact:true});
   assert.ok((await start.boundingBox()).height>=56);
   await start.click();
   const form=page.locator('[data-complete-form]');
   assert.equal(await form.locator('[name=verification_result],textarea,input[type=checkbox]').count(),0);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   if(n===0)await page.screenshot({path:'/tmp/pr-no-qc-tablet.png',fullPage:true});
   await form.getByRole('button',{name:'Finish Job',exact:true}).click();
   await page.goto(input.base+input.work);
  }
  await page.getByRole('link',{name:'Pack job',exact:true}).click();
  assert.equal(await page.locator('[name^=packing_check_]').count(),0);
  assert.equal(await page.locator('[data-pack-submit]').isEnabled(),true);
  await page.screenshot({path:'/tmp/pr-no-qc-packing.png',fullPage:true});
  await page.locator('[data-pack-submit]').click();
  assert.ok((await page.textContent('body')).includes('packed'));
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
