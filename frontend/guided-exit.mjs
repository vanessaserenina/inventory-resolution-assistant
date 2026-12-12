// Exercise the same guided controls an operator uses, including persistence and a fresh round.
import {chromium,expect} from '@playwright/test'
import {readFileSync} from 'node:fs'

const [url,stage]=process.argv.slice(2)
const browser=await chromium.launch({channel:process.env.DESK_BROWSER||'chromium'})
const file=process.env.DESK_DEMO_PASSWORD_FILE
const page=await browser.newPage({viewport:{width:1366,height:768},httpCredentials:file?{
  username:'operator',password:readFileSync(file,'utf8').trim(),origin:new URL(url).origin
}:undefined})
const button=name=>page.getByRole('button',{name,exact:typeof name==='string'})
const click=async name=>button(name).click()
const modal=page.getByRole('dialog')
const next=page.locator('.next')
const check=async text=>expect(next).toContainText(text,{timeout:30000})
const inspect=async()=>{
  await click(/^Delivery/)
  await expect(modal.getByRole('table')).toContainText('Boxes received40')
  const download=page.waitForEvent('download')
  await modal.getByRole('link',{name:'Download receipt.csv for Excel'}).click()
  const file=await download
  expect(file.suggestedFilename()).toBe('receipt.csv')
  expect(readFileSync(await file.path(),'utf8')).toContain('"Boxes received","40"')
  await click('Close source')
}
async function reply(open,choice) {
  await click(open)
  if(choice)await click(choice)
  await expect(modal.getByRole('table')).toBeVisible()
  await modal.getByText('Record identifiers').click()
  await expect(modal).toContainText('Record ID')
  await click('Submit reply')
  await expect(modal).toHaveCount(0,{timeout:30000})
}
async function checkFinal(){
  await expect(button(/^Outstanding balance/)).toContainText('RM0')
  await expect(button(/^Payment/)).toContainText('Payment applied')
  await click(/^Outstanding balance/)
  await expect(modal).toContainText('−RM800')
  await expect(modal).toContainText('−RM400')
  await click('Dismiss')
  await click('Messages')
  await expect(page.getByText('Sent final update',{exact:true})).toHaveCount(1)
  await click('Overview')
  await check('Ready to close')
}
try {
  page.setDefaultTimeout(15000)
  await page.goto(url)
  if(process.env.DESK_ROUTER==='openai'){
    await expect(page.getByLabel('Customer message')).toHaveValue('')
    await expect(button('Analyze with AI')).toBeDisabled()
    await click('Next example')
    await click(/^Delivery/)
    await expect(page.getByLabel('Customer message')).toHaveValue(/INV-D10/)
    await click('Previous example')
    await click(/Full walkthrough/)
    await click(stage==='recovered'?'Resume dispute':'Analyze with AI')
    await expect(page.locator('.mode')).toHaveText(/^AI agent · gpt-/, {timeout:30000})
  } else await expect(page.getByText('Demo · Fixed rules')).toBeVisible()
  if(stage==='recovered'){
    await check('Waiting for carrier evidence')
    await click('Messages')
    await expect(page.getByText('Sent interim update')).toBeVisible()
    if(process.env.DESK_ROUTER!=='openai'){
      await page.getByRole('link',{name:'Saved example'}).click()
      await checkFinal()
    }
  } else {
    if(!['transit','shortage'].includes(stage))throw Error('Unknown stage')
    await check('Review claims')
    await expect(button('Review claims')).toBeInViewport({ratio:1})
    await click('View evidence')
    await expect(button(/^Signed receipt/)).toHaveCount(1)
    await click('Back to overview')
    await expect(button(/^Outstanding balance/)).toContainText('RM1,200')
    await inspect()
    await click('Dark mode')
    await expect(page.locator('.desk')).toHaveClass(/dark/)
    await click('Light mode')
    await page.setViewportSize({width:390,height:844})
    await expect(page.locator('.next')).toBeVisible()
    for(const chart of ['.segments','.bars','.meter'])await expect(page.locator(chart)).toBeVisible()
    await click('Open menu')
    await modal.getByRole('button',{name:'Messages'}).click()
    await expect(page.getByText(/Only forty arrived/)).toBeVisible()
    await click('Back to overview')
    if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Mobile overflow')
    await click('Review claims')
    for(const [title,value] of [['Signed receipt','Boxes received40'],['Original invoice','Price per boxRM24'],['Bank transfer','BANK-D10-wire']]){
      const link=button('Matched record · '+title)
      await link.click()
      const source=page.getByRole('dialog',{name:title,exact:true})
      await expect(source.getByRole('table')).toContainText(value)
      await expect(source.getByRole('link',{name:/Download .*csv for Excel/})).toBeVisible()
      await click('Back to review')
      await expect(link).toBeFocused()
    }
    await expect(modal.locator('.match')).toHaveCount(3)
    await click('Confirm three claims')
    await check('Choose reply')
    await page.setViewportSize({width:1366,height:768})
    await inspect()
    if(stage==='transit'){
      await reply('Choose reply',/All 50 boxes/)
      await click('Review request')
      await expect(modal).toContainText('carrier proof')
      await click('Send request')
      await click('Review update')
      await expect(modal).toContainText('delivery investigator')
      await expect(modal).toContainText('RM800.00')
      await expect(modal).not.toContainText('80000 sen')
      await click('Approve and send')
      await check('Waiting for carrier evidence')
      await expect(button('Review final update')).toHaveCount(0)
      if(process.env.DESK_ROUTER==='openai'){
        await click('My cases')
        await page.locator('.case-card').filter({hasText:'Waiting for carrier evidence'}).click()
        await check('Waiting for carrier evidence')
        console.log('PASS agent browser exit (transit)')
        await browser.close()
        process.exit(0)
      }
      await click('Activity')
      await page.getByText('Interpretation trace').click()
      await expect(page.locator('pre')).toContainText('shortlist')
      await click('Overview')
      await click('Open saved example')
      await expect(page.locator('.banner')).toContainText('Saved shortage example')
    } else {
      await reply('Choose reply',/Ten boxes never shipped/)
      await reply('Review sales terms')
    }
    await click('Review credits')
    await expect(modal).toContainText('RM240')
    await expect(modal).toContainText('RM160')
    await expect(modal).toContainText('RM400')
    await click('Cancel')
    await page.reload()
    await check('Review credits')
    await click('Review credits')
    await click('Approve credits')
    await check('Review billing reply')
    await expect(button(/^Outstanding balance/)).toContainText('RM1,200')
    await reply('Review billing reply')
    await check('Review payment')
    await expect(button(/^Outstanding balance/)).toContainText('RM800')
    await click('Review payment')
    await expect(modal).toContainText('RM800')
    await click('Approve payment')
    await click('Review final update')
    for(const text of ['RM240.00 credit for 10','RM160.00 credit for 40','RM800.00 applied','Balance RM0.00']){
      await expect(modal).toContainText(text)
    }
    await click('Approve and send')
    await check('Ready to close')
    await checkFinal()
    if(stage==='shortage'){
      await click('Close complaint')
      await modal.getByLabel('Outcome reason').fill('Credits posted and payment matched. Customer informed.')
      await click('Confirm closure')
      await check('Complaint closed')
      await page.reload()
      await check('Complaint closed')
    }
  }
  console.log('PASS guided browser exit ('+stage+')')
} catch(error) {
  console.error((await page.locator('body').innerText()).slice(-1400))
  throw error
} finally {await browser.close()}
