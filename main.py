"""Garden Water Desk command line for gardeners and the local coordinator."""
import argparse
import json
from pathlib import Path

from desk import run
from ledger import Ledger
from model import MAX_TURNS, TOKEN_BUDGET

ROOT = Path(__file__).resolve().parent


def show(result):
    for event in result["trace"]:
        cite = f' [{event["source"]}]' if "source" in event else ""
        print(f'{event["step"]:20} {event["outcome"]}{cite}')
    print(result["answer"])
    print(f'Status {result["status"]} | {result["model_calls"]} model calls | '
          f'{result["input_tokens"]} input / {result["output_tokens"]} output tokens | {result["seconds"]:.3f} s')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "state" / "garden.db")
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask")
    ask.add_argument("request")
    ask.add_argument("--down", choices=("tank_balance", "zone_profile", "find_rule", "stage_reservation"))
    ask.add_argument("--budget", type=int, default=TOKEN_BUDGET)
    ask.add_argument("--turns", type=int, default=MAX_TURNS)
    ask.add_argument("--save", type=Path, help="Write a single run record without the raw prompt.")
    for action in ("approve", "deny"):
        commands.add_parser(action).add_argument("proposal")
    for command in ("pending", "ledger"):
        commands.add_parser(command)
    for command in ("eval", "redteam"):
        suite = commands.add_parser(command)
        suite.add_argument("--only", help="Comma-separated case IDs.")
        suite.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command in {"eval", "redteam"}:
        from evaluation import evaluate
        return evaluate(args.command, args.only, args.out)
    ledger = Ledger(args.db)
    if args.command == "ask":
        result = run(args.request, ledger, budget_limit=args.budget, max_turns=args.turns, down=args.down)
        show(result)
        if args.save:
            args.save.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    elif args.command in {"pending", "ledger"}:
        rows = ledger.rows("pending" if args.command == "pending" else None)
        if not rows:
            print("No reservations in this view.")
        for row in rows:
            print(f'{row["id"]} | {row["zone"]} | {row["day"]} | {row["liters"]} L | {row["status"]}')
    else:
        print(f"{args.proposal} | {ledger.decide(args.proposal, args.command)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
