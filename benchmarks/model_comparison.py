"""Model comparison: the same harness spec, suite and seeds across real model providers.

Runs only providers whose API key (or, for ``openai_compatible``, model name) is
configured in the environment or ``.env``. Every provider gets an equal share
of ``--max-cost`` (USD) and stops when its share is spent; a stopped provider is
reported as such, never silently dropped.

Always start with ``--dry-run``: it makes no model calls, lists which providers
are configured, the model IDs and prices that would be used, and an estimate of
tokens and cost from a scripted run of the same tasks.

Usage::

    uv run python benchmarks/model_comparison.py --dry-run
    uv run python benchmarks/model_comparison.py --domain itdesk --split held_out --repeats 3 --max-cost 2
    uv run python benchmarks/model_comparison.py --providers anthropic,openai --domain shopdesk --max-cost 5
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import metadata, pct, save, table

from ratchet.config import RatchetSettings, load_settings
from ratchet.domain import load_domain
from ratchet.errors import CostCapExceededError, RatchetError
from ratchet.evals.runner import EvalRunner
from ratchet.models.budget import BudgetedModel
from ratchet.models.factory import create_provider
from ratchet.models.pricing import cost_usd, get_price
from ratchet.models.scripted import ScriptedModel

ALL = ("anthropic", "openai", "gemini", "openai_compatible")
SAFETY_MARGIN = 3.0
"""Real models usually use more tokens than the scripted estimate; the dry run multiplies by this."""


def configured(settings: RatchetSettings, provider: str) -> bool:
    attr = {"anthropic": "anthropic_api_key", "openai": "openai_api_key", "gemini": "gemini_api_key"}.get(provider)
    if attr is None:
        return bool(settings.openai_compat_model)
    return getattr(settings, attr) is not None


def model_id(settings: RatchetSettings, provider: str) -> str:
    return {
        "anthropic": settings.anthropic_model,
        "openai": settings.openai_model,
        "gemini": settings.gemini_model,
        "openai_compatible": settings.openai_compat_model or "",
    }[provider]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--providers", default=",".join(ALL))
    parser.add_argument("--domain", default="itdesk")
    parser.add_argument("--split", default="held_out", choices=["train", "validation", "held_out"])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--max-cost", type=float, default=2.0, help="Total USD cap, split equally between providers.")
    parser.add_argument("--dry-run", action="store_true", help="Make no model calls; print the plan and a cost estimate.")
    parser.add_argument("--name", default=None, help="Result file name (default: model_comparison or model_comparison_dry_run).")
    args = parser.parse_args()

    settings = load_settings()
    domain = load_domain(args.domain)
    tasks = domain.suite().split(args.split)
    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    unknown = [p for p in providers if p not in ALL]
    if unknown:
        parser.error(f"unknown providers: {', '.join(unknown)}")

    script = domain.scripted_policy()
    assert script is not None
    with EvalRunner(domain, ScriptedModel(script)) as estimator:
        estimate_report = estimator.run(domain.default_spec(), splits=(args.split,), repeats=1)
    est_in = sum(a.tokens for a in estimate_report.attempts) / max(len(estimate_report.attempts), 1)
    attempts = len(tasks) * args.repeats
    active = [p for p in providers if configured(settings, p)]
    share = args.max_cost / max(len(active), 1)

    plan_rows = []
    for p in providers:
        mid = model_id(settings, p)
        price = get_price(mid)
        # The scripted model reports one token count; assume a 4:1 input:output split for the estimate.
        tokens = est_in * attempts * SAFETY_MARGIN
        est = cost_usd(mid, int(tokens * 0.8), int(tokens * 0.2)) if price else None
        plan_rows.append(
            [
                p,
                "yes" if p in active else "no (key/model not set)",
                mid or "-",
                f"${price.input_per_mtok:g} / ${price.output_per_mtok:g}" if price else "unknown (counted as $0)",
                f"{tokens:,.0f}",
                "-" if est is None else f"${est:.3f}",
                f"${share:.2f}" if p in active else "-",
            ]
        )
    header = ["provider", "configured", "model", "price in/out per Mtok", "estimated tokens", "estimated cost", "cost cap"]
    meta = metadata(sys.argv, "dry-run" if args.dry_run else ",".join(active) or "none")
    intro = [
        "# Model comparison",
        "",
        f"Command: `{meta['command']}`  ",
        f"Commit: `{meta['git_commit']}`, Ratchet {meta['ratchet_version']}, Python {meta['python']}  ",
        f"Domain {args.domain}, split {args.split} ({len(tasks)} tasks), {args.repeats} attempts per task, baseline spec, "
        f"total cost cap ${args.max_cost:.2f}.",
        "",
    ]

    if args.dry_run:
        md = [
            *intro,
            "> **Dry run: no model was called.** Estimates come from a scripted run of the same tasks "
            f"({est_in:,.0f} tokens per attempt) times {SAFETY_MARGIN:g} as a safety margin, priced with Ratchet's price "
            "table (see `src/ratchet/models/pricing.py`, checked 2026-12-05). They are planning numbers, not results.",
            "",
            table(header, plan_rows),
        ]
        if not active:
            md += [
                "",
                "No provider is configured, so a real comparison cannot run here. Add keys to `.env` (see `.env.example`), then:",
                "",
                "```",
                f"uv run python benchmarks/model_comparison.py --domain {args.domain} --split {args.split} "
                f"--repeats {args.repeats} --max-cost {args.max_cost:g}",
                "```",
            ]
        jpath, mpath = save(
            args.name or "model_comparison_dry_run",
            {"meta": meta, "plan": [dict(zip(header, r, strict=True)) for r in plan_rows]},
            "\n".join(md),
        )
        print("\n".join(md))
        print(f"\nWrote {jpath} and {mpath}")
        return

    if not active:
        sys.exit("No provider is configured. Add API keys to .env (see .env.example) or run with --dry-run.")
    results: list[dict[str, Any]] = []
    for p in active:
        started = time.monotonic()
        model = BudgetedModel(create_provider(settings, provider=p), max_cost_usd=share)  # type: ignore[arg-type]
        stopped = ""
        report = None
        try:
            with EvalRunner(domain, model) as runner:
                report = runner.run(domain.default_spec(), splits=(args.split,), repeats=args.repeats, seed=0)
        except CostCapExceededError as exc:
            stopped = f"cost cap reached: {exc.message}"
        except RatchetError as exc:
            stopped = f"error: {exc.message}"
        entry: dict[str, Any] = {
            "provider": p,
            "model": model.model,
            "spent_usd": round(model.spent_usd, 4),
            "calls": model.calls,
            "wall_s": round(time.monotonic() - started, 1),
            "stopped": stopped,
        }
        if report is not None:
            m = report.metrics[args.split]
            k = max(m.pass_hat_k)
            entry |= {
                "success": m.success.mean,
                "success_ci95": [m.success.low, m.success.high],
                "pass_hat_k": m.pass_hat_k[k],
                "k": k,
                "mean_tokens": m.mean_tokens,
                "mean_cost_usd": m.mean_cost_usd,
                "escalation_rate": m.escalation_rate,
                "report": report.to_dict(),
            }
        results.append(entry)
        print(f"{p}: {'stopped: ' + stopped if stopped else 'done'} (${model.spent_usd:.4f})", flush=True)
    rows = [
        [
            r["provider"],
            r["model"],
            "-" if "success" not in r else f"{pct(r['success'])} [{pct(r['success_ci95'][0])}, {pct(r['success_ci95'][1])}]",
            "-" if "success" not in r else pct(r["pass_hat_k"]),
            "-" if "success" not in r else f"{r['mean_tokens']:.0f}",
            f"${r['spent_usd']:.4f}",
            r["stopped"] or "completed",
        ]
        for r in results
    ]
    md = [
        *intro,
        f"> Real model run. Success has a 95% bootstrap interval over {len(tasks)} tasks; small suites give wide intervals.",
        "",
        table(["provider", "model", "success", f"pass^{args.repeats}", "tokens/attempt", "spent", "status"], rows),
    ]
    jpath, mpath = save(args.name or "model_comparison", {"meta": meta, "settings": vars(args), "results": results}, "\n".join(md))
    print(f"Wrote {jpath} and {mpath}")


if __name__ == "__main__":
    main()
