# DSH task bridge (experimental)

The optional DSH integration connects to the DSH Desktop loopback Bridge. It does not launch DSH, modify its settings, or change permissions. It is disabled by default and only polls explicitly bound sessions.

## Requirements and setup

- Run DSH Desktop with its local Bridge enabled and compatible with Bridge protocol 1.x.
- Run AstrBot and DSH on the same Windows account / host so the plugin can read the current account's `.agents-anywhere/dsh-bridge/endpoint.json` file.
- In the companion plugin configuration, set `dsh_tasks.enabled` to `true` and explicitly populate `dsh_tasks.owner_ids` with the trusted owner's QQ ID(s). The default owner list is empty. Optionally set `endpoint_path` to the endpoint JSON path. Never paste a Bridge token into plugin configuration or chat.
- Save and reload the plugin. The owner must already be a claimed private companion route on the OneBot account.

The plugin connects only to a numeric loopback endpoint, authenticates using the local endpoint file, and checks bridge capabilities. A read-only bridge permits listing/progress inspection but rejects controls. The integration never starts sessions or emits an unsolicited DSH prompt.

## Owner commands

The owner can ask in private chat to list tasks or inspect a task's progress. Progress uses at most the latest two completed visible assistant text/markdown replies and ten recent status items; it excludes reasoning and raw tool arguments/results. If the evidence is incomplete, the summary says so. A turn ending is not proof the task objective succeeded.

Bind and unbind use exact commands:

```text
DSH 绑定 TASK_ID
DSH 解绑 TASK_ID
```

When a task ends or DSH requests approval/input, the current companion persona reports through the normal private reply chain. To act, issue an explicit short instruction such as `继续`, `同意一次`, `拒绝`, or the form answer shown in the notice. If multiple tasks or requests are bound/pending, include the exact target IDs in the original message, for example:

```text
DSH TASK_ID NOTICE_ID: 同意一次
DSH TASK_ID NOTICE_ID: 选择 2
```

Question forms preserve native DSH question/option IDs. Multiple questions require `Q1: ...; Q2: ...`; custom text must be explicitly included by the owner. A request must have been fully delivered and remain unchanged before it can be answered. Ambiguous, stale, quoted, model-inferred, or repeated controls are refused. Approval is one-time; it does not change a permission policy.

## Data and safety

The integration stores only its own subscription bindings, bounded polling observations, idempotency receipts, and report state in the companion data directory. Internal task reports are tagged in process-local provenance and are not recorded as a fabricated user utterance or ordinary memory/relationship observation. Mutations use a stable client message ID; after a timeout with unknown outcome, query DSH rather than repeating the control.

Disable `dsh_tasks.enabled` or remove an owner ID to stop polling/delivery; unbind a task with the command above. Revoke the Bridge in DSH itself if local access should be disabled entirely.

This is an experimental integration against the DSH private local Bridge protocol. Keep DSH updated and test against the exact Bridge version before enabling it for important work.
