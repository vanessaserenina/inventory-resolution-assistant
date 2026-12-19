// Explicit opt-in. One new browser context per scenario. Never used in offline CI.
import {chromium,expect as base} from '@playwright/test'
import {readFileSync} from 'node:fs'

const [origin,...scenarios]=process.argv.slice(2)
if(!origin || process.env.FERN_LIVE!=='1' || !scenarios.length)throw Error('Set FERN_LIVE=1 and specify origin and scenario IDs.')
const messages=JSON.parse(readFileSync(new URL('../phase10/messages.json',import.meta.url),'utf8'))
const expect=base.configure({timeout:65000})
const browser=await chromium.launch({channel:process.env.DESK_BROWSER||'chromium'})
const alternate={
  rate:'Hi, I thought we agreed on RM30 each, but INV-D14 shows RM35. Could you double-check the price with sales?',
  price:'Hey, was the unit price on INV-D20 really RM50? Please check the agreement.',
  partial:'Could you apply the RM500 we sent for INV-D19 and tell us what’s left?',
  missing:'Did the bank receive our payment for INV-D14? Can you check?',
  delivery:'We only received 28 units for INV-D13. Can you check the other four?'
}
async function exercise(id){
  const page=await browser.newPage({viewport:{width:1366,height:768}})
  page.setDefaultTimeout(65000)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.name))
  page.on('console',m=>{if(m.type()==='error')errors.push('console error')})
  page.on('requestfailed',r=>errors.push(r.method()+' '+new URL(r.url()).pathname.split('/')[1]))
  page.on('response',r=>{if(r.status()>=400)errors.push(r.status()+' '+new URL(r.url()).pathname.split('/')[1])})
  const button=name=>page.getByRole('button',{name,exact:typeof name==='string'})
  const click=name=>button(name).click()
  const dialog=page.getByRole('dialog')
  const next=page.locator('.next')
  const review=async(label,accept)=>{
    await click(label)
    await dialog.getByRole('button',{name:accept,exact:true}).click()
    await expect(dialog).toHaveCount(0)
  }
  const reply=async label=>{
    await click(label)
    await expect(dialog.getByRole('table')).toBeVisible()
    await expect(dialog.locator('.reply')).toContainText(invoice)
    await click('Add reply to case')
    await expect(dialog).toHaveCount(0)
  }
  const text=alternate[id]??messages[Number(id)]
  const invoice=text.match(/INV-D\d+/)?.[0]
  async function evidence(){
    const caseId=new URL(page.url()).searchParams.get('case')
    const item=await page.evaluate(async id=>(await fetch('/cases/'+id)).json(),caseId)
    const runs=item.runs.filter(r=>r.operation==='interpret')
    console.log(id,JSON.stringify({state:item.state,records:item.records.map(r=>r.ref),
      runs:runs.map(r=>[r.status,r.trace?.model,r.result?.operation,r.result?.claims.map(c=>[c.category,c.handle,c.span]),r.trace?.failure,r.trace?.duration_ms]),
      posted:item.delivery_findings.at(-1)?.completion?.posted_sen,balance:item.payment_findings.at(-1)?.balance_sen,errors}))
    expect(item.messages[0].body).toBe(text)
    expect(runs.every(r=>r.status==='completed' && r.trace?.model && r.trace.response_id)).toBeTruthy()
    expect(errors).toEqual([])
    return item
  }
  try{
    await page.goto(origin)
    await click('Skip tour')
    if(id==='0')await click('Full walkthrough')
    else await page.getByLabel('Customer message').fill(text)
    await click('Analyze with AI')
    await expect(next.first()).toBeVisible()
    const start=await evidence()
    if(!['0','1','2',...Object.keys(alternate)].includes(id))return
    if(['0','1','2'].includes(id)){
      await click('Review claims')
      await expect(dialog.locator('.match')).toHaveCount(3)
      await click('Matched record · Signed receipt')
      await expect(page.getByRole('dialog',{name:'Signed receipt'})).toContainText('Units received40')
      await click('Back to review')
      await click('Confirm three claims')
      await reply('Review warehouse reply')
      await reply('Review sales terms')
      await click('Review credits')
      await expect(dialog).toContainText('RM240')
      await expect(dialog).toContainText('RM160')
      await expect(dialog.locator('.balance-change strong')).toHaveText(['RM1,200','RM400','RM800'])
      await click('Approve credits')
      await reply('Review billing reply')
    }else{
      await click('Review claims')
      await expect(dialog.locator('.match')).toHaveCount(1)
      await expect(dialog.locator('.match')).toContainText(invoice)
      if(id==='missing')await expect(dialog.locator('.match')).toContainText('No matching transfer')
      await click('Confirm claim')
      if(id==='missing'){
        await reply('Review finance reply')
        const open=await evidence()
        expect(open.state).toBe('Open')
        expect(open.final_blocker).toBeTruthy()
        return
      }
      if(id==='price'){
        await reply('Review sales terms')
        await review('Review explanation','Accept explanation')
      }
      if(id==='delivery'||id==='rate'){
        const rate=id==='rate'
        const amounts=rate?['RM630','RM90','RM540']:['RM480','RM60','RM420']
        await reply(rate?'Review sales terms':'Review warehouse reply')
        await click('Review credit')
        await expect(dialog.locator('.balance-change strong')).toHaveText(amounts)
        await expect(dialog.locator('.credits')).toContainText(rate?'18 units × (RM35 − RM30)':'4 units × RM15')
        await dialog.getByText('Posting instructions').click()
        await expect(dialog).not.toContainText(/\bsen\b|simulated/i)
        await click('Approve credit')
        await expect(button('Review billing reply')).toBeVisible()
        await expect(button(/^Outstanding balance/)).toContainText(amounts[0])
        await reply('Review billing reply')
        await expect(button(/^Outstanding balance/)).toContainText(amounts[2])
      }
    }
    if(!['price','delivery','rate'].includes(id)){
      await click('Review payment')
      const amounts=id==='partial'?['RM900','RM500','RM400']:['RM800','RM800','RM0']
      await expect(dialog.locator('.balance-change strong')).toHaveText(amounts)
      await click('Approve payment')
      await expect(button(/^Outstanding balance/)).toContainText(amounts[2])
    }
    await click('Review final update')
    await expect(dialog.getByLabel('Customer message')).not.toHaveValue('')
    await click('Approve and send')
    await click('Close complaint')
    await dialog.getByLabel('Outcome reason').fill('Verified the records and sent the approved resolution.')
    await click('Confirm closure')
    await expect(next).toContainText('Complaint closed')
    await page.reload()
    await expect(next).toContainText('Complaint closed')
    const closed=await evidence()
    expect(closed.id).toBe(start.id)
    expect(closed.state).toBe('Closed')
    if(['0','1','2'].includes(id)){
      expect(closed.payment_findings.at(-1).balance_sen).toBe(0)
      expect(closed.delivery_findings.at(-1).completion.posted_sen).toBe(40000)
      expect(closed.updates.at(-1).preview.text).toContain('Balance RM0.00')
    }
  }catch(e){
    console.error(id,(await page.locator('body').innerText()).slice(-850),errors)
    throw e
  }finally{await page.close()}
}
try{
  for(const id of scenarios){
    await exercise(id)
    console.log('PASS live',id)
  }
}finally{await browser.close()}
