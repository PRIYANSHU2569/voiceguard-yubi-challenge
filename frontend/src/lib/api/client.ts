import type { ConversationDetail, ConversationPage, Evaluation, IngestConversation } from './types'

const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim()
export const API_BASE_URL = (configuredBase || 'http://localhost:8000').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...init?.headers },
    })
  } catch {
    throw new ApiError('Could not reach the VoiceGuard API. Check that the backend is running and the API URL is correct.', 0)
  }

  if (!response.ok) {
    let message = response.status === 404
      ? 'The requested record was not found.'
      : response.status === 409
        ? 'This request conflicts with existing data.'
        : response.status === 422
          ? 'Some submitted fields are invalid. Review the form and try again.'
          : response.status >= 500
            ? 'The server could not complete this request. Please try again.'
            : `Request failed (${response.status}).`
    let code: string | undefined
    try {
      const payload = await response.json() as { error?: { message?: string; code?: string } }
      if (payload.error?.message) message = payload.error.message
      code = payload.error?.code
    } catch {
      // Keep the safe status-based message when the response isn't the API error shape.
    }
    throw new ApiError(message, response.status, code)
  }
  return response.json() as Promise<T>
}

export const api = {
  listConversations: (params: { limit?: number; cursor?: string | null } = {}) => {
    const search = new URLSearchParams()
    search.set('limit', String(params.limit ?? 20))
    if (params.cursor) search.set('cursor', params.cursor)
    return request<ConversationPage>(`/api/v1/conversations?${search.toString()}`)
  },
  getConversation: (id: string) => request<ConversationDetail>(`/api/v1/conversations/${encodeURIComponent(id)}`),
  createConversation: (body: IngestConversation, idempotencyKey: string) => request<ConversationDetail>('/api/v1/conversations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify(body),
  }),
  evaluateConversation: (conversationId: string) => request<Evaluation>(`/api/v1/conversations/${encodeURIComponent(conversationId)}/evaluations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: 'null',
  }),
  getEvaluation: (id: string) => request<Evaluation>(`/api/v1/evaluations/${encodeURIComponent(id)}`),
}
