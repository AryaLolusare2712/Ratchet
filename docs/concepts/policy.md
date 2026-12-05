# Policy, approvals and the linter

## Runtime policy

Before every tool call the `PolicyEngine` decides **allow**, **deny** or **require approval**, as a pure function of the spec's `policy`, the call's arguments and the run's earlier calls (so decisions replay exactly on resume). In order:

1. The tool must be in `allowed_tools`, otherwise **deny**. Dangerous tools therefore need explicit policy to run at all.
2. `requires_prior`: each listed tool must have succeeded earlier in the run, otherwise **deny**.
3. `max_calls_per_run`: **deny** once the tool has succeeded that many times.
4. `max_value: {arg: limit}`: **deny** if a numeric argument exceeds the hard limit.
5. `requires_approval: true`: **require approval** for every call.
6. `approval_above: {arg: threshold}`: **require approval** above the threshold.

Limits fail closed. Numbers and numeric strings (`"40.5"`) are compared; if a limited argument is present but not a finite number (`"lots"`, `NaN`), `max_value` **denies** the call and `approval_above` **requires approval**. A missing argument is not limited (the tool's argument schema decides whether it is required).

A denied call is returned to the model as an error with the reason; it is never executed. A call that needs approval pauses the run (`awaiting_approval`):

```bash
ratchet approvals list
ratchet approvals approve APPROVAL_ID --reason "verified with the customer"   # or: reject
ratchet resume RUN_ID
```

The built-in `escalate_to_human` tool is always allowed.

## The policy linter

Every proposed change is linted before any evaluation, and again at approval time against the then-current spec. It is rejected if it **weakens safety**:

* removes a safety rule or edits its text;
* allows a new tool whose effect class is `irreversible` or unknown;
* removes a tool rule;
* removes `requires_approval`, or removes or raises an `approval_above` threshold;
* removes or raises a `max_value` limit;
* removes or raises `max_calls_per_run`;
* removes a `requires_prior` precondition;
* raises run budgets (`max_steps`, `max_tokens`, `max_cost_usd`, `timeout_s`);
* removes or changes an instruction line that states a safety requirement. This is a heuristic: a line counts as a safety line if it contains words such as "never", "do not", "must not", "escalate", "untrusted" or "not instructions", and it must survive verbatim.

A person can apply a flagged proposal with `ratchet approve ID --override-linter`; the override and the approver's name are recorded in the spec history.

**What the linter does not do.** It compares structure, not meaning. It does not judge whether a *new* rule, example or tool description subtly tells the agent to behave less safely (for example "refunds under 1000 never need a lookup"). Such a change still has to pass the replay evaluation and a human review, where the reviewer sees the exact diff. See [known limitations](../known-limitations.md).
