import type {Case, Demo, Selection} from './workspace'

export function money(sen?: number | null) {
  return sen == null || !Number.isFinite(sen) ? '—' : 'RM' + (sen / 100).toLocaleString('en-MY', {
    minimumFractionDigits: sen % 100 ? 2 : 0, maximumFractionDigits: 2
  })
}

// Format generated instructions for display without changing the signed proposal.
export function ringgit(text:string) {
  return text.replace(/\bboxes\b/gi,'units').replace(/\bbox\b/gi,'unit')
    .replace(/\((\d+) − (\d+)\) sen\b/g,(_,billed,agreed)=>'('+money(Number(billed))+' − '+money(Number(agreed))+')')
    .replace(/\b(\d+) and (?=\d+ sen\b)/g,(_,amount)=>money(Number(amount))+' and ')
    .replace(/\b(\d+)[ -]sen\b/g,(_,amount)=>money(Number(amount)))
}

export const titles: Record<string,string> = {
  receipt:'Signed receipt', dispatch:'Dispatch record', invoice:'Original invoice',
  transfer:'Bank transfer', remittance:'Payment advice', agreement:'Accepted sales terms',
  fulfillment:'Warehouse confirmation', billing_completion:'Billing confirmation'
}

export const steps = {
  loading: [0, 'Reading the complaint', 'The assistant is checking the invoice and matching records.', 'Checking records'],
  clarification: [0, 'Review the follow-up', 'Check the question before sending it to the customer.', 'Review draft'],
  awaiting: [0, 'Waiting for the customer', 'Add the reply below to continue this investigation.', 'View messages'],
  review: [0, 'Review the agent’s matches', 'Check each claim against the matched records before confirming.', 'Review claims'],
  warehouse: [1, 'What did the warehouse confirm?', 'Choose a reply to find out what happened to the missing units.', 'Choose reply'],
  proof: [1, 'Request proof of delivery', 'Dispatch does not prove receipt. Ask the delivery investigator for carrier evidence.', 'Review request'],
  interim: [3, 'Keep the customer informed', 'The delivery investigator owns the open request. Explain what is still missing.', 'Review update'],
  waiting: [3, 'Waiting for carrier evidence', 'Your interim update was sent. Leave this case open and try a separate saved example with a confirmed shortage.', 'Open saved example'],
  terms: [1, 'Check the agreed price', 'Compare the accepted sales agreement with the billed rate and quantity.', 'Review sales terms'],
  finance: [1, 'Check the finance search', 'Check the search result before requesting further payment details.', 'Review finance reply'],
  credit: [2, 'Review the credit', 'Check the amount and coverage before sending the correction to billing.', 'Review credit'],
  explain: [2, 'Review the evidence', 'Compare the original complaint with the records before accepting this explanation.', 'Review explanation'],
  credits: [2, 'Review both credits', 'The assistant calculated separate credits for the unshipped units and the retained units.', 'Review credits'],
  billing: [2, 'Confirm the credit with billing', 'The credits are approved. The balance will change when billing confirms the posting.', 'Review billing reply'],
  recheck: [2, 'Rechecking the payment', 'The assistant is checking the transfer against the updated balance.', 'Checking records'],
  allocate: [2, 'Apply the matched transfer', 'Compare the verified transfer with the current balance before posting.', 'Review payment'],
  final: [3, 'Send the customer a summary', 'Check the findings and any posted amounts before sending.', 'Review final update'],
  close: [3, 'Ready to close', 'The final update was sent. Record the outcome to close this complaint.', 'Close complaint'],
  closed: [4, 'Complaint closed', 'The customer has been updated. You can still inspect all records and decisions.', 'View activity'],
  manual: [0, 'Check the invoice and claims', 'Review the customer’s words and select the invoice and any affected lines.', 'Review matches']
} as const
export type Step = keyof typeof steps

// Confirm the scope of an investigation only. An unmatched payment enquiry
// has no reference and cannot authorise an allocation.
export function guide(item:Case, demo:Demo) {
  const checkpoint = item.id===demo.checkpoint
  const opening = item.messages[0]
  const latestCustomer=item.messages.filter(m=>m.sender==='customer').at(-1) ?? opening
  const run = item.runs.filter(r=>r.operation==='interpret' && r.message===latestCustomer.id).at(-1)
  const route = run?.facts_revision===item.facts_revision && run.status==='completed' ? run.result : null
  const claimId=item.issues.length ? item.claims[0]?.message : route?.claim_message
  const reviewMessage=item.messages.find(m=>m.id===claimId) ?? latestCustomer
  const sentQuestion=item.updates.find(u=>u.preview.kind==='clarification' && !u.historical)
  const clarify=sentQuestion?'awaiting':item.clarification?'clarification':'manual'
  const records = item.records || []
  function single(kind:string) {
    const matches = records.filter(r=>r.kind===kind)
    return matches.length===1 ? matches[0] : undefined
  }
  const bill=single('invoice'), wire=single('transfer'), advice=single('remittance')
  const invoice=bill?.invoice, line=bill?.line
  const current = item.issues.length?undefined:route?.inspection
  const delivery=item.delivery_findings.filter(f=>item.issues.some(i=>i.id===f.issue)).at(-1) ?? current?.delivery
  const price=item.price_findings.filter(f=>item.issues.some(i=>i.id===f.issue)).at(-1) ?? current?.price
  const payment=item.payment_findings.filter(f=>item.issues.some(i=>i.id===f.issue)).at(-1) ?? current?.payment
  const pending=item.pending_rechecks.find(q=>q.issue===payment?.issue)
  const unit=bill ? Number(bill.unit_sen) : undefined
  const billed=delivery?.billed ?? (bill ? Number(bill.billed_boxes) : undefined)
  const original=unit!=null && billed!=null ? unit*billed : undefined
  const balance=pending ? pending.balance_sen : item.ledger?.balance_sen ?? payment?.balance_sen
  const claims:Selection[]=[]
  const verifiedTransfer=wire?.invoice===invoice && advice?.invoice===invoice && wire?.reference &&
    advice?.reference===wire.reference && advice.remittance===wire.remittance &&
    advice.amount_sen===wire.received_sen && payment?.available_sen===Number(wire.received_sen) &&
    payment.available_sen>0 && Object.values(payment.transfers || {}).filter(t=>t.supported).length===1
  const missingTransfer=payment?.action==='request' && payment?.owner==='finance' &&
    !!payment.transfers && !Object.keys(payment.transfers).length &&
    !records.some(r=>r.kind==='transfer'||r.kind==='remittance')
  const inspected=route?.claims.length===1 && route.operation==='inspect_'+route.claims[0].category
  if (invoice && line && route && (route.operation==='propose_issues'||inspected) && route.claims.length &&
      !run?.shortlist?.unknown?.length &&
      route.claims.every(({category,span,handle})=>{
        const finding=current?.[category]
        return handle===invoice && reviewMessage.body.includes(span) && finding?.invoice===invoice &&
          (category==='payment' ? verifiedTransfer || missingTransfer :
            finding.line===line && finding.scope==='Whole line')
      })) {
    for (const {category,span} of route.claims) {
      const transfer=category==='payment'
      claims.push({category,span,invoice,line:transfer?null:line,coverage:transfer?null:'Whole line',
        reference:transfer?wire?.reference??null:null})
    }
  }
  const walkthrough = claims.length>0 || checkpoint || item.issues.length>0
  const replies=item.replies || []
  const singleCredit=[delivery,price].find(f=>f?.action==='credit')
  const explanation=[delivery,price,payment].find(f=>f?.action==='explanation')
  function next():Step {
    if (item.state==='Closed') return 'closed'
    if (item.state==='Ready to close') return 'close'
    if (item.pending_rechecks.length) return 'recheck'
    if (!item.issues.length) {
      if (run?.status==='queued' || run?.status==='running') return 'loading'
      return claims.length ? 'review' : clarify
    }
    if (!item.final_blocker) return 'final'
    if (replies.includes('billing')) return 'billing'
    if (replies.includes('shortage') || replies.includes('transit')) return 'warehouse'
    if (delivery?.owner!=='delivery investigator' && replies.includes('terms')) return 'terms'
    if (replies.includes('finance')) return 'finance'
    if (!invoice || item.issues.some(i=>i.invoice!==invoice || i.provisional) ||
        new Set(item.issues.map(i=>i.category)).size!==item.issues.length) return clarify
    if (delivery?.action==='reconcile' && delivery.bundle_basis) return 'credits'
    if (singleCredit) return 'credit'
    if (explanation) return 'explain'
    if (payment?.action==='allocate') return 'allocate'
    if (delivery?.owner==='delivery investigator') {
      if (delivery.request) {
        // A later revision can mark the send historical. Match it to this
        // outstanding request instead of prompting the clerk to send it twice.
        const request=item.history.find(h=>h.kind==='proposal_decided' && h.details.proposal===delivery.request)
        const sent=item.updates.some(u=>u.preview.kind==='interim' && (!u.historical ||
          (request && item.history.some(h=>h.kind==='update_sent' && h.details.id===u.receipt.id && h.seq>request.seq))))
        return sent ? 'waiting' : 'interim'
      }
      if (delivery.action==='request') return 'proof'
    }
    return clarify
  }
  const step=next()
  const linked = [...new Set(item.issues.map(i=>i.invoice).filter(Boolean))]
  const number = linked.length===1 ? linked[0] : linked.length ? null : invoice
  const invoiceLabel = number ? 'Invoice number '+number : linked.length ? 'Multiple invoices' : 'Invoice to confirm'
  const autoReply=!(replies.includes('transit') && replies.includes('shortage'))
  const action = step==='warehouse' && autoReply
    ? [1, 'Check the warehouse reply', 'Compare the dispatch and signed receipt before adding the reply.', 'Review warehouse reply'] as const
    : step==='waiting' && demo.router==='openai'
    ? [3, 'Waiting for carrier evidence', 'The customer has been updated. This case stays open while the delivery investigator checks the shipment.', 'My cases'] as const
    : step==='clarification' && item.clarification
    ? [0, item.clarification.title, 'The agent drafted a question. Review it before sending, or add the customer’s reply below.', 'Review draft'] as const
    : step==='manual' && run?.shortlist?.unknown?.length && !item.issues.length
    ? [0,'Invoice not found','No record matches '+run.shortlist.unknown.join(', ')+'. Check the number with the customer and add a correction in Messages.', 'Review matches'] as const
    : step==='manual' && !item.issues.length && run?.result?.operation==='clarify_link'
    ? [0,'Clarify the invoice or claim','Ask for the invoice number and disputed details. Add the customer’s answer in Messages or review possible matches.', 'Review matches'] as const
    : step==='manual' && item.issues.length
    ? [2, 'Review the investigation', 'Check each finding and decide what to request or approve. You can also prepare a customer update.', 'Review findings'] as const
    : steps[step]
  return {reviewMessage,latestCustomer,sentQuestion,missingTransfer,singleCredit,explanation,autoReply,item,opening,walkthrough,invoiceLabel,action,checkpoint,run,records,bill,wire,delivery,price,payment,balance,unit,billed,original,claims,
    step, path:'/cases/'+encodeURIComponent(item.id),
    tools:'/?tools=1&case='+encodeURIComponent(item.id), saved:'/?case='+encodeURIComponent(demo.checkpoint)}
}
export type Guide = ReturnType<typeof guide>
