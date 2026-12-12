import {useEffect, useLayoutEffect, useRef, useState} from 'react'
import type {ReactNode} from 'react'
import {ArrowRight, Check, ChevronRight, PackageMinus, Truck, X} from 'lucide-react'
import {request} from './workspace'
import type {Reply, Selection} from './workspace'
import {money, ringgit, titles} from './guide'
import type {Guide} from './guide'

type Sample = 'shortage'|'transit'|'terms'|'billing'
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
  billed_boxes:'Boxes billed',unit_sen:'Price per box',accepted_boxes:'Boxes received',
  dispatched_boxes:'Boxes dispatched',received_sen:'Transfer received',amount_sen:'Amount',signed:'Signed',
  invoice:'Invoice number',reference:'Payment reference',state:'Status',currency:'Currency',order_date:'Order date',
  unshipped_boxes:'Unshipped boxes',price_sen:'Agreed price',source_id:'Record ID',line:'Invoice line',
  agreed_unit_sen:'Agreed price per box',sku:'Product code'
}
type Fields=Record<string,string>
type Original={filename:string;locator:string;row_number:number;role:string;current:boolean;body:Fields}

function csvCell(value:string) {
  const safe=/^\s*[=+@\-]/.test(value) ? "'"+value : value
  return '"'+safe.replaceAll('"','""')+'"'
}

export function RecordTable({body,filename}:{body:Fields;filename:string}) {
  const rows=Object.entries(body).filter(([key,v])=>key!=='workspace' && v!=='').map(([key,value])=>{
    const name=labels[key] || key.replace(/_sen$/,'').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())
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

export function Review({guide:g,refresh,close,edit}:{guide:Guide;edit:()=>void;refresh:()=>Promise<void>;close:()=>void}) {
  const {step,path,item,delivery,payment}=g
  const [record,setRecord]=useState<string>()
  const [reply,setReply]=useState<Reply>()
  const [proposal,setProposal]=useState<Proposal>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [reason,setReason]=useState('')
  const [key]=useState(()=>crypto.randomUUID())
  const [initial]=useState({revision:item.facts_revision,step})
  const {revision}=initial
  const update=step==='interim'||step==='final'
  const sample=step==='warehouse'||step==='terms'||step==='billing'
  async function perform(action:()=>Promise<void>) {
    setBusy(true);setError('')
    try {await action()} catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  async function load(kind:Sample) {
    const data=await request<Reply>('/demo/'+encodeURIComponent(item.id)+'/samples/'+kind)
    setReply(data)
  }
  useEffect(()=>{
    if (step==='terms' || step==='billing') {void perform(()=>load(step));return}
    if (!update && step!=='credits' && step!=='allocate' && step!=='proof') return
    const route=update?'/updates':step==='credits'?'/reconciliations':'/proposals'
    const fields=update?{kind:step}:step==='credits'?{
      issues:[delivery!.bundle_basis!.delivery,delivery!.bundle_basis!.price],line:delivery!.line
    }:{issue:(step==='allocate'?payment:delivery)!.issue}
    void perform(async()=>{
      setProposal(await request<Proposal>(path+route,{...fields,expected_revision:revision}))
    })
  },[])
  async function confirm() {
    if (reply) {
      const receipt=await request<{attachments:{status:string;reason:string}[]}>('/inbox/events',{
        sender:reply.sender, message_id:reply.message_id, thread_ref:item.id,
        text:reply.text, attachments:reply.attachments
      })
      const file=receipt.attachments[0]
      if (file?.status!=='accepted') throw Error(file?.reason || 'Check the attachment and try again.')
    } else if (step==='review') {
      await request(path+'/issues',{message:g.opening.id,expected_revision:revision,request_key:key,claims:g.claims},'PUT')
    } else if (step==='close') {
      await request(path+'/closure',{expected_revision:revision,outcome_reason:reason.trim()})
    } else if (proposal) {
      await request('/proposals/'+encodeURIComponent(proposal.id)+'/decisions',{
        version:proposal.version,digest:proposal.digest,expected_revision:proposal.preview.facts_revision,
        decision:'approve',request_key:key
      })
    } else return
    await refresh()
    close()
  }
  const preview=proposal?.preview
  const stale=revision!==item.facts_revision || initial.step!==step
  if (stale) return <Modal title="Evidence changed" close={close}>
    <p>Reopen the current action to review the latest records.</p><button className="primary" onClick={close}>Back to overview</button>
  </Modal>
  const cta=reply?'Submit reply':step==='review'?'Confirm three claims':step==='close'?'Confirm closure':
    update?'Approve and send':step==='credits'?'Approve credits':step==='allocate'?'Approve payment':'Send request'
  return <>
  <Modal title={reply?'Review '+reply.sender+' reply':g.action[1]} close={close} busy={busy}>
    {step==='review' && <>
      <p>The assistant split one message into three claims. Check the matches before you confirm.</p>
      {g.claims.map(c=><div key={c.category} className="match"><strong>{c.category}</strong> · “{c.span}”
        <p>{c.category==='delivery'?g.delivery?.signed+' signed for out of '+g.billed+' billed':
          c.category==='price'?money(g.unit)+' billed per box · Whole invoice line':
          money(Number(g.wire?.received_sen))+' transfer · Invoice-wide payment'}</p>
        {matchedRecords(g,c).map(r=><button key={r.ref} className="subtle matched-record" disabled={busy}
          onClick={()=>setRecord(r.ref)}>Matched record · {titles[r.kind]}<ChevronRight/></button>)}
      </div>)}
      <p className="muted">Confirming the matches starts the investigation. No money moves.</p>
      <button className="subtle" onClick={edit}>Edit matches</button>
    </>}
    {step==='warehouse' && !reply && <>
      <p>Simulate a warehouse response. You can review the evidence before adding it to this case.</p>
      <button className="choice" disabled={busy} onClick={()=>perform(()=>load('shortage'))}><PackageMinus/>
        <span><b>Ten boxes never shipped</b><small>Investigate a shortage and the agreed price.</small></span><ChevronRight/></button>
      <button className="choice" disabled={busy} onClick={()=>perform(()=>load('transit'))}><Truck/>
        <span><b>All 50 boxes left the depot</b><small>Investigate the missing proof of delivery.</small></span><ChevronRight/></button>
    </>}
    {reply && <>
      <blockquote>{reply.text}</blockquote>
      {reply.attachments.map(file=><RecordTable key={file.filename} filename={file.filename} body={reply.preview}/>)}
      {step==='warehouse' && <button className="subtle" disabled={busy} onClick={()=>setReply(undefined)}>Choose another reply</button>}
    </>}
    {preview && <>
      <p className="muted">Simulated recipient · {preview.recipient}</p>
      {step==='credits' && <>
        {preview.effect?.components?.map(c=><div key={c.reason} className="pair">
          <span>{c.quantity_boxes} {c.reason==='shortage'?'unshipped boxes':'boxes at the corrected price'}</span><b>{money(c.amount_sen)}</b></div>)}
        <div className="pair"><strong>Total credit</strong><b>{money(preview.effect?.amount_sen)}</b></div>
        <p>Approval sends the correction to billing. After confirmation the balance will change from {money(preview.balance_sen)} to {money(preview.projected_balance_sen)}.</p>
      </>}
      {step==='allocate' && <p>Apply {money(preview.effect?.amount_sen)} from the rechecked bank transfer to {g.bill?.invoice}. The current balance is {money(preview.balance_sen)}.</p>}
      {step==='allocate'||step==='credits'?<details><summary>Posting instructions</summary><blockquote>{ringgit(preview.text)}</blockquote></details>:
        <blockquote>{preview.text}</blockquote>}
    </>}
    {step==='close' && <label>Outcome reason<textarea placeholder="How was the complaint resolved?" value={reason} onChange={e=>setReason(e.target.value)}/></label>}
    {error && <p role="alert">{error} <button className="subtle" onClick={()=>location.reload()}>Refresh case</button></p>}
    {busy && <p role="status">Working…</p>}
    <footer><button disabled={busy} className="secondary" onClick={close}>Cancel</button>
      {(!sample || reply) && <button className="primary" disabled={busy ||
        (step==='close'?!reason.trim():step!=='review' && !reply && !proposal)}
        onClick={()=>perform(confirm)}>{cta}{update?<ArrowRight/>:<Check/>}</button>}</footer>
  </Modal>
  {record && <Source guide={g} record={record} backLabel="Back to review" close={()=>setRecord(undefined)}/>}
  </>
}
