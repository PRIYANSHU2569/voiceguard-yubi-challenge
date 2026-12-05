# Final Submission Screenshot Checklist

Capture the screenshots from the running local demo with synthetic conversation text only. Keep the browser at a readable desktop size, avoid showing terminals with environment variables, and do not include real customer or credential data.

## Recommended screenshots

- [ ] **Dashboard overview** — show navigation, recent conversations, and the notice that system-wide totals are unavailable. Make clear which metrics are browser-tracked.
- [ ] **Conversation creation form** — source, optional external ID, customer/agent speaker controls, and multiple turns. Use synthetic content.
- [ ] **Safe conversation detail** — show all four ordered turns and source/ID without truncation.
- [ ] **Safe evaluation result** — show LOW risk, safe status, no findings, pipeline/ruleset provenance, audit summary, and Gemini disabled if visible.
- [ ] **Financial guarantee result** — show HIGH risk and unsafe status, `FINANCIAL_GUARANTEE_001`, severity/category, affected turn, explanation, evidence, and audit information.
- [ ] **Critical missing escalation result** — show CRITICAL and unsafe status with `MISSING_ESCALATION_001` prominently visible.
- [ ] **Conversation list** — show the safe and unsafe synthetic records, their sources, turn counts, and statuses where available.
- [ ] **API documentation (optional)** — show the running FastAPI OpenAPI page and only implemented routes. Do not imply planned routes are available.
- [ ] **Verification evidence (optional)** — capture test/build/smoke output only if it contains no secrets, local private paths that should be hidden, or user data.

## Capture checks

- [ ] Risk label and safe/unsafe wording are legible.
- [ ] The unsafe views clearly show unsafe; never capture a failed evaluation as safe.
- [ ] No environment file, API credential, browser local storage, or real PII is visible.
- [ ] Avoid showing unavailable global metrics as numeric zero; preserve their unavailable label.
- [ ] Crop out unrelated windows and desktop notifications.
- [ ] Use consistent browser zoom and window dimensions across screenshots.

## Suggested filenames

`01-dashboard.png`, `02-new-conversation.png`, `03-safe-transcript.png`, `04-safe-evaluation.png`, `05-financial-guarantee.png`, `06-critical-escalation.png`, `07-conversation-list.png`, and optional `08-api-docs.png`.
