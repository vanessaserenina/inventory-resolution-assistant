import {useState} from 'react'
import type {ReactNode} from 'react'
import {request} from './workspace'
import type {Case, UpdateText} from './workspace'

type Proposal = {id:string;version:number;digest:string;preview:UpdateText}
type Editable = {version:number;digest:string;preview:{facts_revision:number;text:string}}

export async function saveDraft<T extends Editable>(path:string, current:T, text:string):Promise<T> {
  if(text===current.preview.text)return current
  return request<T>(path+'/updates',{version:current.version,digest:current.digest,
    expected_revision:current.preview.facts_revision,text},'PATCH')
}

export function CustomerDraft({original,text,change,disabled}:{
  original:string;text:string;change:(value:string)=>void;disabled:boolean
}) {
  return <div className="customer-draft">
    <label>Customer message
      <textarea rows={9} maxLength={8000} disabled={disabled} value={text} onChange={e=>change(e.target.value)}/>
    </label>
    {text!==original && <button type="button" className="subtle" disabled={disabled}
      onClick={()=>change(original)}>Restore generated message</button>}
    <details><summary>Check generated facts</summary><blockquote>{original}</blockquote></details>
  </div>
}

type Props = {item:Case;refresh:()=>Promise<void>;sourceLink:(ref:string,label:string)=>ReactNode}

export function Communication({item,refresh,sourceLink}:Props) {
  const [proposal,setProposal] = useState<Proposal>()
  const [draft,setDraft]=useState<string>()
  const [reason,setReason] = useState('')
  const [busy,setBusy] = useState(false)
  const [notice,setNotice] = useState('')
  const [key,setKey] = useState('')
  const path = '/cases/'+encodeURIComponent(item.id)
  const current = proposal?.preview.facts_revision === item.facts_revision && item.state==='Open' ? proposal : undefined
  async function perform(action:()=>Promise<void>) {
    setBusy(true)
    setNotice('')
    try {await action(); await refresh()} catch(e) {setNotice(String(e)); await refresh()}
    finally {setBusy(false)}
  }
  async function preview(kind:'interim'|'final') {
    setDraft(undefined)
    setProposal(await request<Proposal>(path+'/updates',{kind,expected_revision:item.facts_revision}))
    setKey(crypto.randomUUID())
  }
  async function decide(action:'edit'|'approve'|'reject') {
    if (!current) return
    const url='/proposals/'+encodeURIComponent(current.id)
    const version=action==='approve' && draft!==undefined ? await saveDraft(path,current,draft) : current
    if(version!==current)setProposal(version)
    const token = {version:version.version,digest:version.digest,expected_revision:version.preview.facts_revision}
    if (action==='edit') {
      setProposal(await request<Proposal>(url,{...token,wording:current.preview.wording==='standard'?'courteous':'standard'},'PATCH'))
      setKey(crypto.randomUUID())
    } else {
      await request(url+'/decisions',{...token,request_key:key,decision:action})
      setProposal(undefined)
      setNotice(action==='approve'?'Customer update sent to simulated inbox.':'Preview rejected.')
    }
  }
  return <section><h2>Customer communication</h2>
    <p>Complaint status · {item.state}</p>
    {item.state==='Open' && <fieldset disabled={busy}><legend>Prepare a customer update</legend>
      <button onClick={()=>perform(()=>preview('interim'))}>Preview interim update</button>{' '}
      <button className={item.records && !item.final_blocker?'primary':undefined} disabled={!!item.final_blocker} onClick={()=>perform(()=>preview('final'))}>Preview final update</button>
      {item.final_blocker && <p>{item.final_blocker}</p>}
    </fieldset>}
    {current && <fieldset disabled={busy}><legend>Review {current.preview.kind} update · version {current.version}</legend>
      <p>Simulated recipient · {current.preview.recipient} · {item.account}</p>
      {item.records ? <CustomerDraft original={current.preview.text} text={draft??current.preview.text} change={setDraft} disabled={busy}/>
        : <blockquote className="original">{current.preview.text}</blockquote>}
      <details><summary>Supporting records</summary>{current.preview.sources.map(r=>sourceLink(r,'Inspect '+r+' '))}</details>
      {!item.records && <button onClick={()=>perform(()=>decide('edit'))}>{current.preview.wording==='standard'?'Add courteous opening':'Use standard opening'}</button>}{' '}
      <button disabled={draft!==undefined && !draft.trim()} className={item.records?'primary':undefined} onClick={()=>perform(()=>decide('approve'))}>Approve and send</button>{' '}
      <button onClick={()=>perform(()=>decide('reject'))}>Reject update</button>
    </fieldset>}
    {item.updates.map(u=><article key={u.version}>
      <h3>{u.historical?'Historical':'Sent'} {u.preview.kind} update · version {u.version}</h3>
      <blockquote className="original">{u.preview.text}</blockquote>
      <p>{u.receipt.actor} · Send receipt {u.receipt.id} · Facts revision {u.preview.facts_revision}</p>
    </article>)}
    {(item.records ? item.state==='Ready to close' : item.state!=='Closed') && <fieldset disabled={busy || item.state!=='Ready to close'}>
      <legend>Closure</legend><label>Outcome reason <input value={reason} onChange={e=>setReason(e.target.value)} /></label>{' '}
      <button disabled={!reason.trim()} onClick={()=>perform(async ()=>{
        await request(path+'/closure',{expected_revision:item.facts_revision,outcome_reason:reason})
        setReason('')
      })}>Close complaint</button>
    </fieldset>}
    {notice && <p role="status">{notice}</p>}
  </section>
}
