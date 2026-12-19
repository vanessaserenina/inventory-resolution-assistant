import {ringgit} from './guide'

export function actorLabel(actor:string) {
  return actor==='Demo AR clerk'?'AR clerk':actor
}

export type Line = {invoice: string; line: string}
export type Candidate = Line & {sku: string; order: string; selected: boolean; coverage:string[]}
export type Category = 'delivery'|'price'|'payment'
export type Selection = {category:Category; span:string; invoice:string|null; line:string|null; coverage:string|null; reference:string|null}
type Route = {claim_message?:string;operation:string; claims:{category:Category; span:string; handle:string|null}[]; additional:string[]; answer_span:string|null;
  inspection?:Partial<Record<Category,DeliveryFinding>> & {receipt_lookup?:boolean;reply_category?:Category;decision_owner?:string;refs:string[];findings:Finding[];needs_scope:boolean}}
type Listing = {unknown?:string[];truncated:boolean;total:number;date:string;window_days:number;candidates:{handle:string;reasons:string[];days:number}[]}
export type Attempt = {id:string;message:string;operation:string;status:string;facts_revision:number;variant:string;
  shortlist:Listing|null;result:Route|null;trace:Record<string,unknown>|null;error:string|null}
export type Evidence = {
  ref: string; kind: string; role: string; status: string; reason: string; candidates: Line[]
}
type Finding = Line & {label: string; boxes: number | null; refs: string[]; event?: string}
type Message = {
  id: string; message_id: string; sender: string; body: string; thread_ref: string; request_ref?: string
  attachments: {position: number; filename: string; status: string; reason: string}[]
}
type Part = {reason:string;quantity_boxes:number;amount_sen:number;component_id:string}
export type Case = {
  clarification?:{title:string;question:string}
  ai_remaining?:number
  records?: GuideRecord[]
  replies?:string[]
  ledger?:{credit_sen:number;applied_sen:number;balance_sen:number}|null
  final_blocker:string|null
  updates:{version:number;historical:boolean;preview:UpdateText;receipt:{id:string;actor:string}}[]
  pending_rechecks:{issue:string;target_revision:number;balance_sen:number|null;reminders:string}[]
  delivery_findings: DeliveryFinding[]
  price_findings: DeliveryFinding[]
  payment_findings: DeliveryFinding[]
  decisions: {id:string; proposal:string; issue:string; decision:string; version:number;
             preview:{recipient:string;text:string;action:string;invoice:string;line?:string;facts_revision:number;
               effect:{amount_sen?:number;component?:Part;components?:Part[]}}}[]
  runs:Attempt[]
  issues:(Omit<Selection,'reference'|'span'> & {id:string;owner:string;state:string;provisional:boolean})[]
  claims:{message:string;position:number;span:string;issue:string;reference:string|null}[]
  id: string; state: string; owner: string; account: string; facts_revision: number
  candidate_lines: Candidate[]; sources: Evidence[]; available_records: Pick<Evidence,'ref'|'kind'|'reason'|'candidates'>[]
  messages: Message[]; findings: Finding[]; signed_totals: (Line & {boxes: number; refs: string[]})[]
  history: {seq: number; kind: string; actor: string; facts_revision: number; details: {findings?: Finding[];outcome_reason?:string;id?:string;proposal?:string}}[]
}
export type UpdateText = {kind:'interim'|'clarification'|'final';wording:string;recipient:string;text:string;sources:string[];facts_revision:number}
export type DeliveryFinding = {
  effect?:{amount_sen?:number}
  bundle_basis?:{delivery:string;price:string}
  category?:'price'|'payment'; balance_sen?:number|null; reminders?:string; outcome?:string
  available_sen?:number; transfers?:Record<string,{available_sen:number;supported:boolean}>
  candidates?:Record<string,string>; projected_line_sen?:number; posted_line_sen?:number
  basis?:{amount_sen?:number;invoice_source?:string;agreement_source?:string;quantity_boxes?:number;billed_unit_sen?:number;agreed_unit_sen?:number;adjustment_sen?:number}
  issue:string; seq:number; facts_revision:number; invoice:string|null; line:string|null; scope:string|null
  billed:number|null; signed?:number; final_unshipped?:number; unverified?:number|null; sources:string[]
  action:'allocate'|'request'|'credit'|'reconcile'|'replacement'|'explanation'|'review_outcome'|null; state:string; owner:string; reason:string
  request?:string; remedy?:string; approved_effect?:Record<string,unknown>;original_receipt?:{id?:string;source?:string}
  completion?:{id:string; source:string; posted_sen:number; quantity_boxes:number}
}
export type ExportFile = {adapter: string; filename: string; content: string}
export type Reply = {kind:string;digest:string;message_id: string; thread_ref: string; sender: string; text: string; attachments: ExportFile[]; preview:Record<string,string>}
export type Starter = {invoice:string;focus:string;message:string;billed:number;signed:number;unit_sen:number;transfer_sen:number|null}
export type Demo = {catalogue:Starter[];checkpoint:string; opening:string; message_id:string; router:string; remaining?:number; active?:string; cases?:string[]}
export type GuideRecord = Pick<Evidence,'ref'|'kind'|'role'> & {
  invoice?:string;line?:string;reference?:string;remittance?:string;unit_sen?:string;
  amount_sen?:string;received_sen?:string;billed_boxes?:string
}
export async function request<T>(url: string, body?: unknown, method='POST'): Promise<T> {
  const response = await fetch(url, body === undefined ? {} : {
    method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  })
  if(response.status===401)throw Error('Session expired. Reload to start a fresh visit.')
  const data = await response.json().catch(()=>{throw Error('Connection interrupted. Refresh the case before retrying.')})
  if (!response.ok) throw Error(ringgit(typeof data.detail === 'string' ? data.detail : data.reason || 'Request failed.'))
  return data as T
}

export function retryAnalysis(item:Case, attempt:Attempt) {
  return request('/cases/'+encodeURIComponent(item.id)+'/runs',{
    message:attempt.message, expected_revision:item.facts_revision, previous_run:attempt.id
  })
}
