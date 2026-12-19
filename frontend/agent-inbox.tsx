import {useEffect, useRef, useState} from 'react'
import {ArrowRight, ChevronLeft, ChevronRight, FolderOpen, CircleHelp, FileSearch, Mail, Pause, Play, Plus} from 'lucide-react'
import {Brand} from './dashboard'
import {Tour} from './tour'
import {preference, startDispute, startsDark} from './visit'
import {Modal} from './review'
import {guide,money} from './guide'
import {request} from './workspace'
import type {Case, Demo, Starter} from './workspace'

function Examples({examples,choose,busy,freeze}:{examples:Starter[];choose:(text:string)=>void;busy:boolean;freeze:boolean}) {
  const [index,setIndex]=useState(0)
  const [paused,setPaused]=useState(()=>matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [hover,setHover]=useState(false)
  const [focus,setFocus]=useState(false)
  const count=examples.length
  function selectExample(i:number) {
    setPaused(true)
    setIndex(i)
    choose(examples[i].message)
  }
  useEffect(()=>{
    if(freeze || paused || hover || focus || busy)return
    const timer=setInterval(()=>setIndex(i=>(i+1)%count),8000)
    return ()=>clearInterval(timer)
  },[freeze,paused,hover,focus,busy,count])
  return <section aria-label="Example messages" className="examples"
    onMouseEnter={()=>setHover(true)} onMouseLeave={()=>setHover(false)}
    onFocus={()=>setFocus(true)} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setFocus(false)}}>
    <div className="spread">
      {index===0 ? <strong>Choose an example</strong> :
        <button className="subtle" disabled={busy} onClick={()=>selectExample(0)}>
          <ChevronLeft/>{examples[0].focus}
        </button>}
      <div className="cap">
        <button className="round" aria-label={paused?'Play examples':'Pause examples'} onClick={()=>setPaused(!paused)}>
          {paused?<Play/>:<Pause/>}</button>
        <button className="round" aria-label="Previous example" onClick={()=>setIndex((index+count-1)%count)}><ChevronLeft/></button>
        <small>{index+1} / {count}</small>
        <button className="round" aria-label="Next example" onClick={()=>setIndex((index+1)%count)}><ChevronRight/></button>
      </div>
    </div>
    <button key={examples[index].invoice} className="choice sample" disabled={busy} onClick={()=>selectExample(index)}>
      <span><b>{examples[index].focus}</b>{examples[index].message}</span><Plus/>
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
  const [tour,setTour]=useState(()=>!preference('fern-tour'))
  const [browse,setBrowse]=useState(false)
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const field=useRef<HTMLTextAreaElement>(null)
  const submission=useRef<{body:string;id:string}>()
  const sample=message===demo.opening
  const resume=sample && demo.active
  const cases=demo.cases || []
  const listing=new URLSearchParams(location.search).has('cases')
  function insert(invoice:string) {
    const next=message.match(/\bINV-D\d+\b/i) ? message.replace(/\bINV-D\d+\b/i,invoice) : invoice+' — '+message
    if(next.length>2000){setError('Shorten your message to make room for the invoice number.');return}
    setMessage(next)
    setError('')
    setBrowse(false)
    requestAnimationFrame(()=>field.current?.focus())
  }
  async function analyze() {
    setBusy(true)
    setError('')
    try {
      if(submission.current?.body!==message)submission.current={body:message,id:crypto.randomUUID()}
      const id=resume || (await request<{case_id:string}>('/inbox/events',{
        sender:'customer', message_id:sample?demo.message_id:submission.current.id, text:message
      })).case_id
      location.assign('/?case='+encodeURIComponent(id))
    } catch(e) {setError((e as Error).message);setBusy(false)}
  }
  return <div className={'desk inbox'+(startsDark()?' dark':'')}>
    <main>
      <div className="spread"><Brand/>{listing?<a className="primary" href="/" onClick={startDispute}><Plus/>New dispute</a>:
        <div className="cap"><button className="subtle replay" aria-label="Replay tour" title="Replay tour" disabled={busy} onClick={()=>setTour(true)}><CircleHelp/>Tour</button>
          <a className="subtle" href="/?cases"><FolderOpen/>My cases ({cases.length})</a></div>}</div>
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
          <div className="spread composer-heading">
            <label className="cap" htmlFor="complaint"><Mail/>Customer message</label>
            <button className="subtle browse" disabled={busy} onClick={()=>setBrowse(true)}><FileSearch/>Explore available sample invoices</button>
          </div>
          <textarea id="complaint" ref={field} maxLength={2000} disabled={busy} value={message}
            placeholder="Type your own customer message or choose an example below."
            onChange={e=>setMessage(e.target.value)} aria-describedby="usage"/>
          <Examples examples={demo.catalogue} freeze={tour||browse} busy={busy} choose={text=>{setMessage(text);field.current?.focus()}}/>
          <p className="muted" id="usage">Use fictional data only. The agent receives your message and invoice matches. Payments and outgoing messages are simulated.</p>
          <div className="spread actions">
            <span role="status">{busy?'Opening case…':demo.remaining===0?'AI limit reached. You can still reopen cases.':demo.remaining===undefined?'':demo.remaining+' AI calls left this visit'}</span>
            <button className="primary" disabled={busy || !message.trim() || (!resume && demo.remaining===0)} onClick={analyze}>
              {busy?'Working…':resume?'Resume dispute':'Analyze with AI'}<ArrowRight/></button>
          </div>
          {error && <p role="alert">{error}</p>}
        </section>
        {tour && <Tour stage="inbox" close={()=>setTour(false)}/>}
        {browse && <Modal title="Available sample invoices" close={()=>setBrowse(false)}>
          <p className="muted">Choose a fictional invoice to insert its number. Add your own claim using these starting records.</p>
          <div className="catalogue">{demo.catalogue.map(row=>
            <button key={row.invoice} className="choice" onClick={()=>insert(row.invoice)}>
              <span><b>{row.invoice} · {money(row.billed*row.unit_sen)}</b>
                <small>{row.billed} units × {money(row.unit_sen)} · {row.signed} signed for</small>
                <small>{row.transfer_sen==null?'No transfer on file':money(row.transfer_sen)+' received · BANK-'+row.invoice.slice(4)+'-wire'}</small>
              </span><Plus/>
            </button>)}</div>
          {error && <p role="alert">{error}</p>}
        </Modal>}
      </>}
    </main>
  </div>
}
