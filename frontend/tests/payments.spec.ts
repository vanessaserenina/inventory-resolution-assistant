import {test, expect} from '@playwright/test'
import {readFileSync} from 'node:fs'

function fixture(kind:string, id='D07') {
  const rows = readFileSync('../phase0/development/exports/'+kind+'.csv','utf8').split(/\r?\n/)
  const account = ',AC-'+id+','
  const row = rows.find(line=>line.includes(account))!.replace(account,',AC-D01,')
  return {adapter:kind, filename:kind+'.csv', content:[rows[0],row].join('\n')}
}

test('review both retained-line credits and approve the rechecked payment',async ({page})=>{
  test.setTimeout(120_000)
  await page.request.post('/session')
  const invoice='INV-D11', line='PO-D11-1'
  const text='Only forty arrived, sales agreed RM20 and we paid RM800. Invoice INV-D11.'
  const opened=await page.request.post('/inbox/events',{data:{message_id:'compound-credit-ui',sender:'customer',text}})
  const {case_id,receipt_id}=await opened.json()
  const path='/cases/'+case_id
  for (const kind of ['invoice','dispatch','receipt','transfer','remittance','agreement','fulfillment']) {
    await expect(await page.request.post('/imports',{data:{...fixture(kind,'D11'),case_id}})).toBeOK()
  }
  const {facts_revision}=await (await page.request.get(path)).json()
  const claims=[...['delivery','price'].map(category=>({category,invoice,line,coverage:'Whole line',span:text})),
    {category:'payment',invoice,reference:'BANK-D11-wire',span:text}]
  await expect(await page.request.put(path+'/issues',{data:{message:receipt_id,expected_revision:facts_revision,
    request_key:'compound-ui-scope',claims}})).toBeOK()
  await page.goto('/?case='+case_id)
  const delivery=page.getByRole('heading',{name:'Delivery investigation'}).locator('..')
  const payment=page.getByRole('heading',{name:'Payment investigation'}).locator('..')
  await delivery.getByRole('button',{name:'Preview reconciliation'}).click()
  await expect(delivery.getByRole('row',{name:/shortage.*10.*RM240.00/})).toBeVisible()
  await expect(delivery.getByRole('row',{name:/price.*40.*RM160.00/})).toBeVisible()
  await expect(delivery.getByText('Total credit · RM400.00')).toBeVisible()
  await expect(delivery.getByText('Current balance · RM1200.00 · Projected balance · RM800.00')).toBeVisible()
  await delivery.getByRole('button',{name:'Approve preview'}).click()
  await expect(delivery.getByText('Awaiting completion · Owner: billing')).toBeVisible()
  const remedy=(await (await page.request.get(path)).json()).delivery_findings.at(-1).remedy
  const posted=fixture('billing_completion','D11')
  posted.content=posted.content.replaceAll('D11-fix',remedy).replaceAll('D11-shortage',remedy+'-shortage')
    .replaceAll('D11-price',remedy+'-price')
  await page.getByLabel('Synthetic sender').selectOption('billing')
  await page.getByLabel('Registered adapter').selectOption('billing_completion')
  await page.getByLabel('Original message').fill('Both approved components posted.')
  await page.getByLabel('Optional CSV attachment').setInputFiles({name:'credit.csv',mimeType:'text/csv',buffer:Buffer.from(posted.content)})
  await page.getByRole('button',{name:'Submit reply'}).click()
  await payment.getByRole('button',{name:'Preview allocation'}).click()
  await payment.getByRole('button',{name:'Approve preview'}).click()
  await expect(payment.getByText('Invoice balance · RM0.00')).toBeVisible()
  await expect(payment.getByText('Complaint status · Open')).toBeVisible()
  const updates=page.getByRole('heading',{name:'Customer communication'}).locator('..')
  await updates.getByRole('button',{name:'Preview final update'}).click()
  const preview=updates.getByRole('blockquote')
  for (const fact of ['RM240.00 credit for 10','RM160.00 credit for 40','RM800.00 applied','Balance RM0.00','Reminders stopped']) {
    await expect(preview).toContainText(fact)
  }
  const finalText=await preview.innerText()
  await updates.getByRole('button',{name:'Approve and send'}).click()
  await expect(updates).toContainText('Ready to close')
  await updates.getByLabel('Outcome reason').fill('Billing and allocation receipts verified with the customer update.')
  await updates.getByRole('button',{name:'Close complaint'}).click()
  await expect(updates).toContainText('Complaint status · Closed')
  await page.getByLabel('Synthetic sender').selectOption('customer')
  await page.getByLabel('Original message').fill('We dispute the signature on the receipt.')
  await page.getByRole('button',{name:'Submit reply'}).click()
  await expect(updates).toContainText('Complaint status · Open')
  await expect(updates.getByRole('heading',{name:/Historical final update/})).toBeVisible()
  await expect(updates.getByRole('blockquote')).toHaveText(finalText)
  await expect(delivery).toContainText('Needs review')
  await expect(delivery).toContainText('40000 sen posted')
  await expect(payment).toContainText('Invoice balance · RM0.00')
  await expect(updates.getByRole('button',{name:'Close complaint'})).toBeDisabled()
})

for (const stale of [false,true]) {
test(stale?'refuse an open preview after finance consumes funds':'approve the verified transfer and reopen its receipt and balance', async ({page})=>{
  test.setTimeout(120_000)
  const id = stale?'D08':'D07'
  const reference = 'BANK-'+id+'-wire'
  const invoice = 'INV-'+id
  await page.request.post('/session')
  const text = 'Please check '+reference+' against '+invoice+'.'
  const opened = await page.request.post('/inbox/events',{data:{message_id:'payment-ui-'+id,sender:'customer',text}})
  const {case_id,receipt_id} = await opened.json()
  const path = '/cases/'+case_id
  for (const kind of ['invoice','transfer','remittance']) {
    expect((await page.request.post('/imports',{data:{...fixture(kind,id),case_id}})).ok()).toBeTruthy()
  }
  const {facts_revision} = await (await page.request.get(path)).json()
  expect((await page.request.put(path+'/issues',{data:{expected_revision:facts_revision,request_key:'payment-scope-'+id,
    message:receipt_id,claims:[{span:text,category:'payment',invoice,reference}]}})).ok()).toBeTruthy()
  await page.goto('/?case='+case_id)
  const payment = page.getByRole('heading',{name:'Payment investigation'}).locator('..')
  await expect(payment.getByText('Invoice balance · RM1200.00')).toBeVisible()
  await payment.getByRole('button',{name:'Preview allocation'}).click()
  await expect(payment.locator('fieldset blockquote')).toContainText('120000 sen from '+id+'-wire')
  if (stale) {
    const used = fixture('allocation')
    used.content = used.content.replace('INV-D07,D07-wire,120000','INV-other,D08-wire,60000')
    await page.route('**/proposals/*/decisions',async route=>{
      expect((await page.request.post('/imports',{data:{...used,case_id}})).ok()).toBeTruthy()
      await route.continue()
    })
    await payment.getByRole('button',{name:'Approve preview'}).click()
    await expect(payment.getByText('Payment outcome · Partial payment')).toBeVisible()
    await expect(payment.getByText('Invoice balance · RM1200.00')).toBeVisible()
    await expect(payment.getByText('Reminders · active')).toBeVisible()
    await expect(payment.getByText(/^Decision receipt/)).toHaveCount(0)
    return
  }
  await payment.getByRole('button',{name:'Approve preview'}).click()
  await expect(payment.getByText('Payment outcome · Allocation posted')).toBeVisible()
  await page.reload()
  await expect(payment.getByText('Invoice balance · RM0.00')).toBeVisible()
  await expect(payment.getByText('Reminders · stopped')).toBeVisible()
  await expect(payment.getByText('Complaint status · Open')).toBeVisible()
  await expect(payment.getByText(/^Decision receipt/)).toBeVisible()
  await expect(payment.getByRole('button',{name:'Preview allocation'})).toHaveCount(0)
  const updates=page.getByRole('heading',{name:'Customer communication'}).locator('..')
  await updates.getByRole('button',{name:'Preview final update'}).click()
  await updates.getByRole('button',{name:'Approve and send'}).click()
  await updates.getByLabel('Outcome reason').fill('Verified the payment and sent the final update.')
  await updates.getByRole('button',{name:'Close complaint'}).click()
  await expect(updates).toContainText('Complaint status · Closed')
  await page.getByLabel('Original message').fill('That transfer went to a different invoice. Please correct the allocation.')
  await page.getByRole('button',{name:'Submit reply'}).click()
  await expect(updates.getByRole('button',{name:'Preview final update'})).toBeDisabled()
  await payment.getByRole('button',{name:'Preview outcome review'}).click()
  await expect(payment.locator('fieldset blockquote')).toContainText('disputed payment outcome')
  await payment.getByRole('button',{name:'Approve preview'}).click()
  await expect(updates.getByRole('button',{name:'Preview final update'})).toBeEnabled()
  await expect(updates.getByRole('button',{name:'Close complaint'})).toBeDisabled()
})
}
