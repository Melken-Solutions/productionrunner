const {chromium}=require('playwright');const assert=require('node:assert/strict');
(async()=>{const input=JSON.parse(require('fs').readFileSync(0,'utf8'));const browser=await chromium.launch({executablePath:process.env.PR_BROWSER_EXECUTABLE});
try{const context=await browser.newContext({viewport:{width:1024,height:768}});await context.addCookies([{name:'session',value:input.cookie,url:input.base}]);const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(input.base+'/requests/new');await page.locator('#part-choice').selectOption(input.pid);await page.getByText(/No approved template for this PN/).waitFor();
if(input.shared){assert.equal(await page.locator('#variant-choice').inputValue(),input.variant);assert.ok(await page.locator('[name=material_id]').isEnabled());await page.locator('[name=material_id]').selectOption(String(input.material));}
await page.locator('#variant-choice').selectOption(input.variant);assert.equal(await page.locator('[name=material_id]').inputValue(),String(input.material));
assert.equal(await page.locator('[name=outside_vendor]').inputValue(),'Coater');assert.equal(await page.locator('[name=outside_service]').inputValue(),'Powder coat');
assert.equal(JSON.parse(await page.locator('#request-plan-json').inputValue()).steps.filter(s=>s.outside).length,1);
await page.locator('#variant-choice').selectOption(input.plain);assert.equal(await page.locator('[name=outside_required]').isChecked(),false);assert.equal(JSON.parse(await page.locator('#request-plan-json').inputValue()).steps.filter(s=>s.outside).length,0);
await page.locator('#variant-choice').selectOption(input.variant);
await page.locator('[name=quantity]').fill('10');await page.locator('[name=requester]').evaluate(el=>el.closest('details').open=true);await page.locator('[name=requester]').fill('Customer');await page.locator('[name=destination]').fill('Warehouse');await page.locator('[name=description]').fill('Build selected finish');
await page.locator('[data-go="1"]').click();await page.locator('[name=outside_due_date]').fill('2030-01-01');await page.locator('.planner-progress [data-go="2"]').click();assert.ok(await page.locator('#planner-review').getByText('Finish / variant: '+(input.label||'Black'),{exact:false}).isVisible());
await page.locator('#planner-save').click();await page.waitForURL(/\/requests\/REQ-/);assert.ok(await page.locator('.variant-summary').getByText('Finish / variant: '+(input.label||'Black'),{exact:true}).isVisible());assert.deepEqual(errors,[]);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
