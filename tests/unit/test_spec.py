"""Spec model, typed changes, and the versioned spec store."""

from __future__ import annotations

from pathlib import Path

import pytest

from ratchet.errors import NotFoundError, SpecValidationError
from ratchet.spec import (
    SPEC_CHANGES,
    AddExample,
    AddRule,
    ContextSettings,
    EditRule,
    Example,
    HarnessSpec,
    PolicySpec,
    RemoveRule,
    RetrySettings,
    Rule,
    SetContext,
    SetInstructions,
    SetPolicy,
    SetRetry,
    SetToolDescription,
    SpecStore,
    apply_changes,
    describe_change,
    diff_specs,
    load_spec,
    parse_spec,
)


def spec() -> HarnessSpec:
    return HarnessSpec(name="demo", instructions="Help.", rules=[Rule(id="r1", text="Be brief.")])


def test_render_system_includes_rules_and_examples() -> None:
    s = spec().model_copy(update={"examples": [Example(user="hi", assistant="hello")]})
    text = s.render_system()
    assert text.startswith("Help.")
    assert "[rule:r1] Be brief." in text
    assert "User: hi\nAssistant: hello" in text
    assert spec().model_copy(update={"rules": []}).render_system() == "Help."
    assert s.rule_ids() == {"r1"}


def test_content_hash_ignores_version_only() -> None:
    a = spec()
    assert a.content_hash() == a.model_copy(update={"version": 9}).content_hash()
    assert a.content_hash() != a.model_copy(update={"instructions": "Other."}).content_hash()


def test_yaml_round_trip(tmp_path: Path) -> None:
    p = tmp_path / "s.yaml"
    p.write_text(spec().to_yaml(), encoding="utf-8")
    assert load_spec(p) == spec()


def test_parse_errors_are_readable(tmp_path: Path) -> None:
    with pytest.raises(SpecValidationError, match="name"):
        parse_spec({"name": "Bad Name!", "instructions": "x"})
    with pytest.raises(SpecValidationError, match="surprise: Extra inputs"):
        parse_spec({"name": "ok", "instructions": "x", "surprise": 1})
    with pytest.raises(SpecValidationError, match="not found"):
        load_spec(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: [unclosed", encoding="utf-8")
    with pytest.raises(SpecValidationError, match="not valid YAML"):
        load_spec(bad)


def test_policy_rule_for() -> None:
    p = PolicySpec.model_validate({"allowed_tools": ["a"], "tool_rules": [{"tool": "a", "max_calls_per_run": 1}]})
    assert p.rule_for("a") is not None
    assert p.rule_for("b") is None


def test_apply_every_change_kind() -> None:
    s = spec()
    new_policy = PolicySpec(allowed_tools=["x"])
    out = apply_changes(
        s,
        [
            AddRule(rule=Rule(id="r2", text="Check first.")),
            EditRule(id="r1", text="Be very brief."),
            SetInstructions(text="Help more."),
            SetToolDescription(tool="x", text="Does x."),
            AddExample(example=Example(user="u", assistant="a")),
            SetContext(context=ContextSettings(max_messages=10)),
            SetRetry(retry=RetrySettings(max_attempts=5)),
            SetPolicy(policy=new_policy),
            RemoveRule(id="r2"),
        ],
    )
    assert [r.text for r in out.rules] == ["Be very brief."]
    assert out.instructions == "Help more."
    assert out.tool_descriptions == {"x": "Does x."}
    assert out.examples == [Example(user="u", assistant="a")]
    assert out.context.max_messages == 10
    assert out.retry.max_attempts == 5
    assert out.policy == new_policy
    assert s.rules[0].text == "Be brief."  # input untouched


@pytest.mark.parametrize(
    "change",
    [AddRule(rule=Rule(id="r1", text="dup")), EditRule(id="nope", text="x"), RemoveRule(id="nope"), SetInstructions(text="")],
)
def test_apply_rejects_invalid_changes(change: object) -> None:
    with pytest.raises(SpecValidationError):
        apply_changes(spec(), [change])  # type: ignore[list-item]


def test_changes_parse_from_json_and_reject_unknown_ops() -> None:
    parsed = SPEC_CHANGES.validate_python([{"op": "add_rule", "rule": {"id": "a", "text": "t"}}, {"op": "remove_rule", "id": "a"}])
    assert isinstance(parsed[0], AddRule)
    assert isinstance(parsed[1], RemoveRule)
    with pytest.raises(ValueError):
        SPEC_CHANGES.validate_python([{"op": "exec_python", "code": "import os"}])
    with pytest.raises(ValueError):
        SPEC_CHANGES.validate_python([{"op": "add_rule", "rule": {"id": "a", "text": "t"}, "extra": 1}])


def test_describe_change_covers_every_kind() -> None:
    kinds = [
        AddRule(rule=Rule(id="a", text="t")),
        EditRule(id="a", text="t"),
        RemoveRule(id="a"),
        SetInstructions(text="t"),
        SetToolDescription(tool="x", text="t"),
        AddExample(example=Example(user="u", assistant="a")),
        SetContext(context=ContextSettings()),
        SetRetry(retry=RetrySettings()),
        SetPolicy(policy=PolicySpec()),
    ]
    descriptions = [describe_change(k) for k in kinds]  # type: ignore[arg-type]
    assert len(set(descriptions)) == len(kinds)
    assert all(descriptions)


def test_store_versions_diff_and_rollback(tmp_path: Path) -> None:
    store = SpecStore(tmp_path)
    assert not store.exists("demo")
    assert store.history("demo") == []
    with pytest.raises(NotFoundError):
        store.current("demo")
    v1 = store.init(spec())
    assert v1.version == 1
    assert store.init(spec().model_copy(update={"instructions": "ignored"})) == v1
    v2 = store.commit(v1.model_copy(update={"instructions": "Help v2."}), note="better")
    assert v2.version == 2
    assert store.current("demo").instructions == "Help v2."
    assert "-instructions: Help." in store.diff("demo", 1, 2)
    assert "+instructions: Help v2." in store.diff("demo", 1, 2)
    v3 = store.rollback("demo", 1)
    assert v3.version == 3
    assert v3.instructions == "Help."
    assert store.current_version("demo") == 3
    hist = store.history("demo")
    assert [h.action for h in hist] == ["init", "commit", "rollback:1"]
    assert [h.parent for h in hist] == [None, 1, 2]
    assert hist[0].content_hash == hist[2].content_hash
    with pytest.raises(NotFoundError):
        store.get("demo", 99)
    # A fresh store on the same folder sees the same state (it is all on disk).
    assert SpecStore(tmp_path).current("demo") == v3
    assert diff_specs(v1, v1) == ""
