export type ConversationTurn = {
  id: string
  turn_index: number
  speaker: string
  text: string
  timestamp: string | null
  metadata: Record<string, unknown>
}

export type ConversationSummary = {
  id: string
  external_id: string | null
  source: string
  created_at: string
  turn_count: number
}

export type ConversationDetail = ConversationSummary & {
  metadata: Record<string, unknown>
  ingested_at: string
  turns: ConversationTurn[]
}

export type ConversationPage = {
  items: ConversationSummary[]
  next_cursor: string | null
}

export type Finding = {
  id: string
  rule_id: string
  source: 'deterministic' | 'gemini'
  severity: 'low' | 'medium' | 'high' | 'critical'
  category: string
  turn_index: number | null
  evidence: Record<string, unknown> | unknown[] | null
  explanation: string | null
  confidence: number | null
}

export type EvaluationAuditSummary = {
  evaluation_id: string
  conversation_id: string
  ruleset_id: string
  ruleset_version: number
  pipeline_version: string
  deterministic_outcome: 'safe' | 'unsafe'
  final_risk_score: number
  final_risk_level: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
  finding_count: number
  evaluated_at: string
  gemini_status: 'disabled' | 'not_requested'
}

export type Evaluation = {
  evaluation_id: string
  conversation_id: string
  ruleset_id: string
  ruleset_version: number
  pipeline_version: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  risk_score: number | null
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | null
  is_safe: boolean | null
  gemini_status: 'disabled' | 'not_requested'
  error_code: string | null
  findings: Finding[]
  audit_summary: EvaluationAuditSummary | null
}

export type IngestConversation = {
  source: string
  external_id?: string
  turns: { turn_index: number; speaker: 'customer' | 'agent'; text: string }[]
}
