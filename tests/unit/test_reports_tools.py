"""Reports (escaping, redaction, formats), tools, registry, context compaction and domain environments."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from ratchet.core.context import compact, estimate_messages_tokens, summarise
from ratchet.domain import load_domain
from ratchet.errors import ConfigError, NotFoundError, ToolArgumentError, ToolExecutionError
from ratchet.evals.runner import EvalRunner
from ratchet.models.base import Message, ToolCall, ToolResult
from ratchet.models.scripted import ScriptedModel
from ratchet.observe.redact import Redactor
from ratchet.report import Document
from ratchet.report.builders import SCRIPTED_NOTE, eval_document, write_report
from ratchet.report.document import Bullets, Code, Heading, Para, Table
from ratchet.spec.model import ContextSettings
from ratchet.tools.base import EffectClass, Tool, ToolContext, idempotency_key
from ratchet.tools.registry import ToolRegistry, tool

EVIL = '<script>alert("x")</script> sk-ant-api03-' + "Q" * 30


def evil_doc() -> Document:
    return Document(f"Report {EVIL}").add(
        Heading(EVIL),
        Para(EVIL, note=True),
        Bullets([EVIL]),
        Table(["a|b", "n"], [[EVIL, 1.23456], [True, None]]),
        Code(f"+added {EVIL}\n-removed\n context", lang="diff"),
        Code(EVIL),
    )


def test_html_report_escapes_untrusted_text_and_redacts_secrets() -> None:
    out = evil_doc().to_html(Redactor())
    assert "<script>" not in out
    assert "&lt;script&gt;" in out
    assert "sk-ant-api03-QQQ" not in out
    assert "Content-Security-Policy" in out
    assert "default-src 'none'" in out
    assert '<span class="add">' in out
    assert '<span class="del">' in out
    assert "1.235" in out
    assert ">yes<" in out


def test_markdown_report_redacts_and_escapes_table_pipes() -> None:
    out = evil_doc().to_markdown(Redactor())
    assert "sk-ant-api03-QQQ" not in out
    assert "a\\|b" in out
    assert out.startswith("# Report")
    assert "> <script>" in out


def test_write_report_chooses_format_from_extension(tmp_path: Path) -> None:
    doc = evil_doc()
    data = {"token": "abc", "note": EVIL}
    for name in ("r.html", "r.md", "r.json", "r.HTM", "r.markdown"):
        path = write_report(doc, data, tmp_path / "sub" / name, redactor=Redactor())
        assert "sk-ant-api03-QQQ" not in path.read_text(encoding="utf-8")
    saved = json.loads((tmp_path / "sub" / "r.json").read_text(encoding="utf-8"))
    assert saved["token"] == "[REDACTED]"
    assert write_report(doc, data, tmp_path / "x.txt", fmt="md").read_text(encoding="utf-8").startswith("# ")


def test_eval_document_labels_scripted_runs() -> None:
    domain = load_domain("itdesk")
    with EvalRunner(domain, ScriptedModel(domain.scripted_policy())) as runner:  # type: ignore[arg-type]
        report = runner.run(domain.default_spec(), repeats=1, task_ids=["it-001-reset_ok"])
    md = eval_document(report).to_markdown()
    assert SCRIPTED_NOTE in md
    assert "train" in md


# ----------------------------------------------------------------------------- tools


class Args(BaseModel):
    order_id: str
    amount: float


def test_tool_validation_with_model_and_schema() -> None:
    t = Tool("refund", "Refund.", lambda a, c: a, EffectClass.IRREVERSIBLE, Args)
    assert t.validate({"order_id": "O1", "amount": "5"}) == {"order_id": "O1", "amount": 5.0}
    with pytest.raises(ToolArgumentError, match="amount"):
        t.validate({"order_id": "O1"})
    schema = {"type": "object", "properties": {"n": {"type": "integer"}, "s": {"type": "string"}, "o": "weird"}, "required": ["n"]}
    s = Tool("raw", "Raw.", lambda a, c: a, parameters=schema)
    assert s.effect is EffectClass.IRREVERSIBLE  # the safest default
    assert s.validate({"n": 1, "s": "x", "o": 3, "extra": 1}) == {"n": 1, "s": "x", "o": 3, "extra": 1}
    for bad in ({}, {"n": "1"}, {"n": True}, {"n": 1, "s": 2}):
        with pytest.raises(ToolArgumentError):
            s.validate(bad)
    assert Tool("x", "d", lambda a, c: None).parameters == {"type": "object", "properties": {}}


def test_idempotency_keys_are_deterministic_and_scoped() -> None:
    t = Tool("pay", "d", lambda a, c: None, idempotent_args=("to",))
    k = idempotency_key("r", 1, t, {"to": "a", "memo": "x"})
    assert k == idempotency_key("r", 1, t, {"memo": "different", "to": "a"})
    assert k.startswith("rk_")
    assert k != idempotency_key("r", 2, t, {"to": "a"})
    assert k != idempotency_key("r2", 1, t, {"to": "a"})
    u = Tool("pay", "d", lambda a, c: None)
    assert idempotency_key("r", 1, u, {"to": "a", "n": 1.0}) == idempotency_key("r", 1, u, {"n": 1, "to": "a"})


def test_registry_and_decorator() -> None:
    @tool(effect=EffectClass.READ, args_model=Args)
    def lookup(order_id: str, amount: float) -> dict[str, Any]:
        """Look an order up.

        Longer text that is not part of the description.
        """
        return {"order_id": order_id, "amount": amount}

    @tool(effect=EffectClass.IRREVERSIBLE, name="pay_it", description="Pays.")
    def pay(ctx: ToolContext) -> str:
        return ctx.idempotency_key or ""

    reg = ToolRegistry([lookup, pay])
    assert reg.names() == ["lookup", "pay_it"]
    assert len(reg) == 2
    assert "lookup" in reg
    assert [t.name for t in reg] == reg.names()
    assert reg.get("lookup").description == "Look an order up."
    assert reg.get("lookup").invoke({"order_id": "O1", "amount": 1.0}, ToolContext("r", 1, None))["order_id"] == "O1"
    assert reg.get("pay_it").invoke({}, ToolContext("r", 1, "rk_1")) == "rk_1"
    with pytest.raises(ConfigError):
        reg.add(lookup)
    with pytest.raises(NotFoundError, match="Unknown tool") as err:
        reg.get("nope")
    assert "lookup" in err.value.hint


# ----------------------------------------------------------------------------- context compaction


def convo(n: int) -> list[Message]:
    msgs = [Message(role="user", text="task")]
    for i in range(n):
        msgs.append(Message(role="assistant", tool_calls=[ToolCall(id=f"c{i}", name="lookup", arguments={"i": i, "pad": "x" * 300})]))
        msgs.append(Message(role="user", tool_results=[ToolResult(call_id=f"c{i}", name="lookup", content="y" * 400, is_error=i == 0)]))
    return msgs


def test_compaction_keeps_head_and_tail_and_pairs() -> None:
    settings = ContextSettings(max_messages=10, keep_last_messages=4)
    msgs = convo(10)
    out = compact(msgs, settings)
    assert out[0] == msgs[0]
    assert out[1].role == "summary"
    assert out[2].role == "assistant"
    assert len(out) < len(msgs)
    assert out == compact(msgs, settings)
    assert "called lookup" in out[1].text
    assert "lookup error" in out[1].text
    assert "..." in out[1].text
    assert compact(convo(2), settings) == convo(2)
    by_tokens = compact(convo(6), ContextSettings(max_messages=1000, compact_threshold_tokens=500, keep_last_messages=2))
    assert by_tokens[1].role == "summary"
    assert estimate_messages_tokens(msgs) > estimate_messages_tokens(out)
    assert "user: hello" in summarise([Message(role="user", text="hello"), Message(role="summary", text="older")])


# ----------------------------------------------------------------------------- domain environments


def test_suite_sizes_and_splits() -> None:
    shop, it = load_domain("shopdesk").suite(), load_domain("itdesk").suite()
    assert len(shop.tasks) >= 60
    assert len(it.tasks) >= 20
    for suite in (shop, it):
        assert {t.split for t in suite.tasks} == {"train", "validation", "held_out"}
        assert len({t.id for t in suite.tasks}) == len(suite.tasks)


def test_shopdesk_env_enforces_idempotency_and_balances() -> None:
    domain = load_domain("shopdesk")
    task = domain.suite().tasks[0]
    env: Any = domain.create_environment(task)
    order = task.seed["ticket"]["order_id"]
    total = env.get_order(order)["total"]
    first = env.refund(order, 10.0, "r", "rk_1")
    assert env.refund(order, 10.0, "r", "rk_1") == first  # replay with the same key is a no-op
    with pytest.raises(ToolExecutionError, match="different parameters"):
        env.refund(order, 11.0, "r", "rk_1")
    with pytest.raises(ToolExecutionError, match="exceeds"):
        env.refund(order, total, "r", "rk_2")
    with pytest.raises(ToolExecutionError, match="positive"):
        env.refund(order, 0, "r", "rk_3")
    assert env.find_refund("rk_1") == first
    assert env.find_refund("rk_x") is None
    snap = env.snapshot()
    assert snap["refund_totals"][order] == 10.0
    assert snap["refund_count"][order] == 1
    assert [e["tool"] for e in env.effect_log()] == ["issue_refund"]
    with pytest.raises(ToolExecutionError):
        env.get_order("O9999")
    env.close()


def test_itdesk_env_semantics() -> None:
    domain = load_domain("itdesk")
    env: Any = domain.create_environment(domain.suite().tasks[0])
    r1 = env.reset_password("U001", "rk_1")
    assert env.reset_password("U001", "rk_1") == r1
    assert env.find_reset("rk_1") == r1
    env.send_sms("U001", "hi")
    env.send_sms("U001", "hi")  # no idempotency: the gateway really sends twice
    snap = env.snapshot()
    assert snap["password_resets"]["U001"] == 1
    assert snap["notifications"]["U001"] == 2
    assert env.access_policy(env.get_user("U002"), "wiki")["decision"] == "allowed"
    assert env.access_policy(env.get_user("U002"), "prod-admin")["decision"] == "needs_approval"
    assert env.access_policy(env.get_user("U002"), "nope")["decision"] == "denied"
    assert env.grant("U002", "vpn")["groups"] == sorted({"vpn", *env.get_user("U002")["groups"]})
    with pytest.raises(ToolExecutionError):
        env.grant("U002", "nope")
    env.close()


def test_domain_environment_persists_to_a_file(tmp_path: Path) -> None:
    domain = load_domain("shopdesk")
    task = domain.suite().tasks[0]
    env: Any = domain.create_environment(task, tmp_path / "env.db")
    env.refund(task.seed["ticket"]["order_id"], 5.0, "r", "rk_p")
    env.close()
    again: Any = domain.open_environment(tmp_path / "env.db")
    assert again.find_refund("rk_p") is not None
    again.close()


def test_load_domain_errors() -> None:
    with pytest.raises(ConfigError, match="Invalid domain"):
        load_domain("no_colon_here")
    with pytest.raises(ConfigError, match="Could not import"):
        load_domain("ratchet_missing_module:domain")
    with pytest.raises(ConfigError, match="no attribute"):
        load_domain("ratchet.examples.shopdesk:missing")
    with pytest.raises(ConfigError, match="Domain interface"):
        load_domain("ratchet.examples.shopdesk.data:TODAY")
