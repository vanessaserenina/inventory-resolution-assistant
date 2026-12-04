import {test, expect} from '@playwright/test'
import {readFileSync} from 'node:fs'

for (const category of ['price', 'payment']) {
  test('inspect conflicting '+category+' evidence without posting', async ({page}) => {
    const price = category === 'price'
    const fixture = price ? 'D05' : 'D08'
    const invoice = 'INV-UI'+fixture
    const text = 'Check '+category+' for '+invoice
    await page.request.post('/session')
    const opened = await page.request.post('/inbox/events', {data:{
      message_id:'phase9-'+category, sender:'customer', text
    }})
    const {case_id, receipt_id} = await opened.json()
    const path = '/cases/'+case_id
    for (const adapter of (price ? ['invoice','agreement'] : ['invoice','transfer','remittance'])) {
      const [header,...rows] = readFileSync('../phase0/development/exports/'+adapter+'.csv','utf8').split(/\r?\n/)
      const selected = rows.filter(row=>row.includes(',AC-'+fixture+','))
        .map(row=>row.replace(',AC-'+fixture+',',',AC-D01,').replaceAll(fixture,'UI'+fixture))
      await expect(await page.request.post('/imports',{data:{
        adapter, case_id, filename:adapter+'.csv',content:[header,...selected].join('\n')
      }})).toBeOK()
    }
    const {facts_revision} = await (await page.request.get(path)).json()
    const claim = price ? {line:'PO-UID05-1',coverage:'Whole line'} : {}
    await expect(await page.request.put(path+'/issues',{data:{
      message:receipt_id, expected_revision:facts_revision, request_key:'phase9-scope-'+category,
      claims:[{category,invoice,span:text,...claim}]
    }})).toBeOK()
    await page.goto('/?case='+case_id)
    const panel = page.getByRole('heading',{name:price?'Pricing investigation':'Payment investigation'}).locator('..')
    await expect(panel).toContainText(price?'which accepted':'Competing transfers')
    await expect(panel.getByRole('button',{name:price?'Preview credit':'Preview allocation'})).toHaveCount(0)
    await panel.getByRole('link',{name:price?/Pricing evidence agreement/:/Payment evidence transfer/}).first().click()
    await expect(page.getByRole('dialog')).toContainText(price?'agreement_id':'transfer_id')
    await page.getByRole('button',{name:'Close source'}).click()
    if (price) {
      await panel.getByRole('button',{name:'Preview request'}).click()
      await expect(panel.locator('blockquote')).toContainText(/accepted/)
    } else {
      await expect(panel).toContainText('Reminders · active')
    }
  })
}
