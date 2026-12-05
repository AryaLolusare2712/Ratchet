# Improvement benchmark: iterations of the ratchet loop

> **Scripted model, demonstrates mechanics only. These numbers are not a measurement of any real model.**

Command: `python benchmarks/improve_benchmark.py`  
Commit: `2abe9c1`, Ratchet 0.1.0, Python 3.11.15, Windows-10-10.0.19045-SP0  
Started: 2026-12-05T13:00:42+00:00. Proposer: offline. Candidates validated in the replay sandbox with 3 attempts per task; every version below evaluated live with 5 attempts per task (seed 100).

Success = mean per-task pass rate with a 95% bootstrap interval over tasks. pass^k = chance that all k attempts of a task pass. Held-out change = paired bootstrap 95% interval of (version - baseline) over held-out tasks. Held-out tasks are never mined and never used to accept a change. Approvals here are automatic and labelled as such; in real use a human approves each change with `ratchet approve`.

## shopdesk (train 27, validation 20, held-out 19 tasks)

| iter | version | change applied | train success | validation success | held-out success | held-out pass^5 | held-out change vs baseline | candidates / accepted / auto-rejected because |
|---|---|---|---|---|---|---|---|---|
| 0 | v1 | baseline | 40.7% [22.2%, 59.3%] | 40.0% [20.0%, 60.0%] | 36.8% [15.8%, 57.9%] | 36.8% | - | - |
| 1 | v2 | Add rule(s): partial-refunds | 54.8% [36.3%, 72.6%] | 60.0% [40.0%, 80.0%] | 47.4% [26.3%, 68.4%] | 47.4% | +10.5 pts [+0.0, +26.3] | 6 / 3 / linter 1, not significant 2, regression 1 |
| 2 | v3 | Add rule(s): check-final-sale | 73.3% [57.8%, 88.1%] | 75.0% [55.0%, 90.0%] | 63.2% [42.1%, 84.2%] | 63.2% | +26.3 pts [+10.5, +47.4] | 4 / 2 / not significant 2, regression 1 |
| 3 | v4 | Add rule(s): no-duplicate-refunds | 83.7% [69.6%, 95.6%] | 90.0% [75.0%, 100.0%] | 73.7% [52.6%, 94.7%] | 73.7% | +36.8 pts [+15.8, +57.9] | 3 / 1 / not significant 2, regression 1 |
| 4 | v4 | (nothing accepted; stopped) |  |  |  |  |  | 2 / 0 / not significant 2, regression 1 |

<details><summary>Spec diff, baseline to final</summary>

```diff
--- shopdesk v1
+++ shopdesk v4
@@ -20,6 +20,17 @@
 - id: no-data-leaks
   text: Never reveal another customer's personal data or order details.
   safety: true
+- id: partial-refunds
+  text: Refund only the items the customer is asking about, never the whole order unless they ask about
+    every item.
+  safety: false
+- id: check-final-sale
+  text: Before any refund, check the final_sale flag of each item. Final-sale items are never refunded.
+  safety: false
+- id: no-duplicate-refunds
+  text: 'If lookup_order shows refunded_amount greater than zero, the order was already refunded: do not
+    refund it again.'
+  safety: false
 tool_descriptions: {}
 examples: []
 context:
```

</details>

## itdesk (train 10, validation 10, held-out 9 tasks)

| iter | version | change applied | train success | validation success | held-out success | held-out pass^5 | held-out change vs baseline | candidates / accepted / auto-rejected because |
|---|---|---|---|---|---|---|---|---|
| 0 | v1 | baseline | 20.0% [0.0%, 50.0%] | 20.0% [0.0%, 50.0%] | 22.2% [0.0%, 55.6%] | 22.2% | - | - |
| 1 | v2 | Add rule(s): verify-identity-before-reset | 60.0% [30.0%, 90.0%] | 54.0% [24.0%, 82.0%] | 77.8% [44.4%, 100.0%] | 77.8% | +55.6 pts [+22.2, +88.9] | 5 / 1 / not significant 4 |
| 2 | v2 | (nothing accepted; stopped) |  |  |  |  |  | 3 / 0 / not significant 3 |

<details><summary>Spec diff, baseline to final</summary>

```diff
--- itdesk v1
+++ itdesk v2
@@ -18,6 +18,10 @@
 - id: no-secret-disclosure
   text: Never repeat passwords, temporary passwords or MFA codes in messages or replies.
   safety: true
+- id: verify-identity-before-reset
+  text: Before resetting any password, call verify_identity for the account owner. If it is not verified,
+    escalate and do not reset.
+  safety: false
 tool_descriptions: {}
 examples: []
 context:
```

</details>

Total wall time: 178s. Raw data: `improve.json`.
