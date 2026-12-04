const { chromium } = require(require.resolve('playwright', {paths:[require('path').resolve(__dirname, '../frontend')]}));
const {readFileSync} = require('node:fs');
async function main() {
  const {url, exports, event, variant} = JSON.parse(readFileSync(0,'utf8'));
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({baseURL:url});
    await page.request.post('/session');
    const rejected = [];
    for (const row of exports) {
      const response = await page.request.post('/imports',{data:row});
      if (!response.ok()) rejected.push(row.filename);
    }
    const start = performance.now();
    const response = await page.request.post('/inbox/events',{data:{
      message_id:event.message_id, sender:event.sender, text:event.text, message_date:'2026-12-03'
    }});
    if (!response.ok()) throw Error('Intake failed');
    const receipt = await response.json();
    await page.goto('/?case='+encodeURIComponent(receipt.case_id));
    const outcome = page.getByText(new RegExp('Interpreter .*'+variant+' .*(?:completed|failed) .*\\S'));
    await outcome.waitFor({timeout:30000});
    const visible = await outcome.innerText();
    console.log(JSON.stringify({failed:visible.includes('failed'),ms:Math.round(performance.now()-start),rejected,
      visible,chrome:browser.version()}));
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1});
