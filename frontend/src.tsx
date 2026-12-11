import {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Intake} from './intake'
import {Communication} from './communication'
import {IssueEditor} from './issues'
import {Investigations} from './delivery'
import {request} from './workspace'
import type {Case, Judging, Line} from './workspace'
import './style.css'

type Original = {kind:string; role:string; locator:string; raw_header:string; raw_row:string;
  importer:string; received:string|null; current:boolean}
function Desk() {
  const [item,setItem] = useState<Case>()
  const [adapters,setAdapters] = useState<Record<string,string>>({})
  const [error,setError] = useState('')
  const [original,setOriginal] = useState<Original>()
  const [judging,setJudging] = useState<Judging>()
  useEffect(()=>{
    async function open() {
      const session = await request<{case_id:string;judging?:Judging}>('/session', {})
      setJudging(session.judging)
      const id = new URLSearchParams(location.search).get('case') || session.case_id
      setAdapters(await request('/demo/adapters'))
      setItem(await request('/cases/'+encodeURIComponent(id)))
    }
    open().catch(e=>setError(e.message))
  },[])
  const path = '/cases/'+encodeURIComponent(item?.id || '')
  async function refresh() {setItem(await request<Case>(path))}
  async function openCompound() {
    if (!judging) return
    try {
      const opened = await request<{case_id:string}>('/inbox/events', {
        sender:'customer', message_id:judging.message_id, text:judging.opening
      })
      location.assign('/?case='+encodeURIComponent(opened.case_id))
    } catch (e) {setError(String(e))}
  }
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
  return <main><header>Fern Distribution · Accounts receivable</header><h1>Invoice Resolution Assistant</h1>
    <p>Fictional demo · One designated operator · MYR in integer sen · Whole boxes</p>
    <p>Structured exports, simulated inbox and destinations, and a local ledger. Live mail, banking, OCR, tax disputes and general accounting are outside this demo.</p>
    {error && <p role="alert">{error}</p>}
    {item ? <>
      {judging && <section aria-label="Judging workspace"><h2>Synthetic judging workspace</h2>
        <p>Live interpretation · {judging.router==='fixed'?'fixed rules':'hosted model'}</p>
        <blockquote>{judging.opening}</blockquote>
        <button onClick={openCompound}>Open or resume compound complaint</button>{' '}
        <a href={'/?case='+encodeURIComponent(judging.checkpoint)}>Open confirmed-shortage checkpoint</a>
        {item.id===judging.checkpoint && <p><strong>Saved D11 starting checkpoint.</strong> Warehouse and sales evidence loaded. Clerk approvals and billing completion are live.</p>}
      </section>}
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
      <Intake caseId={item.id} issues={item.issues} adapters={adapters} refresh={refresh}
        judgingCase={judging && (item.id===judging.checkpoint?'checkpoint':
          item.messages.some(m=>m.message_id===judging.message_id)?'compound':undefined)}/>
      <section><h2>Case history</h2><ol>{item.history.map(h=><li key={h.seq}>
        {h.kind.replaceAll('_',' ')} · {h.actor} · facts revision {h.facts_revision}
        {h.kind==='complaint_closed' && <p>{h.details.outcome_reason} · Receipt {h.details.id}</p>}
        {h.details.findings?.map(f=><div key={f.refs[0]}>{f.label} {f.boxes!==null && f.boxes+' boxes'}{' '}
          {f.refs.map(r=>sourceLink(r,'View historical row '+r))}</div>)}</li>)}</ol></section>
    </> : !error && <p>Opening case…</p>}
    {original && <dialog open aria-label="Original source row" ref={d=>d?.focus()} tabIndex={-1}
      onKeyDown={e=>{if(e.key==='Escape')setOriginal(undefined)}}>
      <h2>Original source row</h2><p>{original.locator} · {original.current?'Active':'Superseded'} · {original.role}</p>
      <pre>{original.raw_header}{original.raw_row}</pre><p>{original.importer} · {original.received || 'Development checkpoint'}</p>
      <button onClick={()=>setOriginal(undefined)}>Close source</button>
    </dialog>}</main>
}
createRoot(document.getElementById('root')!).render(<Desk />)
