import {test,expect} from '@playwright/test'
import {readFileSync} from 'node:fs'

function fixture(adapter:string) {
  const rows=readFileSync('../phase0/development/exports/'+adapter+'.csv','utf8').split(/\r?\n/)
  const row=rows.find(r=>r.includes(',AC-D04,'))!.replace(',AC-D04,',',AC-D01,')
  return {adapter,filename:adapter+'.csv',content:[rows[0],row].join('\n')}
}

test('request accepted sales terms and approve the supported price credit',async ({page})=>{
  test.setTimeout(120_000)
  await page.request.post('/session')
  const text='Check the price on INV-D04.'
  const opened=await page.request.post('/inbox/events',{data:{message_id:'pricing-ui',sender:'customer',text}})
  const {case_id,receipt_id}=await opened.json()
  const path='/cases/'+case_id
  expect((await page.request.post('/imports',{data:{...fixture('invoice'),case_id}})).ok()).toBeTruthy()
  const {facts_revision}=await (await page.request.get(path)).json()
  expect((await page.request.put(path+'/issues',{data:{expected_revision:facts_revision,request_key:'price-scope',
    message:receipt_id,claims:[{span:text,category:'price',invoice:'INV-D04',line:'PO-D04-1',coverage:'Whole line'}]}})).ok()).toBeTruthy()
  await page.goto('/?case='+case_id)
  const pricing=page.getByRole('heading',{name:'Pricing investigation'}).locator('..')
  await pricing.getByRole('button',{name:'Preview request'}).click()
  await expect(pricing.getByRole('blockquote')).toContainText('accepted agreement')
  await pricing.getByRole('button',{name:'Approve preview'}).click()
  await expect(pricing.getByText(/Outstanding request/)).toBeVisible()
  await page.getByLabel('Synthetic sender').selectOption('sales')
  await page.getByLabel('Registered adapter').selectOption('agreement')
  await page.getByLabel('Original message').fill('The accepted terms are attached.')
  await page.getByLabel('Optional CSV attachment').setInputFiles({name:'terms.csv',mimeType:'text/csv',buffer:Buffer.from(fixture('agreement').content)})
  await page.getByRole('button',{name:'Submit reply'}).click()
  await pricing.getByRole('button',{name:'Preview credit'}).click()
  await expect(pricing.locator('fieldset blockquote')).toContainText('40000 sen')
  await pricing.getByRole('button',{name:'Approve preview'}).click()
  await expect(pricing.getByText('Awaiting completion · Owner: billing')).toBeVisible()
  await page.reload()
  await expect(pricing.getByText('Awaiting completion · Owner: billing')).toBeVisible()
  const remedy=(await (await page.request.get(path)).json()).price_findings.at(-1).remedy
  const completion=fixture('billing_completion').content.replaceAll('D04-fix',remedy).replaceAll('D04-price',remedy+'-price').replaceAll('D04-line','Whole line')
  await page.getByLabel('Synthetic sender').selectOption('billing')
  await page.getByLabel('Registered adapter').selectOption('billing_completion')
  await page.getByLabel('Original message').fill('Posted the approved correction.')
  await page.getByLabel('Optional CSV attachment').setInputFiles({name:'posted.csv',mimeType:'text/csv',buffer:Buffer.from(completion)})
  await page.getByRole('button',{name:'Submit reply'}).click()
  await expect(pricing.getByText('Resolved · Owner: AR clerk')).toBeVisible()
  await expect(pricing.getByText('Posted line total · 200000 sen')).toBeVisible()
})
