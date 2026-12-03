import { test, expect } from '@playwright/test'
import {readFileSync} from 'node:fs'

test('open the seeded case and its exact invoice source', async ({page}) => {
  await page.goto('/')
  await expect(page.getByRole('heading', {name:'Case D01'})).toBeVisible()
  await expect(page.getByText('Demo AR clerk',{exact:true})).toBeVisible()
  await expect(page.getByText(/Fictional demo/)).toBeVisible()
  const response = page.waitForResponse(r => r.url().endsWith('/sources/invoice-D01-bill%401'))
  await page.getByRole('link', {name:'invoice-D01-bill@1',exact:true}).click()
  expect((await (await response).json()).body.account).toBe('AC-D01')
  await expect(page.getByRole('dialog')).toContainText('invoice.csv#2')
  await page.getByRole('button',{name:'Close source'}).click()
  await expect(page.getByText('40 boxes supported by signed receipts')).toBeVisible()
  await page.getByRole('link',{name:'Inspect receipt-D01-signed@1',exact:true}).click()
  await expect(page.getByRole('dialog')).toContainText('D01-dockA,box,yes,40')
  await page.getByRole('button',{name:'Close source'}).click()
  const delivery=page.getByRole('heading',{name:'Delivery investigation'}).locator('..')
  await delivery.getByRole('button',{name:'Preview request'}).click()
  await expect(delivery.getByRole('blockquote')).toContainText('10 boxes remain unverified')
  await delivery.getByRole('button',{name:'Add courteous opening'}).click()
  await expect(delivery.getByText('Review request · version 2')).toBeVisible()
  await delivery.getByRole('button',{name:'Approve preview'}).click()
  await expect(delivery.getByText(/Outstanding request/)).toBeVisible()
  await page.getByRole('button',{name:'Load D01 receiving reply'}).click()
  await expect(page.getByLabel('Original message')).toHaveValue(/last ten arrived separately/)
  await page.getByRole('button',{name:'Submit reply'}).click()
  await expect(page.getByText('50 boxes supported by signed receipts')).toBeVisible()
  await expect(delivery.getByRole('button',{name:'Preview explanation'})).toBeVisible()
  await delivery.getByText('Earlier delivery findings').click()
  await expect(delivery.getByText(/40 signed · 10 boxes remain unverified/).first()).toBeVisible()
  await expect(page.getByRole('heading',{name:'Original thread'}).locator('..')).toContainText('D01-M2')
  await page.getByLabel('Original message').fill('Attachment needs review.')
  await page.getByLabel('Optional CSV attachment').setInputFiles({
    name:'invalid.csv',mimeType:'text/csv',buffer:Buffer.from('not a receipt')
  })
  await page.getByRole('button',{name:'Submit reply'}).click()
  await expect(page.getByRole('heading',{name:'Original thread'}).locator('..')).toContainText('invalid.csv · rejected')
})

test('choose between two same-account order lines in the clerk workspace', async ({page}) => {
  await page.request.post('/session')
  const lines = readFileSync('../phase0/development/exports/invoice.csv','utf8').trimEnd().split(/\r?\n/)
  const bills = lines.filter(row=>row.includes(',AC-D02,')).map(row=>
    row.replace(',AC-D02,',',AC-D01,').replace(',PO-D02B,',',PO-D02,'))
  const imported = await page.request.post('/imports',{data:{
    adapter:'invoice', filename:'two-orders.csv',content:[lines[0],...bills].join('\n')
  }})
  expect(imported.ok()).toBeTruthy()
  const intake = await page.request.post('/inbox/events',{data:{
    thread_ref:'two-lines',message_id:'warehouse-1',sender:'warehouse',text:'Which line covers the replacement?',
    attachments:[{adapter:'replacement_authorization',filename:'authorization.csv',content:
      'source_id,version,workspace,account,order,coverage,quantity_boxes,unit,approved\n'+
      'auth-browser,1,Fern Distribution,AC-D01,PO-D02,tail,10,box,yes\n'}]
  }})
  const receipt = await intake.json()
  expect(receipt.attachments[0].status).toBe('pending')
  await page.goto('/?case='+receipt.case_id)
  const source = page.getByRole('listitem').filter({has:page.getByRole('link',{name:'auth-browser@1',exact:true})})
  await expect(source).toContainText('Several invoice lines match.')
  await expect(source.getByRole('button')).toHaveCount(2)
  await source.getByRole('button',{name:'Link to INV-D02B / PO-D02-1B',exact:true}).click()
  await expect(source).toContainText('warehouse · active')
  await expect(page.getByRole('heading',{name:'Original thread'}).locator('..')).toContainText('authorization.csv · accepted')
})

test('confirm and correct a compound split from intake',async ({page})=>{
  const thread=JSON.parse(readFileSync('../phase0/development/threads/D10.json','utf8'))
  await page.goto('/')
  await page.getByLabel('Operation').selectOption('new')
  await page.getByLabel('Original message').fill(thread.events[0].text.replace('INV-D10','INV-D01'))
  await page.getByRole('button',{name:'Open complaint'}).click()
  await expect(page.getByText(/fixed · completed propose issues/)).toBeVisible()
  const claims=page.locator('fieldset.claim')
  await expect(claims).toHaveCount(3)
  await expect(claims.nth(2).getByLabel('Exact claim span')).toHaveValue('we paid RM800')
  await claims.first().getByLabel('Invoice line').selectOption('PO-D01-1')
  await claims.first().getByLabel('Coverage').selectOption('LOAD-D01')
  await claims.nth(1).getByLabel('Invoice line').selectOption('PO-D01-1')
  await claims.nth(1).getByLabel('Coverage').selectOption('Whole line')
  await expect(claims.nth(2).getByLabel('Invoice line',{exact:true})).toHaveCount(0)
  await page.getByRole('button',{name:'Confirm issue split'}).click()
  await expect(page.getByText('Issue split confirmed.')).toBeVisible()
  await expect(page.getByText(/payment · INV-D01 · Provisional/)).toBeVisible()
  await claims.nth(1).getByLabel('Exact claim span').fill('agreed RM20')
  await page.getByRole('button',{name:'Confirm issue split'}).click()
  await expect(page.getByText('Issue split confirmed.')).toBeVisible()
  await page.reload()
  await expect(page.locator('fieldset.claim').nth(1).getByLabel('Exact claim span')).toHaveValue('agreed RM20')
})

test('keep an inconclusive carrier reply with its open investigator request',async ({page})=>{
  await page.request.post('/session')
  const thread=JSON.parse(readFileSync('../phase0/development/threads/D12.json','utf8'))
  const opening=thread.events[0]
  const received=await page.request.post('/inbox/events',{data:{
    thread_ref:'browser-transit',message_id:opening.message_id,sender:'customer',text:opening.text
  }})
  const {case_id,receipt_id}=await received.json()
  const path='/cases/'+case_id
  for (const adapter of ['invoice','dispatch','receipt']) {
    const rows=readFileSync('../phase0/development/exports/'+adapter+'.csv','utf8').split(/\r?\n/)
    const row=rows.find(r=>r.includes(',AC-D12,'))!.replace(',AC-D12,',',AC-D01,')
    const response=await page.request.post('/imports',{data:{
      case_id,adapter,filename:adapter+'.csv',content:[rows[0],row].join('\n')
    }})
    expect(response.ok()).toBeTruthy()
  }
  const original=await (await page.request.get(path)).json()
  const linked=await page.request.put(path+'/issues',{data:{
    message:receipt_id,expected_revision:original.facts_revision,request_key:'transit-link',claims:[{
      category:'delivery',span:opening.text,invoice:'INV-D12',line:'PO-D12-1',coverage:'LOAD-D12'
    }]
  }})
  expect(linked.ok()).toBeTruthy()
  await page.goto('/?case='+case_id)
  const delivery=page.getByRole('heading',{name:'Delivery investigation'}).locator('..')
  await delivery.getByRole('button',{name:'Preview request'}).click()
  await expect(delivery.getByRole('blockquote')).toContainText('carrier proof of delivery or delivery exception report for LOAD-D12')
  await delivery.getByRole('button',{name:'Approve preview'}).click()
  const request=delivery.getByText(/Outstanding request ·/)
  await expect(request).toBeVisible()
  const originalRequest=await request.innerText()
  const updates=page.getByRole('heading',{name:'Customer communication'}).locator('..')
  await updates.getByRole('button',{name:'Preview interim update'}).click()
  await expect(updates.getByRole('blockquote')).toContainText('delivery investigator')
  await expect(updates.getByRole('blockquote')).toContainText('10 boxes remain unverified')
  await updates.getByRole('button',{name:'Approve and send'}).click()
  await expect(updates.getByRole('heading',{name:/Sent interim update/})).toBeVisible()
  await page.getByLabel('Synthetic sender').selectOption('warehouse')
  await page.getByLabel('Original message').fill(thread.events[1].text)
  await page.getByRole('button',{name:'Submit reply'}).click()
  await expect(page.getByRole('heading',{name:'Original thread'}).locator('..')).toContainText(thread.events[1].text)
  await expect(request).toHaveText(originalRequest)
  await expect(updates.getByRole('button',{name:'Preview final update'})).toBeDisabled()
  await expect(updates.getByRole('button',{name:'Close complaint'})).toBeDisabled()
  await expect(delivery.getByText('Awaiting evidence · Owner: delivery investigator')).toBeVisible()
  await expect(delivery.getByRole('button',{name:'Preview request'})).toHaveCount(0)
  await page.reload()
  await expect(request).toHaveText(originalRequest)
})
