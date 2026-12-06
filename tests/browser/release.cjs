const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{
 const data=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch(process.env.PR_BROWSER_EXECUTABLE?{executablePath:process.env.PR_BROWSER_EXECUTABLE}:{});
 try{
  const context=await browser.newContext();await context.addCookies([{name:'session',value:data.cookie,url:data.base}]);
  const page=await context.newPage();let loseResponse=true;const writes=[];
  page.on('request',r=>{if(r.method()==='POST')writes.push(new URL(r.url()).pathname);});
  await page.route('**/requests/*/release',async route=>{
   if(loseResponse){loseResponse=false;await route.fetch();await route.abort('failed');}
   else await route.continue();
  });
  await page.goto(data.base+data.reviews[0]);await page.locator('[name="release_confirm"]').check();
  await page.getByRole('button',{name:'Approve & release to floor'}).click();
  await page.locator('#release-progress').filter({hasText:'retry this same review'}).waitFor();
  await page.getByRole('button',{name:'Approve & release to floor'}).click();
  await page.waitForURL('**/tickets/JR-*');
  assert.deepEqual(writes,[data.reviews[0].replace('/release-review','/release'),data.reviews[0].replace('/release-review','/release')]);
  const plain=await browser.newContext({javaScriptEnabled:false});await plain.addCookies([{name:'session',value:data.cookie,url:data.base}]);
  const nojs=await plain.newPage();await nojs.goto(data.base+data.reviews[1]);await nojs.locator('[name="release_confirm"]').check();
  await nojs.getByRole('button',{name:'Approve & release to floor'}).click();await nojs.waitForURL('**/tickets/JR-*');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
