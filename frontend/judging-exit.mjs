// Exercise only visible clerk controls on the release origin.
import {chromium, expect} from '@playwright/test'
import {readFileSync} from 'node:fs'

const [url, stage] = process.argv.slice(2)
const browser = await chromium.launch({channel:process.env.DESK_BROWSER || 'chromium'})
try {
  const file = process.env.DESK_JUDGE_PASSWORD_FILE
  const page = await browser.newPage(file?{httpCredentials:{
    username:'judge', password:readFileSync(file,'utf8').trim(), origin:new URL(url).origin
  }}:{})
  page.setDefaultTimeout(20000)
  const section = name => page.getByRole('heading', {name, exact:true}).locator('..')
  const button = (name, within=page) => within.getByRole('button', {name, exact:true})
  const delivery = section('Delivery investigation')
  const payment = section('Payment investigation')
  const updates = section('Customer communication')
  const intake = section('Intake')
  async function reply(name) {
    await button(name, intake).click()
    await expect(button('Remove file', intake)).toBeVisible()
    await button('Submit reply', intake).click()
    await expect(intake.getByRole('status')).toContainText('Attachment accepted')
  }
  await page.goto(url)
  const interpreter = process.env.DESK_ROUTER === 'openai' ? 'hosted model' : 'fixed rules'
  await expect(section('Synthetic judging workspace')).toContainText(interpreter)
  await button('Open or resume compound complaint').click()
  await expect(section('Original thread')).toContainText('Invoice INV-D10')
  if (stage==='recovered') {
    await expect(updates).toContainText('Sent interim update')
    await expect(delivery).toContainText('Outstanding request')
    await page.getByRole('link', {name:'Open confirmed-shortage checkpoint'}).click()
    await expect(updates).toContainText('Sent final update')
    await expect(payment).toContainText('Invoice balance · RM0.00')
    await expect(updates.getByRole('heading',{name:/Sent final update/})).toHaveCount(1)
  } else {
    if (!['transit','shortage'].includes(stage)) throw Error('Unknown exit stage')
    const claims = page.locator('fieldset.claim')
    await expect(claims).toHaveCount(3, {timeout:30000})
    for (const claim of [claims.nth(0),claims.nth(1)]) {
      await claim.getByLabel('Invoice', {exact:true}).selectOption('INV-D10')
      await claim.getByLabel('Invoice line').selectOption('PO-D10-1')
      await claim.getByLabel('Coverage').selectOption('Whole line')
    }
    await claims.nth(2).getByLabel('Invoice', {exact:true}).selectOption('INV-D10')
    await claims.nth(2).getByLabel('Invoice-wide payment reference').fill('BANK-D10-wire')
    await button('Confirm issue split').click()
    await expect(page.getByText('Issue split confirmed.')).toBeVisible()
    await page.getByRole('link',{name:'receipt-D10-signed@1',exact:true}).click()
    await expect(page.getByRole('dialog')).toContainText('D10-dockA,box,yes,40')
    await button('Close source').click()
    await expect(payment).toContainText('Invoice balance · RM1200.00')
    if (stage==='transit') {
      await reply('Warehouse confirms dispatch only')
      await button('Preview request', delivery).click()
      await expect(delivery.getByRole('blockquote')).toContainText('carrier proof')
      await button('Approve preview', delivery).click()
      await expect(delivery).toContainText('Outstanding request')
      await button('Preview interim update', updates).click()
      await expect(updates.getByRole('blockquote')).toContainText('delivery investigator')
      await button('Approve and send', updates).click()
      await expect(button('Preview final update', updates)).toBeDisabled()
      await page.getByText('Interpretation trace', {exact:true}).click()
      await expect(section('Issue review').locator('details')).toContainText('shortlist')
      await page.getByRole('link', {name:'Open confirmed-shortage checkpoint'}).click()
      await expect(page.getByText('Saved D11 starting checkpoint.')).toBeVisible()
    } else {
      await reply('Warehouse confirms shortage')
      await reply('Load accepted sales terms')
    }
    await button('Preview reconciliation', delivery).click()
    await expect(delivery.getByRole('row',{name:/shortage.*10.*RM240.00/})).toBeVisible()
    await expect(delivery.getByRole('row',{name:/price.*40.*RM160.00/})).toBeVisible()
    await button('Approve preview', delivery).click()
    await expect(delivery).toContainText('Awaiting completion')
    await reply('Load billing completion')
    await expect(payment).toContainText('Invoice balance · RM800.00')
    await button('Preview allocation', payment).click()
    await button('Approve preview', payment).click()
    await expect(payment).toContainText('Reminders · stopped')
    await button('Preview final update', updates).click()
    const final = updates.getByRole('blockquote')
    for (const amount of ['RM240.00 credit for 10','RM160.00 credit for 40','RM800.00 applied','Balance RM0.00']) {
      await expect(final).toContainText(amount)
    }
    await button('Approve and send', updates).click()
    await expect(updates).toContainText('Ready to close')
  }
  console.log('PASS judging browser exit ('+stage+')')
} finally {
  await browser.close()
}
