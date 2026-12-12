import {useState} from 'react'
import type {FormEvent} from 'react'
import {request} from './workspace'
import type {Case, ExportFile, Reply} from './workspace'

export function Intake({caseId, issues, adapters, refresh, demoCase, messages}: {
  messages: Case['messages']
  caseId: string; issues:Case['issues']; adapters: Record<string,string>; refresh: () => Promise<void>;
  demoCase?: 'compound'|'checkpoint'
}) {
  const [mode, setMode] = useState('reply')
  const [sender, setSender] = useState('customer')
  const [message, setMessage] = useState('')
  const [messageId, setMessageId] = useState<string>(() => crypto.randomUUID())
  const [adapter, setAdapter] = useState('receipt')
  const [file, setFile] = useState<ExportFile>()
  const [key, setKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [challenge,setChallenge] = useState('')
  const settled = issues.filter(i=>i.state==='Resolved')
  async function sample(kind?:string) {
    setBusy(true)
    try {
      const id = encodeURIComponent(caseId)
      const reply = await request<Reply>(kind?'/demo/'+id+'/samples/'+kind:'/cases/'+id+'/demo-reply')
      setSender(reply.sender); setMessage(reply.text); setMessageId(reply.message_id)
      setFile(reply.attachments[0]); setAdapter(reply.attachments[0].adapter); setKey(key+1)
      setNotice('')
    } catch (e) {setNotice(String(e))} finally {setBusy(false)}
  }
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      let acknowledgment = ''
      if (mode !== 'import') {
        const receipt = await request<{case_id:string;receipt_id:string;attachments: {status:string}[]}>('/inbox/events', {
          thread_ref:mode==='reply'?caseId:undefined, message_id:messageId, sender, text:message,
          attachments:file ? [{...file,adapter}] : [],
          challenged_issues:mode==='reply' && sender==='customer' && settled.some(i=>i.id===challenge) ? [challenge] : []
        })
        if(mode==='new') {
          location.assign('/?case='+encodeURIComponent(receipt.case_id))
          return
        }
        acknowledgment = messages.some(m=>m.id===receipt.receipt_id)
          ? 'Already received. No records were counted twice.'
          : 'Reply received.' + (receipt.attachments.length ? ' Attachment '+receipt.attachments[0].status+'.' : '')
        setMessage(''); setMessageId(crypto.randomUUID()); setChallenge('')
      } else if (file) {
        const receipt = await request<{accepted_rows:number}>('/imports', {...file,adapter,case_id:caseId})
        acknowledgment = 'Imported '+receipt.accepted_rows+' row(s).'
      }
      setFile(undefined); setKey(key+1)
      await refresh()
      setNotice(acknowledgment)
    } catch (e) {setNotice(String(e))} finally {setBusy(false)}
  }
  return <section id="intake"><h2>Intake</h2><form onSubmit={submit}><fieldset disabled={busy}>
    <label>Operation<select value={mode} onChange={e=>{
      setMode(e.target.value); setNotice(''); setChallenge('')
      setMessageId(crypto.randomUUID()); setSender('customer'); setMessage('')
      setFile(undefined); setKey(key+1); setAdapter('receipt')
    }}>
      <option value="reply">Simulate a reply</option><option value="new">Open a complaint for this account</option>
      <option value="import">Import an independent export</option>
    </select></label>
    {mode !== 'import' && <>
      {mode==='reply' && caseId === 'D01' && <button type="button" onClick={()=>sample()}>Load D01 receiving reply</button>}
      {mode==='reply' && demoCase && <fieldset><legend>Load a synthetic reply for review</legend>
        {demoCase==='compound' && <>
          <button type="button" onClick={()=>sample('shortage')}>Warehouse confirms shortage</button>{' '}
          <button type="button" onClick={()=>sample('transit')}>Warehouse confirms dispatch only</button>{' '}
          <button type="button" onClick={()=>sample('terms')}>Load accepted sales terms</button>{' '}
        </>}
        <button type="button" onClick={()=>sample('billing')}>Load billing completion</button>
      </fieldset>}
      <label>Synthetic sender<select value={sender} onChange={e=>setSender(e.target.value)}>
        {['customer',...new Set(Object.values(adapters)),'carrier','delivery investigator','unknown'].map(s=><option key={s}>{s}</option>)}
      </select></label>
      <label>Original message<textarea required value={message} onChange={e=>setMessage(e.target.value)}/></label>
      {mode==='reply' && sender==='customer' && settled.length>0 && <label>Disputed outcome, if identified
        <select value={challenge} onChange={e=>setChallenge(e.target.value)}><option value="">Use message wording</option>
          {settled.map(i=><option key={i.id} value={i.id}>{[i.category,i.invoice,i.line,i.coverage].filter(Boolean).join(' · ')}</option>)}
        </select></label>}
    </>}
    <label>Registered adapter<select value={adapter} onChange={e=>setAdapter(e.target.value)}>
      {Object.keys(adapters).map(k=><option key={k}>{k}</option>)}
    </select></label>
    <label>{mode !== 'import' ? 'Optional CSV attachment' : 'CSV export'}<input key={key} type="file"
      accept=".csv,text/csv" onChange={async e=>{
        const chosen=e.target.files?.[0]
        if (!chosen) {setFile(undefined); return}
        setBusy(true)
        try {setFile({filename:chosen.name,content:await chosen.text(),adapter})}
        catch {setFile(undefined); setNotice('Could not read this file.')}
        finally {setBusy(false)}
      }}/></label>
    {file && <div><p>{file.filename} <button type="button" onClick={()=>{setFile(undefined); setKey(key+1)}}>Remove file</button></p>
      <details><summary>Preview CSV</summary><pre>{file.content}</pre></details></div>}
    <button disabled={mode==='import' && !file}>{mode==='new'?'Open complaint':mode==='reply'?'Submit reply':'Import CSV'}</button>
  </fieldset></form><p role="status">{notice}</p></section>
}
