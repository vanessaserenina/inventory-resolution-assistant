import {Banknote, Check, ChevronDown, ClipboardCheck, Clock3, FileSearch, ReceiptText, Sparkles, X} from 'lucide-react'
import {money, ringgit} from './guide'
import type {Attempt, Case} from './workspace'

const actions:Record<string,string>={
  credit:'Credit', reconcile:'Combined credit', allocate:'Payment allocation', request:'Evidence request',
  explanation:'Explanation', replacement:'Replacement', review_outcome:'Outcome review'
}
const reviews:Record<string,string>={
  inspect_delivery:'Delivery review', inspect_price:'Price review', inspect_payment:'Payment review',
  clarify_link:'Clarification needed', propose_issues:'Claim matching', check_reply:'Reply review',
  refer_to_clerk:'Clerk review needed'
}

function Status({state}:{state:string}) {
  const ok=state==='completed'||state==='approve'
  const stopped=['failed','interrupted','reject'].includes(state)
  const Icon=ok?Check:stopped?X:Clock3
  return <span className={'record-status '+(ok?'ok':stopped?'stopped':'')}>
    <Icon/>{state==='approve'?'Approved':state==='reject'?'Rejected':state}</span>
}

function Receipt({entry,item}:{entry:Case['decisions'][number];item:Case}) {
  const {action,effect,invoice,recipient,line,text}=entry.preview
  const parts=effect.components ?? (effect.component?[effect.component]:[])
  const credit=action==='credit'||action==='reconcile'
  const Icon=credit?ReceiptText:action==='allocate'?Banknote:ClipboardCheck
  const posted=credit && [...item.delivery_findings,...item.price_findings].some(f=>
    f.remedy===entry.proposal && f.completion && f.completion.posted_sen===effect.amount_sen)
  return <article className="receipt-card">
    <div className="record-row">
      <span className="tile"><Icon/></span>
      <div><strong>{actions[action]||'Decision'} · {invoice}</strong>
        <small>{recipient} · Version {entry.version}</small></div>
      <Status state={entry.decision}/>
    </div>
    {parts.map(p=><div className="credit-line" key={p.component_id}>
      <span>{p.reason==='shortage'?'Unshipped':'Price difference'} · {p.quantity_boxes} {p.quantity_boxes===1?'unit':'units'}</span>
      <b>{money(p.amount_sen)}</b></div>)}
    {(parts.length>1 || action==='allocate') && <div className="credit-line">
      <strong>{credit?'Total credit':'Payment'}</strong><b>{money(effect.amount_sen)}</b></div>}
    {credit && entry.decision==='approve' && <div className="posting-state">{posted?
      <><Check/>Posting confirmed by billing</>:<><Clock3/>Billing confirmation required to change the balance</>}</div>}
    <details><summary>Receipt details</summary>
      <dl><dt>Evidence version</dt><dd>{entry.preview.facts_revision}</dd>
        {line && <><dt>Invoice line</dt><dd>{line}</dd></>}
        <dt>Receipt ID</dt><dd>{entry.id}</dd><dt>Proposal ID</dt><dd>{entry.proposal}</dd>
        {parts.map(p=><div key={p.component_id}><dt>Component ID</dt><dd>{p.component_id}</dd></div>)}
      </dl>
      <blockquote>{ringgit(text)}</blockquote>
    </details>
  </article>
}

function Run({run,item}:{run:Attempt;item:Case}) {
  const agent=run.operation==='interpret'
  const op=run.result?.operation
  const message=item.messages.find(m=>m.id===run.message)
  const title=agent?(op && reviews[op] || 'Agent review'):'Evidence check'
  const Icon=agent?Sparkles:FileSearch
  return <li className="record-row">
    <span className="tile"><Icon/></span>
    <div><strong>{title}</strong>
      <small>{agent?(message?.sender||'Agent')+' message':'Source records'} · Evidence version {run.facts_revision}</small>
      {run.error && <small>{run.error}</small>}
    </div>
    <Status state={run.status}/>
  </li>
}

export function ActivityRecords({item,agent}:{item:Case;agent:boolean}){
  return <div className="activity-records">
    <details className="record-group">
      <summary><ReceiptText/><span>Decision receipts</span><b>{item.decisions.length}</b><ChevronDown/></summary>
      {item.decisions.length===0 && <p className="muted">No decisions recorded yet.</p>}
      {item.decisions.map(d=><Receipt entry={d} item={item} key={d.id}/>)}
    </details>
    {agent?<details className="record-group">
      <summary><FileSearch/><span>Agent and evidence checks</span><b>{item.runs.length}</b><ChevronDown/></summary>
      <ol>{item.runs.map(r=><Run run={r} key={r.id} item={item}/>)}</ol>
    </details>:<details><summary>Interpretation trace</summary><pre>{JSON.stringify(item.runs,null,2)}</pre></details>}
  </div>
}
