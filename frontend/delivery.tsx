import {ArrowRight, Check} from 'lucide-react'
import {BalanceChange, FindingSummary} from './review-summary'
import {useState} from 'react'
import {FindingFigures} from './finding-figures'
import {ringgit} from './guide'
import type {ReactNode} from 'react'
import {request} from './workspace'
import type {Case,DeliveryFinding} from './workspace'

type Preview = {id:string;version:number;digest:string;preview:{
  facts_revision:number;recipient:string;owner:string;wording:string;text:string;action:string
  billed:number;signed:number;final_unshipped:number;sources:string[];effect:Record<string,unknown> & {
    amount_sen?:number;components?:{reason:string;coverage:string;quantity_boxes:number;amount_sen:number}[]
  };balance_sen?:number;projected_balance_sen?:number
}}
type Props = {item:Case;refresh:()=>Promise<void>;sourceLink:(ref:string,label:string)=>ReactNode}

function Investigation({item,history,refresh,sourceLink,category}:Props & {history:DeliveryFinding[];category:'delivery'|'price'|'payment'}) {
  const current = history[history.length-1]
  const pending = item.pending_rechecks.find(q=>q.issue===current.issue)
  const [proposal,setProposal] = useState<Preview>()
  const [key,setKey] = useState('')
  const [busy,setBusy] = useState(false)
  const [notice,setNotice] = useState('')
  const visible = proposal?.preview.facts_revision === item.facts_revision ? proposal : undefined
  async function act(operation:'preview'|'edit'|'approve'|'reject') {
    setBusy(true)
    try {
      if (operation==='preview') {
        const endpoint = current.action==='reconcile'?'reconciliations':'proposals'
        const scope = current.action==='reconcile' && current.bundle_basis
          ? {issues:[current.bundle_basis.delivery,current.bundle_basis.price],line:current.line} : {issue:current.issue}
        setProposal(await request('/cases/'+encodeURIComponent(item.id)+'/'+endpoint,{
          ...scope,expected_revision:item.facts_revision
        }))
        setKey(crypto.randomUUID())
        setNotice('')
      } else if (proposal) {
        const path = '/proposals/'+encodeURIComponent(proposal.id)
        const token = {expected_revision:proposal.preview.facts_revision,version:proposal.version,digest:proposal.digest}
        if (operation==='edit') {
          setProposal(await request(path,{...token,wording:proposal.preview.wording==='standard'?'courteous':'standard'},'PATCH'))
          setKey(crypto.randomUUID())
        } else {
          const receipt = await request<{id:string}>(path+'/decisions',{
            ...token,decision:operation,request_key:key
          })
          setProposal(undefined)
          setNotice(item.records?'Decision recorded in Activity.':'Decision recorded · '+receipt.id)
        }
      }
      await refresh()
    } catch(e) {setNotice(String(e)); await refresh()} finally {setBusy(false)}
  }
  const payment = current.category === 'payment'
  const money = (sen:number)=>'RM'+(sen/100).toFixed(2)
  const display = (text:string)=>item.records ? ringgit(text) : text
  const amount = (sen?:number)=>sen==null?'—':display(sen+' sen')
  const pricing = current.category === 'price'
  if (pending && item.records) return <article>
    <FindingSummary item={item} f={current} category={category} pending={pending}/>
    <div className="record-links">{current.sources.map(ref=>sourceLink(ref,'Inspect '+ref))}</div>
  </article>
  if (pending) return <article><h3>{current.invoice || 'Unlinked invoice'}</h3>
    <p role="status">Recheck pending · revision {pending.target_revision}</p>
    <p>Needs review · Owner: AR clerk. Wait for the worker to verify the changed records before approving an action.</p>
    {pending.balance_sen!=null && <p>Posted invoice balance · {money(pending.balance_sen)} · Reminders {pending.reminders}</p>}
    {current.sources.map(ref=>sourceLink(ref,'Inspect '+ref+' '))}
  </article>
  const links = (refs:string[])=>refs.map(ref=>sourceLink(ref,(payment?'Payment evidence ':pricing?'Pricing evidence ':'Delivery evidence ')+ref+' '))
  const previewButton = current.action && !visible && <button className={item.records?'primary':undefined} disabled={busy} onClick={()=>act('preview')}>Preview {current.action==='review_outcome'?'outcome review':current.action==='allocate'?'allocation':current.action==='reconcile'?'reconciliation':current.action}{item.records && <ArrowRight/>}</button>
  return <article data-investigation={current.issue}>
    {item.records ? <>
      <FindingSummary item={item} f={current} category={category}/>
      {payment && <details><summary>Transfer details</summary>
        {current.scope && <p>Payment reference · {current.scope.replace(/^remittance\//,'Payment advice ').replace(/^transfer\//,'Bank transfer ')}</p>}
        {Object.entries(current.transfers || {}).map(([id,t])=><p key={id}>{id} · {money(t.available_sen)} available · {t.supported?'Verified':'Needs verification'}</p>)}
        {current.reminders && <p>Payment reminders · {current.reminders}</p>}
      </details>}
      {pricing && current.basis?.agreement_source && <p>
        {sourceLink(current.basis.agreement_source,current.basis.agreement_source)}
        {current.basis.quantity_boxes} units × ({amount(current.basis.billed_unit_sen)} − {amount(current.basis.agreed_unit_sen)}) = {amount(current.basis.adjustment_sen)}
      </p>}
      {pricing && Object.entries(current.candidates || {}).map(([ref,reason])=>
        <p key={ref}>{sourceLink(ref,ref)} {display(reason)}</p>)}
      <div className="finding-controls">
        <div className="record-links">{links(current.sources)}</div>
        {previewButton}
      </div>
    </> : <>
    <h3>{current.invoice || 'Unlinked invoice'} · {current.scope || (payment?'Invoice-wide payment':'Coverage to confirm')}</h3>
    <p>{current.state} · Owner: {current.owner}</p>
    {payment ? <>
      <p>Payment outcome · {current.outcome}</p>
      <p>Invoice balance · {current.balance_sen == null ? 'Awaiting verification' : <span data-figure="due_sen">{money(current.balance_sen)}</span>}</p>
      <p>Reminders · <span data-figure="reminders">{current.reminders}</span></p><p>Complaint status · {item.state}</p>
      {Object.entries(current.transfers || {}).map(([id,t])=><p key={id}>{id} · {money(t.available_sen)} available · {t.supported?'Verified':'Needs verification'}</p>)}
    </> : pricing ? <>
      {current.basis?.agreement_source && <p>Governing agreement {sourceLink(current.basis.agreement_source,current.basis.agreement_source)} · {current.basis.quantity_boxes} boxes × ({amount(current.basis.billed_unit_sen)} − {amount(current.basis.agreed_unit_sen)}) = {amount(current.basis.adjustment_sen)}</p>}
      {current.posted_line_sen!==undefined && <p>Posted line total · {amount(current.posted_line_sen)}</p>}
      {!current.completion && current.projected_line_sen!==undefined && <p>Projected line total · {amount(current.projected_line_sen)}</p>}
      <ul>{Object.entries(current.candidates || {}).map(([ref,reason])=><li key={ref}>{sourceLink(ref,ref)} · {display(reason)}</li>)}</ul>
    </> : <p>Billed {current.billed ?? 'unknown'} · Signed <span data-figure="verified_boxes">{current.signed}</span> · Final unshipped {current.final_unshipped} · Unverified <span data-figure="unverified_boxes">{current.unverified ?? 'unknown'}</span> boxes</p>}
    <FindingFigures finding={current} investigation/>
    <p>{display(current.reason)}</p>{links(current.sources)}
    </>}
    {current.original_receipt && <details><summary>Original receipt {current.original_receipt.id}</summary>
      {current.original_receipt.source && sourceLink(current.original_receipt.source,'Inspect original source')}
      {!item.records && <pre>{JSON.stringify(current.original_receipt,null,2)}</pre>}</details>}
    {current.request && (item.records ? <details><summary>Outstanding request</summary>{current.request}</details> :
      <p>Outstanding request · {current.request}</p>)}
    {current.remedy && <details><summary>Approved remedy {current.remedy}</summary>
      {item.records ? 'Recorded in Activity' : <pre>{JSON.stringify(current.approved_effect,null,2)}</pre>}</details>}
    {current.completion && <p>Completion receipt {current.completion.id} · {amount(current.completion.posted_sen)} posted · {sourceLink(current.completion.source,'Inspect completion')}</p>}
    {!item.records && previewButton && <p>{previewButton}</p>}
    {visible && <fieldset className="approval" disabled={busy}><legend>Review {visible.preview.action==='review_outcome'?'disputed outcome':visible.preview.action==='allocate'?'allocation':visible.preview.action} · version {visible.version}</legend>
      {item.records?<p>Simulated recipient · <b>{visible.preview.recipient}</b></p>:
        <p>Simulated recipient: {visible.preview.recipient} · Owner: {visible.preview.owner}</p>}
      {item.records && visible.preview.effect.components && <BalanceChange credit before={visible.preview.balance_sen}
        amount={visible.preview.effect.amount_sen} after={visible.preview.projected_balance_sen}/>}
      {item.records && visible.preview.action==='allocate' && visible.preview.balance_sen!=null &&
        visible.preview.effect.amount_sen!=null && <BalanceChange before={visible.preview.balance_sen}
          amount={visible.preview.effect.amount_sen} after={visible.preview.balance_sen-visible.preview.effect.amount_sen}/>}
      <blockquote>{display(visible.preview.text)}</blockquote>
      {visible.preview.effect.components && <div>
        <table><thead><tr><th>Reason</th><th>Coverage</th><th>{item.records?'Units':'Boxes'}</th><th>Credit</th></tr></thead>
          <tbody>{visible.preview.effect.components.map(c=><tr key={c.reason}><td>{c.reason}</td>
            <td>{c.coverage}</td><td>{c.quantity_boxes}</td><td>{money(c.amount_sen)}</td></tr>)}</tbody></table>
        {!item.records && <><p>Total credit · {money(visible.preview.effect.amount_sen!)}</p>
        <p>Current balance · {money(visible.preview.balance_sen!)} · Projected balance · {money(visible.preview.projected_balance_sen!)}</p></>}
      </div>}
      <details><summary>{item.records?'Supporting records and quantities':'Verified slots and effects'}</summary>
        {!payment && visible.preview.billed!=null && <p>{visible.preview.billed} billed{!pricing && <> · {visible.preview.signed} signed · {visible.preview.final_unshipped} finally unshipped</>}</p>}
        {!item.records && <pre>{JSON.stringify(visible.preview.effect,null,2)}</pre>}{links(visible.preview.sources)}</details>
      <div className="approval-actions"><button onClick={()=>act('edit')}>{visible.preview.wording==='standard'?'Add courteous opening':'Use standard wording'}</button>
      <button className={item.records?'primary':undefined} onClick={()=>act('approve')}>{item.records && <Check/>}Approve preview</button> <button onClick={()=>act('reject')}>Reject preview</button></div>
    </fieldset>}
    {notice && <p role="status">{notice}</p>}
    {history.length>1 && <details><summary>Earlier {payment?'payment':pricing?'pricing':'delivery'} findings</summary>{history.slice(0,-1).map(f=>
      <p key={f.seq}>Facts revision {f.facts_revision} · {!payment && !pricing && <>{f.signed} signed · </>}{display(f.reason)} {links(f.sources)}</p>)}</details>}
    {item.decisions.filter(d=>d.issue===current.issue).map(d=>
      <details key={d.id}><summary>Decision receipt {d.id} · {d.decision} · v{d.version}</summary>
        <p>{d.proposal} · {d.preview.recipient}</p><blockquote>{display(d.preview.text)}</blockquote></details>)}
  </article>
}

export function Investigations(props:Props & {category:'delivery'|'price'|'payment'}) {
  const groups = new Map<string,DeliveryFinding[]>()
  for (const f of props.item[`${props.category}_findings`]) groups.set(f.issue,[...(groups.get(f.issue) || []),f])
  return groups.size ? <section>{!props.item.records && <h2>{props.category==='payment'?'Payment':props.category==='price'?'Pricing':'Delivery'} investigation</h2>}{Array.from(groups,([id,history])=>
    <Investigation key={id} {...props} history={history}/>)}</section> : null
}
