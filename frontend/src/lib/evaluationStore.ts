import type { Evaluation } from './api/types'

const STORAGE_KEY = 'voiceguard.evaluation-by-conversation.v1'

export function readEvaluationIds(): Record<string, string> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, string> : {}
  } catch {
    return {}
  }
}

export function rememberEvaluation(evaluation: Evaluation): Record<string, string> {
  const ids = { ...readEvaluationIds(), [evaluation.conversation_id]: evaluation.evaluation_id }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(ids))
  } catch {
    // Evaluation still works if browser storage is unavailable.
  }
  return ids
}
