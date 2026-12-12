import {useState} from 'react'
import {ArrowRight, ArrowUpRight, Mail, Sparkles} from 'lucide-react'
import {Brand} from './dashboard'
import {request} from './workspace'
import type {Demo} from './workspace'

export function AgentInbox({demo}:{demo:Demo}) {
  const [message,setMessage]=useState(demo.opening)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const sample=message.trim()===demo.opening
  const resume=sample && demo.active
  async function analyze() {
    setBusy(true)
    setError('')
    try {
      const id=resume || (await request<{case_id:string}>('/inbox/events',{
        sender:'customer', message_id:sample?demo.message_id:crypto.randomUUID(), text:message.trim()
      })).case_id
      location.assign('/?case='+encodeURIComponent(id)+(sample?'':'&tools=1#issues'))
    } catch(e) {setError((e as Error).message);setBusy(false)}
  }
  return <div className={'desk inbox'+(localStorage.getItem('fern-theme')==='dark'?' dark':'')}>
    <main>
      <div className="spread"><Brand/><a className="subtle" href="/?tools=1&case=D01">Full workspace <ArrowUpRight/></a></div>
      <div className="inbox-title">
        <span className="cap"><Sparkles/>Invoice resolution agent</span>
        <h1>Should we stop the payment reminders?</h1>
        <p>You're handling a disputed invoice at Fern Distribution. Ask the AI agent to match the customer's claims to the records, then decide what to approve.</p>
      </div>
      <section className="card">
        <div className="spread"><label className="cap" htmlFor="complaint"><Mail/>Customer message</label>
          {!sample && <button className="subtle" disabled={busy} onClick={()=>setMessage(demo.opening)}>Restore sample</button>}</div>
        <textarea id="complaint" maxLength={2000} disabled={busy} value={message}
          onChange={e=>setMessage(e.target.value)} aria-describedby="usage"/>
        <p className="muted" id="usage">Keep the sample for a step-by-step case or edit it to open your own issue review. Use fictional data only. OpenAI receives the message and invoice matches.</p>
        <div className="spread actions">
          <span role="status">{busy?'Opening case…':demo.remaining===undefined?'OpenAI':demo.remaining+' AI calls left this visit'}</span>
          <button className="primary" disabled={busy || !message.trim() || (!resume && demo.remaining===0)} onClick={analyze}>
            {busy?'Working…':resume?'Resume dispute':'Analyze with AI'}<ArrowRight/></button>
        </div>
        {error && <p role="alert">{error}</p>}
      </section>
      <div className="spread under"><span>Payments and outbound messages are simulated.</span>
        <a href={'/?case='+encodeURIComponent(demo.checkpoint)}>Open saved example</a></div>
    </main>
  </div>
}
