import {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Intake} from './intake'
import {Communication} from './communication'
import {IssueEditor} from './issues'
import {Investigations} from './delivery'
import {request} from './workspace'
import type {Case, Demo, Line} from './workspace'
import {Dashboard} from './dashboard'
import {AgentInbox} from './agent-inbox'
import {startDispute, startsDark} from './visit'
import '@fontsource-variable/manrope'
import './style.css'
import './dashboard.css'
import './review-board.css'

const params = new URLSearchParams(location.search)
type Original = {kind:string; role:string; locator:string; raw_header:string; raw_row:string;
  importer:string; received:string|null; current:boolean}
function Desk() {
  const [item,setItem] = useState<Case>()
  const [adapters,setAdapters] = useState<Record<string,string>>({})
  const [error,setError] = useState('')
  const [original,setOriginal] = useState<Original>()
  const [demo,setDemo] = useState<Demo>()
  useEffect(()=>{
    async function open() {
      const session = await request<{case_id:string;demo?:Demo}>('/session', {})
      setDemo(session.demo)
      let id = params.get('case') || session.case_id
      // A stable external message ID makes reloads and restarts resume the same demo.
      const {demo} = session
      if (demo?.router==='openai' && !demo.cases?.includes(id)) return
      if (demo && !params.has('case') && !params.has('tools')) {
        const opened = await request<{case_id:string}>('/inbox/events', {
          sender:'customer', message_id:demo.message_id, text:demo.opening
        })
        id = opened.case_id
      }
      if (demo?.router!=='openai') setAdapters(await request('/demo/adapters'))
      setItem(await request('/cases/'+encodeURIComponent(id)))
    }
    open().catch(e=>setError(e.message))
  },[])
  const path = '/cases/'+encodeURIComponent(item?.id || '')
  useEffect(()=>{
    if(item && location.hash)document.getElementById(location.hash.slice(1))?.scrollIntoView()
  },[item?.id])
  async function refresh() {setItem(await request<Case>(path))}
  useEffect(()=>{
    if (!item?.pending_rechecks.length && !item?.runs.some(r=>r.status==='queued' || r.status==='running')) return
    let active=true
    const timer=setTimeout(()=>{request<Case>(path).then(next=>{if(active)setItem(next)})
      .catch(e=>setError(String(e)))},650)
    return ()=>{active=false;clearTimeout(timer)}
  },[item,path])
  function sourceLink(ref:string,label:string) {
    const url = path+'/sources/'+encodeURIComponent(ref)
    return <a key={ref} href={url} onClick={async e=>{
      e.preventDefault()
      try {setOriginal(await request<Original>(url))}
      catch (err) {setError(String(err))}
    }}>{label}</a>
  }
  async function confirm(line:Line,ref?:string) {
    try {
      await request(path+'/links',{expected_revision:item?.facts_revision,invoice:line.invoice,line:line.line,source_ref:ref})
      setError('')
    } catch (e) {setError(String(e))}
    try {await refresh()} catch (e) {setError(String(e))}
  }
  if (demo?.router==='openai' && !demo.cases?.includes(params.get('case') || '')) return <AgentInbox demo={demo}/>
  if (!item) return <main className={startsDark()?'loading dark':'loading'}>{error ? <p role="alert">{error} <a href="/">Try again</a></p>
    : <p role="status">Opening invoice…</p>}</main>
  const guided = demo && (demo.cases?.includes(item.id) || item.id===demo.checkpoint || item.messages.some(m=>m.message_id===demo.message_id))
  if (demo && guided && (demo.router==='openai' || !params.has('tools'))) {
    return <Dashboard item={item} demo={demo} refresh={refresh} error={error}/>
  }
  return <main className="tools"><header>Accounts receivable
    {demo?.router==='openai' && <a href="/" onClick={startDispute}>New dispute</a>}
    {demo && (guided || demo.router==='fixed') && <a href={guided?'/?case='+encodeURIComponent(item.id):'/'}>Return to guided desk</a>}</header><h1>Invoice Resolution Assistant</h1>
    {demo?.router==='openai' && <p>Use fictional data only. The agent receives submitted messages and invoice matches for interpretation. You approve all actions.</p>}
    <p>Fictional demo · One designated operator · Malaysian ringgit · Whole boxes</p>
    <p>Structured exports, simulated inbox and destinations, and a local ledger. Live mail, banking, OCR, tax disputes and general accounting are outside this demo.</p>
    {error && <p role="alert">{error}</p>}
      <section><h2>Case {item.id}</h2><dl>{Object.entries({
        Account:item.account, Owner:item.owner, State:item.state, 'Facts revision':item.facts_revision
      }).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      <h3>Candidate invoice lines</h3><ul>{item.candidate_lines.map(l=>
        <li key={JSON.stringify([l.invoice,l.line])}>{l.invoice} · {l.line} · {l.sku} · {l.order}{' '}
          {l.selected ? '— confirmed' : <button onClick={()=>confirm(l)}>Confirm line</button>}</li>)}</ul>
      <h3>Source findings</h3>{item.findings.length===0 && <p>Awaiting linked evidence.</p>}
      <ul>{item.findings.map(f=><li key={f.refs[0]}>{f.label}{f.boxes!==null && ' · '+f.boxes+' boxes'} · {f.line}{' '}
        {f.refs.map(r=>sourceLink(r,'Inspect '+r))}</li>)}</ul>
      {item.signed_totals.map(t=><p key={JSON.stringify([t.invoice,t.line])}><strong>{t.boxes} boxes supported by signed receipts</strong> · {t.line}</p>)}
      </section>
      <section><h2>Original thread</h2>{item.messages.map(m=><article key={m.id}>
        <strong>{m.sender}</strong> · {m.message_id}{m.thread_ref && ' · Thread '+m.thread_ref}
        {m.request_ref && ' · Request '+m.request_ref}<p className="original">{m.body}</p>
        {m.attachments.map(a=><p key={a.position}>{a.filename} · {a.status} {a.reason}</p>)}
      </article>)}</section>
      <IssueEditor item={item} refresh={refresh} sourceLink={sourceLink}/>
      <Investigations category="delivery" item={item} refresh={refresh} sourceLink={sourceLink}/>
      <Investigations category="price" item={item} refresh={refresh} sourceLink={sourceLink}/>
      <Investigations category="payment" item={item} refresh={refresh} sourceLink={sourceLink}/>
      <Communication item={item} refresh={refresh} sourceLink={sourceLink}/>
      <section><h2>Source versions</h2><ul>{item.sources.map(s=><li key={s.ref}>
        {sourceLink(s.ref,s.ref)} · {s.role} · {s.status==='accepted'?'active':s.status}
        {s.status==='pending' && <><p>{s.reason}</p>{s.candidates.map(l=>
          <button key={JSON.stringify(l)} onClick={()=>confirm(l,s.ref)}>Link to {l.invoice} / {l.line}</button>)}</>}
      </li>)}</ul>
      {item.available_records.length>0 && <><h3>Unlinked account imports</h3>{item.available_records.map(s=>
        <article key={s.ref}>{s.ref} · {s.reason} {s.candidates.map(l=>
          <button key={JSON.stringify(l)} onClick={()=>confirm(l,s.ref)}>Link to {l.invoice} / {l.line}</button>)}</article>)}</>}
      </section>
      <Intake caseId={item.id} messages={item.messages} issues={item.issues} adapters={adapters} refresh={refresh}
        demoCase={demo && (item.id===demo.checkpoint?'checkpoint':
          item.messages.some(m=>m.message_id===demo.message_id)?'compound':undefined)}/>
      <section><h2>Case history</h2><ol>{item.history.map(h=><li key={h.seq}>
        {h.kind.replaceAll('_',' ')} · {h.actor} · facts revision {h.facts_revision}
        {h.kind==='complaint_closed' && <p>{h.details.outcome_reason} · Receipt {h.details.id}</p>}
        {h.details.findings?.map(f=><div key={f.refs[0]}>{f.label} {f.boxes!==null && f.boxes+' boxes'}{' '}
          {f.refs.map(r=>sourceLink(r,'View historical row '+r))}</div>)}</li>)}</ol></section>
    {original && <dialog open aria-label="Original source row" ref={d=>d?.focus()} tabIndex={-1}
      onKeyDown={e=>{if(e.key==='Escape')setOriginal(undefined)}}>
      <h2>Original source row</h2><p>{original.locator} · {original.current?'Active':'Superseded'} · {original.role}</p>
      <pre>{original.raw_header}{original.raw_row}</pre><p>{original.importer} · {original.received || 'Development checkpoint'}</p>
      <button onClick={()=>setOriginal(undefined)}>Close source</button>
    </dialog>}</main>
}
createRoot(document.getElementById('root')!).render(<Desk />)
