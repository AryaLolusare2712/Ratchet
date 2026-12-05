# Tools and effect classes

A `Tool` has a name, a description, a JSON-schema for its arguments (or a pydantic `args_model`), a handler, and an **effect class**:

| Class | Meaning | Examples |
|---|---|---|
| `read` | No side effects; always safe to repeat. | look up an order |
| `idempotent_write` | Changes state, but repeating with the same idempotency key has no extra effect. | set a ticket status, a password reset on an API that honours keys |
| `irreversible` | Must never run twice. | refund, send an email or SMS, grant access |

The default is `irreversible`: if you do not say, Ratchet assumes the worst.

## Defining tools

```python
from pydantic import BaseModel
from ratchet import EffectClass, StatusCheckResult, ToolContext, tool

class RefundArgs(BaseModel):
    order_id: str
    amount: float

def refund_status(key: str, ctx: ToolContext) -> StatusCheckResult:
    found = payments.find_by_idempotency_key(key)
    return StatusCheckResult(found=found is not None, result=found)

@tool(effect=EffectClass.IRREVERSIBLE, args_model=RefundArgs, status_check=refund_status)
def issue_refund(order_id: str, amount: float, ctx: ToolContext) -> dict:
    """Refund an amount for an order."""
    return payments.refund(order_id, amount, idempotency_key=ctx.idempotency_key)
```

* `ctx.idempotency_key` is deterministic per (run, step, tool, arguments). **Pass it to the external system** whenever the system supports idempotency keys.
* A **status check** lets Ratchet ask the external system "did the call with this key happen?" after a crash. Without one, an interrupted irreversible call escalates to a human.
* `idempotent_args=("order_id", "amount")` restricts which arguments define "the same effect".
* `ctx.env` is the domain environment (for the bundled domains, a SQLite-backed simulator).

## Validation and errors

Arguments are validated before the call; invalid calls are returned to the model as an error and counted against `budgets.max_invalid_tool_calls`. A handler can raise `ToolExecutionError(message, retryable=...)` for a clean error. Any other exception is ambiguous: for an irreversible tool the effect becomes `unknown` and goes through the status check.

## MCP tools

```python
from mcp import StdioServerParameters
from ratchet.tools.mcp import MCPToolset

with MCPToolset(StdioServerParameters(command="python", args=["server.py"]),
                effects={"get_weather": "read", "send_alert": "irreversible"}) as mcp:
    agent = Agent(spec=spec, model=model, tools=mcp.tools(), journal=journal)
```

`MCPToolset` accepts what the official SDK's `mcp.Client` accepts: `StdioServerParameters`, a Streamable HTTP URL, or an in-process server object. MCP tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`) are *hints from the server*, so they are ignored unless you pass `trust_annotations=True`; tools without an explicit class are treated as `irreversible`. The idempotency key is sent in the call's `_meta` so servers that support it can deduplicate.

## Replay safety

While the replay sandbox is active, `Tool.invoke` refuses to run any real handler (`ReplaySafetyError`). Only sandboxed stand-ins run. See [replay](replay.md).
