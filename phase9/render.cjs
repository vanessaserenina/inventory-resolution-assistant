const {chromium} = require(require.resolve('playwright', {paths:[require('path').resolve(__dirname,'../frontend')]}))
const {createInterface} = require('node:readline')

async function main() {
  const browser = await chromium.launch({channel:'chrome'})
  try {
    const page = await browser.newPage({baseURL:process.argv[2]})
    page.setDefaultTimeout(30000)
    console.log('ready')
    for await (const line of createInterface({input:process.stdin})) {
      const {case:caseId,message,run,status} = JSON.parse(line)
      try {
        await page.goto('/?case='+encodeURIComponent(caseId))
        await page.getByLabel('Message to review').selectOption(message)
        const current = page.locator('[data-run]').filter({visible:true})
        const panel = current.and(page.locator('[data-run="'+run+'"]')).first()
        const investigation = page.locator('article[data-investigation]').filter({visible:true})
        // API replay has already drained the run. Poll the rendered decision,
        // including a specific clarification or an evidence-backed existing issue.
        await page.getByRole('heading',{name:'Issue review'}).waitFor()
        const sources = []
        const figures = []
        const outcomes = []
        for (const item of [...await investigation.all(),...await panel.all()]) {
          const text = await item.innerText()
          const refs = await item.getByRole('link').filter({visible:true}).evaluateAll(links=>links.map(a=>decodeURIComponent(a.pathname.split('/').pop())))
          if (refs.length || await item.getAttribute('aria-label')==='Routing handoff') {
            outcomes.push(text)
            sources.push(...refs)
            figures.push(...await item.locator('[data-figure]:visible').evaluateAll(nodes=>
              nodes.map(node=>[node.dataset.figure,node.innerText.trim()])))
          }
        }
        console.log(JSON.stringify({visible:outcomes,sources:[...new Set(sources)],figures,chrome:browser.version(),
          failed:status!=='completed'||outcomes.length===0}))
      } catch(error) {
        console.log(JSON.stringify({failed:true,error:error.name,visible:[],sources:[]}))
      }
    }
  } finally {
    await browser.close()
  }
}
main().catch(error=>{console.error(error);process.exitCode=1})
