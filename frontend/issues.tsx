import {Check, Plus, RefreshCw, Trash2} from 'lucide-react'
import {MatchSummary, ScopeTips} from './review-summary'
import {useState} from 'react'
import {FindingFigures} from './finding-figures'
import type {ReactNode} from 'react'
import {actorLabel, request, retryAnalysis} from './workspace'
import type {Case, Category, Selection} from './workspace'

function blank(category:Category='delivery',span='',invoice:string|null=null):Selection {
  return {category,span,invoice,line:null,coverage:null,reference:null}
}

type ReviewProps={compact?:boolean;onSaved?:()=>void;item:Case;refresh:()=>Promise<void>;sourceLink:(ref:string,label:string)=>ReactNode}
export function IssueEditor({item,refresh,sourceLink,compact,onSaved}:ReviewProps) {
  const [chosen,setChosen]=useState('')
  const last=item.runs.filter(r=>r.operation==='interpret').at(-1)
  const original=compact && !item.issues.length && last?.facts_revision===item.facts_revision && last.result?.claim_message
  const message=item.messages.find(m=>m.id===(chosen || original)) || (compact && item.messages.filter(m=>m.sender==='customer').at(-1)) || item.messages.at(-1)
  if (!message) return null
  return <section id="issues">{!compact && <h2>Issue review</h2>}
    {(!compact || item.messages.length>1) && <label>Message to review<select value={message.id} onChange={e=>setChosen(e.target.value)}>
      {item.messages.map(m=><option key={m.id} value={m.id}>{compact?m.sender+' · '+m.body.slice(0,65):m.message_id}</option>)}
    </select></label>}
    <Review compact={compact} onSaved={onSaved} key={message.id} item={item} message={message} refresh={refresh} sourceLink={sourceLink}/>
  </section>
}

function Review({item,message,refresh,sourceLink,compact,onSaved}:ReviewProps & {message:Case['messages'][number]}) {
  const attempts=item.runs.filter(r=>r.operation==='interpret' && ((compact && r.result?.claim_message || r.message)===message.id))
  const latest=attempts.at(-1)
  const current=latest?.facts_revision===item.facts_revision && latest.status==='completed' ? latest.result : null
  const [draft,setDraft]=useState<{claims:Selection[];revision:number;key:string}|null>(null)
  const [search,setSearch]=useState('')
  const [notice,setNotice]=useState('')
  const [busy,setBusy]=useState(false)
  const path='/cases/'+encodeURIComponent(item.id)
  const saved=item.claims.filter(c=>c.message===message.id).map(c=>{
    const issue=item.issues.find(i=>i.id===c.issue)!
    return {category:issue.category,invoice:issue.invoice,line:issue.line,span:c.span,
      coverage:issue.category==='payment'?null:issue.coverage,reference:c.reference}
  })
  const listing=latest?.shortlist
  const candidates=listing?.candidates || []
  const exact=candidates.filter(c=>c.reasons.includes('Exact invoice reference'))
  const aliases=candidates.filter(c=>!c.reasons.includes('Within date window'))
  const plausible=exact.length || aliases.length || candidates.length
  const defaults=saved.length?saved:(current?.claims || []).map(c=>{
    const claim=blank(c.category,c.span,plausible===1?c.handle:null)
    const lines=item.candidate_lines.filter(l=>l.invoice===claim.invoice)
    if(compact && c.category!=='payment' && lines.length===1)claim.line=lines[0].line
    if(compact && claim.invoice){
      const scope=current?.inspection?.[c.category]
      if(claim.line && scope?.line===claim.line && scope.scope==='Whole line' &&
          lines[0].coverage.includes('Whole line'))claim.coverage='Whole line'
      if(c.category==='payment'){
        const wires=item.records?.filter(r=>r.kind==='transfer' && r.invoice===claim.invoice && scope?.sources.includes(r.ref))
        if(scope?.available_sen && wires?.length===1 && wires[0].reference && Object.values(scope?.transfers||{}).filter(t=>t.supported).length===1)
          claim.reference=wires[0].reference
      }
    }
    return claim
  })
  const selections=draft?.claims || defaults
  const stale=!!draft && draft.revision!==item.facts_revision
  function edit(claims:Selection[]) {
    setDraft({claims,revision:draft?.revision ?? item.facts_revision,key:crypto.randomUUID()})
    setNotice('')
  }
  function change(i:number,patch:Partial<Selection>) {
    edit(selections.map((c,index)=>index===i?{...c,...patch}:c))
  }
  const invoices=Array.from(new Set(item.candidate_lines.filter(l=>
    [l.invoice,l.line,l.sku,l.order].some(s=>s.toLowerCase().includes(search.toLowerCase()))).map(l=>l.invoice)))
  async function save() {
    setBusy(true)
    const decision=draft || {claims:selections,revision:item.facts_revision,key:crypto.randomUUID()}
    setDraft(decision)
    try {
      await request(path+'/issues',{message:message.id,expected_revision:decision.revision,
        request_key:decision.key,claims:decision.claims},'PUT')
      await refresh();setDraft(null);setNotice('Issue split confirmed.');onSaved?.()
    } catch(e) {setNotice(String(e));await refresh()} finally {setBusy(false)}
  }
  async function retry() {
    setBusy(true)
    setNotice('')
    try {
      if(latest)await retryAnalysis(item,latest)
      else await request(path+'/runs',{message:message.id,expected_revision:item.facts_revision})
      await refresh()
    }
    catch(e) {setNotice(String(e))} finally {setBusy(false)}
  }
  const receiptLookup=current?.inspection?.receipt_lookup
  const category=receiptLookup ? 'payment' : current?.inspection?.reply_category ?? (current?.claims.length===1 ? current.claims[0].category : undefined)
  const proposed=category && current?.inspection?.[category]
  const handoff=current?.operation==='clarify_link' ? (plausible>1?'Which shortlisted invoice does this complaint concern?':'Confirm the invoice, line or disputed claim.')
    : current?.operation==='propose_issues' ? 'Confirm the proposed issue scopes: '+current.claims.map(c=>c.category).join(', ')+'.'
    : current?.operation==='refer_to_clerk' ? 'Review the original message and identify the disputed claim.' : undefined
  return <>
    {compact?<MatchSummary message={message} attempt={latest} revision={item.facts_revision} ambiguous={plausible>1}/>:<>
    <blockquote className="original">{message.body}</blockquote>
    {latest && <p role={latest.status==='failed'?'alert':undefined}>{latest.variant==='openai'?'AI agent':'Interpreter · '+latest.variant} · {latest.status} {current?.operation.replaceAll('_',' ')}
      {latest.error && ' · '+latest.error}
      {latest.facts_revision!==item.facts_revision && ' · Earlier facts revision'}</p>}
    </>}
    {!compact && proposed && <article aria-label="Proposed finding" data-run={latest?.id}>
      <strong>{proposed.action || 'Review'} · {current?.inspection?.decision_owner || proposed.owner}</strong><p>{proposed.reason}</p>
      <FindingFigures finding={proposed}/>
      {proposed.action==='allocate' && <p>Confirm the payment scope and approve the proposal before posting.</p>}
      {proposed.sources.map(ref=>sourceLink(ref,'Inspect proposed evidence '+ref))}
    </article>}
    {!compact && handoff && !receiptLookup && <article aria-label="Routing handoff" data-run={latest?.id}>
      <strong>AR clerk</strong><p>{handoff}</p><blockquote>{message.body}</blockquote>
      {current?.operation==='propose_issues' && current.claims.map(claim=>{
        const finding=current.inspection?.[claim.category]
        return finding && <section key={claim.category} aria-label={claim.category+' next step'}>
          <strong>{claim.category} · {finding.owner}</strong><p>{finding.reason}</p>
          <FindingFigures finding={finding}/>
          {finding.sources.map(ref=>sourceLink(ref,'Inspect '+claim.category+' evidence '+ref))}
        </section>
      })}
      {listing?.candidates.map(candidate=><p key={candidate.handle}>{candidate.handle} · {candidate.reasons.join(', ')}</p>)}
      {current?.inspection?.refs.map(ref=>sourceLink(ref,'Inspect candidate evidence '+ref))}
    </article>}
    {!compact && listing && <><h3>Shortlisted invoices</h3>
      <p>{candidates.length} of {listing.total} candidates · {listing.window_days}-day window around {listing.date}
        {listing.truncated && ' · List truncated'}{plausible>1 && ' · Multiple plausible invoices. Choose a scope.'}</p>
      <ul>{candidates.map(c=><li key={c.handle}>{c.handle} · {c.reasons.join(', ')} · {c.days} days apart</li>)}</ul></>}
    {!compact && current?.answer_span && <p>Reply answers the earlier request · {current.answer_span}</p>}
    {!compact && current?.inspection && <><h3>Sources for the proposed scope</h3>
      {current.inspection.needs_scope && <p>Select the invoice and applicable line.</p>}
      {current.inspection.findings.map(f=><p key={f.refs[0]}>{f.label} · {f.boxes ?? 'Unresolved'} · {f.line}</p>)}
      {current.inspection.refs.map(r=>sourceLink(r,'View '+r))}</>}
    {!compact && current?.additional.map((s,i)=><p key={i}>For clerk review · {s}</p>)}
    {compact && !!listing?.unknown?.length && <p role="alert">No invoice matches {listing.unknown.join(', ')}. Ask for the correct number in a customer follow-up.</p>}
    {compact && plausible>1 && <p>Possible matches · {(exact.length?exact:aliases.length?aliases:candidates).map(c=>c.handle).join(', ')}. Confirm the invoice with the customer.</p>}
    {compact ? <ScopeTips paymentOnly={!!selections.length && selections.every(c=>c.category==='payment')}/> : <label>Search this account’s invoices<input value={search} onChange={e=>setSearch(e.target.value)}
      placeholder="Invoice, order, line or product"/></label>}
    {search && <p>{invoices.join(', ') || 'No matching invoices.'}</p>}
    {selections.map((c,i)=>{
      const lines=item.candidate_lines.filter(l=>l.invoice===c.invoice)
      return <fieldset className={'claim '+c.category} key={i}><legend>Claim {i+1}{compact && ' · '+(c.category==='price'?'pricing':c.category)}</legend>
        <label>Category<select value={c.category} onChange={e=>change(i,{...blank(e.target.value as Category,c.span,c.invoice)})}>
          {['delivery','price','payment'].map(k=><option key={k}>{k}</option>)}</select></label>
        <label>{compact?'Customer’s exact words':'Exact claim span'}<input value={c.span} onChange={e=>change(i,{span:e.target.value})}/></label>
        <label>Invoice<select aria-label="Invoice" value={c.invoice || ''} onChange={e=>change(i,{invoice:e.target.value || null,line:null,coverage:null,reference:null})}>
          <option value="">Unresolved</option>{Array.from(new Set([...(c.invoice?[c.invoice]:[]),...invoices])).map(v=>
            <option key={v}>{v}</option>)}</select></label>
        {c.category==='payment'?<label>Invoice-wide payment reference<input value={c.reference || ''}
          onChange={e=>change(i,{reference:e.target.value || null})}/></label>:<>
          <label>Invoice line<select value={c.line || ''} onChange={e=>change(i,{line:e.target.value || null,coverage:null})}>
            <option value="">Unresolved</option>{lines.map(l=><option key={l.line}>{l.line}</option>)}</select></label>
          <label>Coverage<select value={c.coverage || ''} onChange={e=>change(i,{coverage:e.target.value || null})}>
            <option value="">Unresolved</option>{lines.find(l=>l.line===c.line)?.coverage.map(v=><option key={v}>{v}</option>)}</select></label></>}
        <button className="remove" onClick={()=>edit(selections.filter((_,idx)=>i!==idx))}>{compact && <Trash2/>}Remove claim</button>
      </fieldset>
    })}
    <div className="actions"><button onClick={()=>edit([...selections,blank()])}>{compact && <Plus/>}Add claim</button>
      <button className={compact?'primary':undefined} disabled={busy || stale || (!selections.length && !saved.length)} onClick={save}>{compact && <Check/>}{compact?'Confirm matches':'Confirm issue split'}</button>
      {item.ai_remaining!==0 && latest?.trace?.failure!=='limit' &&
        <button disabled={busy || latest?.status==='running' || latest?.status==='queued'} onClick={retry}>{compact && <RefreshCw/>}{compact?'Ask the agent again':'Retry interpretation'}</button>}
      {draft && <button onClick={()=>setDraft(null)}>Discard edits</button>}</div>
    {stale && <p>Facts changed. Discard edits to review the current evidence.</p>}
    <p role="status">{notice}</p>
    {item.issues.length>0 && <ul>{item.issues.map(i=><li key={i.id}>{i.category} · {i.invoice || 'Unlinked invoice'} ·
      {' '}{i.provisional?'Provisional':i.coverage} · Owner {actorLabel(i.owner)}</li>)}</ul>}
    {!compact && attempts.length>0 && <details><summary>Interpretation trace</summary>{attempts.map(r=><article key={r.id}>
      <p>{r.id} · {r.status} · revision {r.facts_revision}</p><pre>{JSON.stringify({
        shortlist:r.shortlist,result:r.result,trace:r.trace,error:r.error},null,2)}</pre></article>)}</details>}
  </>
}
