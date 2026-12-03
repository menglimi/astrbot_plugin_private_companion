# DSH task bridge (experimental)

The optional DSH integration connects to the DSH Desktop loopback Bridge. It does not launch DSH, modify its settings, or change permissions. It is disabled by default and only polls explicitly bound sessions.

## Requirements and setup

- Run DSH Desktop with its local Bridge enabled and compatible with Bridge protocol 1.x.
- Run AstrBot and DSH on the same Windows account / host so the plugin can read the current account's `.agents-anywhere/dsh-bridge/endpoint.json` file.
- In the companion plugin configuration, set `dsh_tasks.enabled` to `true` and explicitly populate `dsh_tasks.owner_ids` with the trusted owner's QQ ID(s). The default owner list is empty. Optionally set `endpoint_path` to the endpoint JSON path. Never paste a Bridge token into plugin configuration or chat.
- Save and reload the plugin. The owner must already be a claimed private companion route on the OneBot account.

The plugin connects only to a numeric loopback endpoint, authenticates using the local endpoint file, and checks bridge capabilities. A read-only bridge permits listing/progress inspection but rejects controls. The integration never starts sessions or emits an unsolicited DSH prompt.

## Owner commands

The following literal private-owner commands run directly in the plugin, without the chat model, its debounce wait, or background memory inference:

```text
DSH 列表
列出DSH任务
DSH 帮助
DSH 绑定 TASK_ID
DSH 解绑 TASK_ID
```

Natural progress questions and controls still use the companion's model tools. Default progress reads at most two completed assistant replies (1,000 characters each) plus ten compact status records. A separate tool-free model compresses that bounded evidence into a short summary; the chat persona should answer in about 100–200 Chinese characters. Identical evidence reuses the cached summary. If the owner explicitly asks for more detail in the current message, `detail=true` reads at most ten completed replies, at most 12,000 characters in total, without querying state or notices. The summary remains bounded; this is not an unlimited history export. Reasoning, raw tool payloads, and attachments are excluded.

`dsh_tasks.summary_provider_id` selects an already configured AstrBot text provider; empty follows the companion's general model. Summary calls use empty history, no tools, bounded output and a 45-second deadline. Completion/notification judgments reuse the plugin's existing global Laya decision configuration, backend, transport and timeout through two dedicated choice questions; there is no separate chat-provider judge. If Laya is disabled/unavailable, notification falls back to completion unknown. The DSH questions do not change the ordinary reply/intervention decision contract or grant task controls.

Dynamic previously delivered reports are appended to the current prompt suffix, rather than the system prompt. Fresh report evidence and tool-return summaries likewise stay after the stable conversation prefix. This preserves the opportunity for provider prefix caching; actual cache hits remain provider-dependent. The evidence-summary cache is separate and includes the selected provider and role revision. Summary failure still returns bounded source evidence for explicit progress queries; internal-decision failure suppresses routine automatic end notifications.

Automatic end notifications require evidence-backed full completion or a new major milestone, such as resolving a critical blocker, getting the core flow working, passing key verification, or producing a usable deliverable. Small edits, investigation, ordinary progress, unknown completion and repeated results remain silent. The judge sees the previous delivered report to avoid repeating the same milestone. The program also rejects completion notifications without evidence or with remaining work, and rejects milestone notifications without evidence. Errors, native approvals and questions bypass this gate; explicit owner progress queries remain available.

The local deployment was adapted and hot-reloaded on companion 7.3.5 / AstrBot 4.28.1. This branch adds the native decision methods to the newer upstream implementation without replacing its existing turn-completeness classifier. Runtime account configuration, Bridge endpoint files, tokens, chat histories and local deployment scripts are excluded from the PR.

On a normal turn end, the summary is generated once per report and passed to the completion/notification judge. A negative decision persists the summary and suppression state and returns before creating an internal event, preparing a role reply, running hooks, or building the chat model. On a later positive decision, up to ten previously suppressed, unconsumed summaries (500 characters each) are compressed once more into a short optional background. This background is placed at the current prompt suffix alongside the approved current summary; the persona may mention prior work briefly or omit it. Only confirmed delivery marks the selected background records as consumed. Failed or unknown delivery preserves them; compression failure sends only the approved current summary and preserves the prior records. Retry caches avoid duplicate compression for the same batch. Gate and chat-build logs include report IDs without task text, enabling correlation of actual role-model construction.

Error endings and native approval/question notices bypass both preprocessing models and enter the normal persona notification chain directly. End-report preparation runs in bounded background jobs so it does not block notice polling; actual sends for one role are serialized.

Bind and unbind use exact commands:

```text
DSH 绑定 TASK_ID
DSH 解绑 TASK_ID
```

When a task ends or DSH requests approval/input, the current companion persona reports through the normal private reply chain. To act, issue an explicit short instruction such as `继续`, `同意一次`, `拒绝`, or the form answer shown in the notice. For continuing one of several tasks, the owner may say the full unique task title followed by `继续`, or first request `继续` and then answer the clarification with a unique task title. The plugin retains this explicit continue intent in memory for five minutes, scoped to the same owner/role and unchanged task bindings, including when the chat model asks for clarification without first calling a tool. A title alone without this pending request grants no action; ambiguous, expired, mismatched-model targets and changed bindings are refused. The pending intent is consumed before dispatch, and the original per-message receipt prevents repeated effects. Approval/question controls retain their existing original-message and native-notice validation. If multiple approval/question requests are pending, include the exact target IDs, for example:

```text
DSH TASK_ID NOTICE_ID: 同意一次
DSH TASK_ID NOTICE_ID: 选择 2
```

Question forms preserve native DSH question/option IDs. Multiple questions require `Q1: ...; Q2: ...`; custom text must be explicitly included by the owner. A request must have been fully delivered and remain unchanged before it can be answered. Ambiguous, stale, quoted, model-inferred, or repeated controls are refused. Approval is one-time; it does not change a permission policy.

## Data and safety

The integration stores only its own subscription bindings, bounded polling observations, idempotency receipts, and report state in the companion data directory. Internal task reports are tagged in process-local provenance and are not recorded as a fabricated user utterance or ordinary memory/relationship observation. Mutations use a stable client message ID; after a timeout with unknown outcome, query DSH rather than repeating the control.

Disable `dsh_tasks.enabled` or remove an owner ID to stop polling/delivery; unbind a task with the command above. Revoke the Bridge in DSH itself if local access should be disabled entirely.

This is an experimental integration against the DSH private local Bridge protocol. Keep DSH updated and test against the exact Bridge version before enabling it for important work.
