import {useEffect, useLayoutEffect, useRef, useState} from 'react'
import type {ReactNode} from 'react'
import {ArrowRight, Check, CircleHelp, ChevronRight, PackageMinus, Truck, X} from 'lucide-react'
import {BalanceChange} from './review-summary'
import {CustomerDraft, saveDraft} from './communication'
import {request} from './workspace'
import type {Reply, Selection} from './workspace'
import {money, ringgit, titles} from './guide'
import type {Guide} from './guide'

type Sample = 'shortage'|'transit'|'terms'|'billing'|'finance'
type Proposal = {id:string;version:number;digest:string;preview:{
  facts_revision:number;recipient:string;text:string;balance_sen?:number;projected_balance_sen?:number
  effect?:{amount_sen?:number;components?:{reason:string;quantity_boxes:number;amount_sen:number}[]}
}}
export function Modal({title,children,close,busy=false}:{
  title:string; children:ReactNode; close:()=>void; busy?:boolean
}) {
  const ref=useRef<HTMLDialogElement>(null)
  useLayoutEffect(()=>{
    const el=ref.current!
    el.showModal()
    return ()=>el.close()
  },[])
  return <dialog ref={ref} className="modal" aria-label={title}
    onCancel={e=>{e.preventDefault();if(!busy) close()}}
    onClick={e=>{if(e.target===ref.current && !busy)close()}}>
    <div className="sheet">
      <div className="spread"><h2>{title}</h2><button className="round" aria-label="Dismiss" disabled={busy} onClick={close}><X/></button></div>
      {children}
    </div>
  </dialog>
}

const labels:Record<string,string>={
  billed_boxes:'Units billed',unit_sen:'Price per unit',accepted_boxes:'Units received',
  dispatched_boxes:'Units dispatched',received_sen:'Transfer received',amount_sen:'Amount',signed:'Signed',
  invoice:'Invoice number',reference:'Payment reference',state:'Status',currency:'Currency',order_date:'Order date',
  unshipped_boxes:'Unshipped units',price_sen:'Agreed price',source_id:'Record ID',line:'Invoice line',
  agreed_unit_sen:'Agreed price per unit',sku:'Product code'
}
type Fields=Record<string,string>
type Original={filename:string;locator:string;row_number:number;role:string;current:boolean;body:Fields}

function csvCell(value:string) {
  const safe=/^\s*[=+@\-]/.test(value) ? "'"+value : value
  return '"'+safe.replaceAll('"','""')+'"'
}

export function RecordTable({body,filename}:{body:Fields;filename:string}) {
  const rows=Object.entries(body).filter(([key,v])=>key!=='workspace' && v!=='').map(([key,value])=>{
    const name=labels[key] || key.replace(/_boxes$/,'_units').replace(/_sen$/,'').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())
    if(key==='unit' && value==='box')value='unit'
    if(key==='components') {
      const parts:{reason:string;amount_sen:number}[]=JSON.parse(value)
      value=parts.map(p=>p.reason+' '+money(p.amount_sen)).join(' · ')
    }
    return [name,key.endsWith('_sen')?money(Number(value)):value]
  })
  const csv=[['Field','Value'],...rows].map(row=>row.map(csvCell).join(',')).join('\r\n')
  const details=rows.filter(([name])=>/^(Account|Coverage|Record ID|Version|Receiving event|Receipt id)$/.test(name))
  function table(fields:string[][]) {
    return <table aria-label={filename}><tbody>{fields.map(([name,value],i)=><tr key={i}>
      <th scope="row">{name}</th><td>{value}</td></tr>)}</tbody></table>
  }
  return <>
    <a className="download" download={filename} href={'data:text/csv;charset=utf-8,%EF%BB%BF'+encodeURIComponent(csv)}>
      Download {filename} for Excel</a>
    {table(rows.filter(row=>!details.includes(row)))}
    {!!details.length && <details><summary>Record identifiers</summary>{table(details)}</details>}
  </>
}

export function Source({guide,record,close,backLabel='Close source'}:{
  guide:Guide;record:string;close:()=>void;backLabel?:string
}) {
  const [row,setRow]=useState<Original>()
  const [error,setError]=useState('')
  useEffect(()=>{
    request<Original>(guide.path+'/sources/'+encodeURIComponent(record))
      .then(setRow).catch(e=>setError(e.message))
  },[guide.path,record])
  const kind=guide.records.find(r=>r.ref===record)?.kind
  return <Modal title={titles[kind||''] || 'Source record'} close={close}>
    {error ? <p role="alert">{error}</p> : !row ? <p>Opening record…</p> : <>
      <p className="muted">From the {row.role} team · {row.current?'Latest record':'Earlier version'}
        {row.row_number && ' · File row '+row.row_number}</p>
      <RecordTable body={row.body} filename={row.filename || row.locator.split('#')[0]}/>
    </>}
    <button className="primary" onClick={close}>{backLabel}</button>
  </Modal>
}

function matchedRecords(g:Guide, claim:Selection) {
  const finding=g.run?.result?.inspection?.[claim.category]
  return g.records.filter(record=>{
    if(!finding?.sources.includes(record.ref)) return false
    if(claim.category==='delivery') return record.kind==='receipt' && record.line===claim.line
    if(record.invoice!==claim.invoice) return false
    return claim.category==='payment'
      ? record.kind==='transfer' && record.reference===claim.reference
      : record.kind==='invoice' && record.line===claim.line
  })
}

// Compare one unambiguous number in the agent-selected span for display only.
// No interpretation, scope or financial effect depends on this annotation.
function claimedValue({span,category}:Selection) {
  const words=['zero','one','two','three','four','five','six','seven','eight','nine','ten',
    'eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen']
  const tens=['twenty','thirty','forty','fifty','sixty','seventy','eighty','ninety']
  const values=span.toLowerCase().replace(/\b(?:inv|bank|po)-[\w-]+/g,'').replace(/(\d),(?=\d{3}\b)/g,'$1')
    .match(/\d+(?:\.\d+)?|[a-z]+/g)?.flatMap(s=>words.includes(s)?[words.indexOf(s)]:
      tens.includes(s)?[(tens.indexOf(s)+2)*10]:/^\d/.test(s)?[Number(s)]:[])
  if(values?.length!==1 || /\b(hundred|thousand|million|dozen)\b/i.test(span))return
  return category==='delivery'?values[0]:Math.round(values[0]*100)
}

function ClaimCard({g,claim,busy,open}:{g:Guide;claim:Selection;busy:boolean;open:(ref:string)=>void}) {
  const missing=claim.category==='payment' && !claim.reference && g.missingTransfer
  const records=missing && g.bill && g.payment?.sources.includes(g.bill.ref) ? [g.bill] : matchedRecords(g,claim)
  const delivery=claim.category==='delivery'
  const price=claim.category==='price'
  const title=delivery?'Delivery':price?'Pricing':'Payment'
  const observed=delivery?g.delivery?.signed:price?g.unit:Number(g.wire?.received_sen)
  const expected=claimedValue(claim)
  const known=!missing && expected!=null && records.length===1 && observed!=null && Number.isFinite(observed)
  const status=!known?'unknown':observed===expected?'agree':'differ'
  const Icon=status==='agree'?Check:status==='differ'?X:CircleHelp
  return <article className={'match '+status}>
    <h3>{title} <small>{claim.invoice}</small></h3>
    <span className="verdict cap"><Icon/>{missing?'No matching transfer':!known?'Needs review':status==='agree'?
      delivery?'Receipt agrees':price?'Billed rate agrees':'Transfer matches':
      delivery?'Receipt differs':price?'Billed rate differs':'Amount differs'}</span>
    <q>{claim.span}</q>
    <p>{missing?'Finance needs a bank reference or remittance advice to trace this payment.':
      delivery?(g.delivery?.signed??'—')+' signed for · '+(g.billed??'—')+' billed':
      price?money(g.unit)+' billed per unit':money(Number(g.wire?.received_sen))+' received'}</p>
    {records.map(r=><button key={r.ref} aria-label={'Matched record · '+titles[r.kind]} className="subtle matched-record"
      disabled={busy} onClick={()=>open(r.ref)}>{titles[r.kind]}<ChevronRight/></button>)}
  </article>
}

function Credits({g,parts}:{g:Guide;parts:NonNullable<NonNullable<Proposal['preview']['effect']>['components']>}) {
  return <table className="credits">
    <thead><tr><th>Credit</th><th>Calculation</th><th>Amount</th></tr></thead>
    <tbody>{parts.map(c=>{
      const shortage=c.reason==='shortage'
      const agreed=g.price?.basis?.agreed_unit_sen
      const rate=shortage ? g.unit : agreed!=null && g.unit!=null ? g.unit-agreed : null
      return <tr key={c.reason}><td>{shortage?'Unshipped':'Price difference'}</td>
        <td>{c.quantity_boxes} units{rate!=null && c.quantity_boxes*rate===c.amount_sen &&
          (shortage?' × '+money(rate):' × ('+money(g.unit)+' − '+money(agreed)+')')}</td>
        <td><b>{money(c.amount_sen)}</b></td></tr>
    })}</tbody>
  </table>
}

export function Review({guide:g,refresh,close,edit}:{guide:Guide;edit:()=>void;refresh:()=>Promise<void>;close:()=>void}) {
  const {step,path,item,delivery,payment}=g
  const [record,setRecord]=useState<string>()
  const [reply,setReply]=useState<Reply>()
  const [proposal,setProposal]=useState<Proposal>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [draft,setDraft]=useState<string>()
  const [reason,setReason]=useState('')
  const [key]=useState(()=>crypto.randomUUID())
  const [initial]=useState({revision:item.facts_revision,step,run:g.run?.id})
  const {revision}=initial
  const update=step==='interim'||step==='final'
  const sample=step==='warehouse'||step==='terms'||step==='billing'||step==='finance'
  async function perform(action:()=>Promise<void>) {
    setBusy(true);setError('')
    try {await action()} catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  async function load(kind:Sample) {
    const data=await request<Reply>('/demo/'+encodeURIComponent(item.id)+'/samples/'+kind)
    setReply(data)
  }
  useEffect(()=>{
    if (step==='warehouse' && g.autoReply) {void perform(()=>load(item.replies?.includes('transit')?'transit':'shortage'));return}
    if (step==='terms' || step==='billing' || step==='finance') {void perform(()=>load(step));return}
    if (!update && !['credits','credit','explain','allocate','proof'].includes(step)) return
    const route=update?'/updates':step==='credits'?'/reconciliations':'/proposals'
    const fields=update?{kind:step}:step==='credits'?{
      issues:[delivery!.bundle_basis!.delivery,delivery!.bundle_basis!.price],line:delivery!.line
    }:{issue:(step==='credit'?g.singleCredit:step==='explain'?g.explanation:step==='allocate'?payment:delivery)!.issue}
    void perform(async()=>{
      setProposal(await request<Proposal>(path+route,{...fields,expected_revision:revision}))
    })
  },[])
  async function confirm() {
    if (reply) {
      const receipt=await request<{attachments:{status:string;reason:string}[]}>(
        '/demo/'+encodeURIComponent(item.id)+'/samples/'+reply.kind,{
        message_id:reply.message_id,digest:reply.digest,expected_revision:revision
      })
      const file=receipt.attachments[0]
      if (file?.status!=='accepted') throw Error(file?.reason || 'Check the attachment and try again.')
    } else if (step==='review') {
      await request(path+'/issues',{message:g.reviewMessage.id,expected_revision:revision,request_key:key,claims:g.claims},'PUT')
    } else if (step==='close') {
      await request(path+'/closure',{expected_revision:revision,outcome_reason:reason.trim()})
    } else if (proposal) {
      const current=update && draft!==undefined ? await saveDraft(path,proposal,draft) : proposal
      if(current!==proposal)setProposal(current)
      await request('/proposals/'+encodeURIComponent(current.id)+'/decisions',{
        version:current.version,digest:current.digest,expected_revision:current.preview.facts_revision,
        decision:'approve',request_key:key
      })
    } else return
    await refresh()
    close()
  }
  const preview=proposal?.preview
  const stale=revision!==item.facts_revision || initial.step!==step ||
    ((step==='review'||step==='manual') && initial.run!==g.run?.id)
  if (stale) return <Modal title="Evidence changed" close={close}>
    <p>Reopen the current action to review the latest records.</p><button className="primary" onClick={close}>Back to overview</button>
  </Modal>
  const confirmClaims=g.claims.length===1?'Confirm claim':g.claims.length===3?'Confirm three claims':'Confirm claims'
  const cta=reply?'Add reply to case':step==='review'?confirmClaims:step==='close'?'Confirm closure':
    update?'Approve and send':step==='credit'?'Approve credit':step==='explain'?'Accept explanation':step==='credits'?'Approve credits':step==='allocate'?'Approve payment':'Send request'
  return <>
  <Modal title={reply?'Review '+reply.sender+' reply':g.action[1]} close={close} busy={busy}>
    {step==='manual' && <>
      <div className="claim-grid"><article className="match unknown">
        <h3>Needs review</h3>
        <q>{g.reviewMessage.body}</q>
        <p>{g.action[2]}</p>
        {g.run?.shortlist && g.run.shortlist.candidates.length>1 &&
          <p>Possible matches · {g.run.shortlist.candidates.map(c=>c.handle).join(', ')}</p>}
      </article></div>
      <button className="subtle" disabled={busy} onClick={edit}>Edit matches</button>
    </>}
    {step==='review' && <>
      <div className="claim-grid">{g.claims.map(c=>
        <ClaimCard key={c.category} g={g} claim={c} busy={busy} open={setRecord}/>)}</div>
      <div className="spread"><span className="muted">Confirmation starts the investigation. No money moves.</span>
        <button className="subtle" disabled={busy} onClick={edit}>Edit matches</button></div>
    </>}
    {step==='warehouse' && !g.autoReply && !reply && <>
      <p>Simulate a warehouse response. You can review the evidence before adding it to this case.</p>
      <button className="choice" disabled={busy} onClick={()=>perform(()=>load('shortage'))}><PackageMinus/>
        <span><b>{delivery?.unverified} units never shipped</b><small>Investigate a shortage and the agreed price.</small></span><ChevronRight/></button>
      <button className="choice" disabled={busy} onClick={()=>perform(()=>load('transit'))}><Truck/>
        <span><b>All {g.billed} units left the depot</b><small>Investigate the missing proof of delivery.</small></span><ChevronRight/></button>
    </>}
    {reply && <>
      <blockquote className="reply"><strong>Simulated {reply.sender} reply</strong>{reply.text}</blockquote>
      {reply.attachments.map(file=><RecordTable key={file.filename} filename={file.filename} body={reply.preview}/>)}
      {step==='warehouse' && !g.autoReply && <button className="subtle" disabled={busy} onClick={()=>setReply(undefined)}>Choose another reply</button>}
    </>}
    {preview && <>
      <p className="muted">Simulated recipient · {preview.recipient}</p>
      {step==='credits' && <>
        <BalanceChange credit before={preview.balance_sen} amount={preview.effect?.amount_sen} after={preview.projected_balance_sen}/>
        <Credits g={g} parts={preview.effect?.components || []}/>
        <p>Approval sends the credits to billing. The balance changes when billing confirms the posting.</p>
      </>}
      {step==='credit' && <p>Credit · <strong>{money(preview.effect?.amount_sen)}</strong>. Billing must confirm the posting before the balance changes.</p>}
      {step==='allocate' && <>
        <BalanceChange before={preview.balance_sen} amount={preview.effect?.amount_sen}
          after={preview.balance_sen!=null && preview.effect?.amount_sen!=null?preview.balance_sen-preview.effect.amount_sen:undefined}/>
        <p>Apply the verified transfer to invoice <strong>{g.bill?.invoice}</strong>.</p>
      </>}
      {step==='allocate'||step==='credits'?<details><summary>Posting instructions</summary><blockquote>{ringgit(preview.text)}</blockquote></details>:
        update?<CustomerDraft original={preview.text} text={draft??preview.text} change={setDraft} disabled={busy}/>:
        <blockquote>{ringgit(preview.text)}</blockquote>}
    </>}
    {step==='close' && <label>Outcome reason<textarea placeholder="How was the complaint resolved?" value={reason} onChange={e=>setReason(e.target.value)}/></label>}
    {error && <p role="alert">{error} <button className="subtle" onClick={()=>location.reload()}>Refresh case</button></p>}
    {busy && <p role="status">Working…</p>}
    <footer><button disabled={busy} className="secondary" onClick={close}>Cancel</button>
      {step!=='manual' && (!sample || reply) && <button className="primary" disabled={busy ||
        (update && draft!==undefined && !draft.trim()) ||
        (step==='close'?!reason.trim():step!=='review' && !reply && !proposal)}
        onClick={()=>perform(confirm)}>{cta}{update?<ArrowRight/>:<Check/>}</button>}</footer>
  </Modal>
  {record && <Source guide={g} record={record} backLabel="Back to review" close={()=>setRecord(undefined)}/>}
  </>
}
