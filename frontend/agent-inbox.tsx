import {useEffect, useRef, useState} from 'react'
import {ArrowRight, ChevronLeft, ChevronRight, FolderOpen, Mail, Pause, Play, Plus} from 'lucide-react'
import {Brand} from './dashboard'
import {guide} from './guide'
import {request} from './workspace'
import type {Case, Demo} from './workspace'

function Examples({opening,choose,busy}:{opening:string;choose:(text:string)=>void;busy:boolean}) {
  const examples=[
    ['Full walkthrough',opening],
    ['Delivery','We were billed for 50 boxes on INV-D10, but only 40 arrived.'],
    ['Pricing','For INV-D10, sales agreed to RM20 per box. Why were we billed RM24?'],
    ['Payment','We paid RM800 for INV-D10. Can you check the bank transfer?'],
    ['Delivery & pricing','We received 40 boxes on INV-D10 and agreed to RM20 each. Please correct the bill.'],
    ['Payment & delivery','We paid RM800 for INV-D10 but ten boxes are missing. Can you check both?'],
    ['Signed receipt','Our team signed for only 40 boxes on INV-D10. What does the receipt show?'],
    ['Agreed rate','Please check the agreed price for invoice INV-D10 before we pay.'],
    ['Transfer reference','Please match transfer BANK-D10-wire to invoice INV-D10.'],
    ['Pricing & payment','We paid RM800 for INV-D10 based on the agreed RM20 rate. Please check the price and payment.'],
  ]
  const [index,setIndex]=useState(0)
  const [paused,setPaused]=useState(()=>matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [hover,setHover]=useState(false)
  const [focus,setFocus]=useState(false)
  const count=examples.length
  useEffect(()=>{
    if(paused || hover || focus || busy)return
    const timer=setInterval(()=>setIndex(i=>(i+1)%count),8000)
    return ()=>clearInterval(timer)
  },[paused,hover,focus,busy,count])
  return <section aria-label="Example messages" className="examples"
    onMouseEnter={()=>setHover(true)} onMouseLeave={()=>setHover(false)}
    onFocus={()=>setFocus(true)} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setFocus(false)}}>
    <div className="spread"><strong>Choose an example</strong>
      <div className="cap">
        <button className="round" aria-label={paused?'Play examples':'Pause examples'} onClick={()=>setPaused(!paused)}>
          {paused?<Play/>:<Pause/>}</button>
        <button className="round" aria-label="Previous example" onClick={()=>setIndex((index+count-1)%count)}><ChevronLeft/></button>
        <small>{index+1} / {count}</small>
        <button className="round" aria-label="Next example" onClick={()=>setIndex((index+1)%count)}><ChevronRight/></button>
      </div>
    </div>
    <button className="choice sample" disabled={busy} onClick={()=>{setPaused(true);choose(examples[index][1])}}>
      <span key={index}><b>{examples[index][0]}</b>{examples[index][1]}</span><Plus/>
    </button>
  </section>
}

function CaseCard({demo,id}:{demo:Demo;id:string}) {
  const [item,setItem]=useState<Case>()
  const [error,setError]=useState('')
  useEffect(()=>{
    request<Case>('/cases/'+encodeURIComponent(id)).then(setItem).catch(e=>setError(e.message))
  },[id])
  if(error)return <p role="alert">{error}</p>
  if(!item)return <p role="status">Opening case…</p>
  const g=guide(item,demo)
  return <a className="card case-card" href={'/?case='+encodeURIComponent(id)}>
    <span className="badge">{item.state}</span>
    <h2>{g.invoiceLabel}</h2><p>{g.opening.body}</p>
    <strong className="spread">{g.step==='waiting' || g.step==='closed'?g.action[1]:g.action[3]}<ArrowRight/></strong>
  </a>
}

export function AgentInbox({demo}:{demo:Demo}) {
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const field=useRef<HTMLTextAreaElement>(null)
  const sample=message.trim()===demo.opening
  const resume=sample && demo.active
  const cases=demo.cases || []
  const listing=new URLSearchParams(location.search).has('cases')
  async function analyze() {
    setBusy(true)
    setError('')
    try {
      const id=resume || (await request<{case_id:string}>('/inbox/events',{
        sender:'customer', message_id:sample?demo.message_id:crypto.randomUUID(), text:message.trim()
      })).case_id
      location.assign('/?case='+encodeURIComponent(id))
    } catch(e) {setError((e as Error).message);setBusy(false)}
  }
  return <div className={'desk inbox'+(localStorage.getItem('fern-theme')==='dark'?' dark':'')}>
    <main>
      <div className="spread"><Brand/>{listing?<a className="primary" href="/"><Plus/>New dispute</a>:
        <a className="subtle" href="/?cases"><FolderOpen/>My cases ({cases.length})</a>}</div>
      {listing ? <>
        <div className="inbox-title"><h1>My cases</h1>
          <p>{cases.length?'Select a dispute to resume it or review its messages and activity.':'Start a new dispute to see it here.'}</p>
          {demo.remaining!==undefined && <p>Cases are private to this visit and expire after 30 minutes of inactivity or a service restart.</p>}
        </div>
        <div className="case-list">{cases.map(id=><CaseCard key={id} id={id} demo={demo}/>)}</div>
      </> : <>
        <div className="inbox-title">
          <h1>Resolve invoice disputes</h1>
          <p>Ask the AI agent to match a customer’s delivery, pricing or payment claims to invoice records. You decide what to approve.</p>
        </div>
        <section className="card">
          <label className="cap" htmlFor="complaint"><Mail/>Customer message</label>
          <textarea id="complaint" ref={field} maxLength={2000} disabled={busy} value={message}
            placeholder="Type your own customer message or choose an example below."
            onChange={e=>setMessage(e.target.value)} aria-describedby="usage"/>
          <Examples opening={demo.opening} busy={busy} choose={text=>{setMessage(text);field.current?.focus()}}/>
          <p className="muted" id="usage">Use fictional data only. The agent receives your message and invoice matches. Payments and outgoing messages are simulated.</p>
          <div className="spread actions">
            <span role="status">{busy?'Opening case…':demo.remaining===0?'AI limit reached. You can still reopen cases.':demo.remaining===undefined?'':demo.remaining+' AI calls left this visit'}</span>
            <button className="primary" disabled={busy || !message.trim() || (!resume && demo.remaining===0)} onClick={analyze}>
              {busy?'Working…':resume?'Resume dispute':'Analyze with AI'}<ArrowRight/></button>
          </div>
          {error && <p role="alert">{error}</p>}
        </section>
      </>}
    </main>
  </div>
}
