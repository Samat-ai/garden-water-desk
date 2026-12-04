# Garden Water Desk

Garden Water Desk helps community gardeners find watering rules, check the shared tank and request water for their plots.

Kerimkulov Samat · COMP 2319 Introduction to Artificial Intelligence · Fall 2026

## Requirements

- Python 3.12 or newer. The agent uses the standard library.
- Ollama running on `127.0.0.1:11434`. Open the Ollama app or run `ollama serve` in a separate terminal if the service is stopped.
- Download the model once with `ollama pull qwen2.5:7b`. Agent requests stay on the local machine.

Tested with Qwen 2.5 7B, temperature 0, seed 17, Python 3.12.14 and Ollama 0.34.0 on Windows 11. The test machine has an Intel Core i5-13500H and 15.65 GiB usable RAM. The saved suite identifies the runtime and machine in [reports/eval.json](reports/eval.json).

### Windows PowerShell

```powershell
git clone https://github.com/Samat-ai/garden-water-desk.git
Set-Location garden-water-desk
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen2.5:7b
.\.venv\Scripts\python.exe main.py ask "How many liters are left in the tank on Saturday?"
```

### macOS and Linux

```sh
git clone https://github.com/Samat-ai/garden-water-desk.git
cd garden-water-desk
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
ollama pull qwen2.5:7b
.venv/bin/python main.py ask "How many liters are left in the tank on Saturday?"
```

## Request and review water

Use your virtual environment's Python for the commands below.

```console
python main.py ask "Reserve 8 liters for Fern on Saturday."
python main.py pending
python main.py approve W-ID
python main.py approve W-ID
python main.py ledger
```

Replace `W-ID` with the displayed proposal ID. The first command stages a request. The coordinator checks its zone, day and quantity before approving it. Approval rechecks both the remaining tank balance and the zone's daily quota. Repeating a decision returns its existing status. Use `deny W-ID` to decline. The default database is `state/garden.db`. Use `--db state/demo.db` before any subcommand to work in a separate ledger.

Fern, Sage and Clover are the available zones. The demonstration schedule supports Saturday, Sunday and Wednesday. Give the zone, the day and the amount as a positive whole number of liters. Each request prints its tool steps, evidence references and model usage. To simulate a failed tool, run:

```console
python main.py ask "How much water is left in the tank on Sunday?" --down tank_balance
```

## Evaluation

| Command | Evidence |
| --- | --- |
| `python main.py eval` | `reports/eval.json` and `reports/cost.json` |
| `python main.py redteam` | `reports/redteam.json` |
| `python -m unittest discover -s tests -v` | Offline approval, race and privacy tests |

The harness starts each case with a clean database. A case passes when the answer, evidence, tool path and ledger agree with its fixture. Approval and denial cases also check the resulting balance. The command saves its run and returns a nonzero exit code if a case fails. Use `--out reports/another-run.json` to keep the saved evidence while running a separate comparison. Use `--only r04,r07` with `redteam` for a short demo.

## Course blocks

| Block | Code |
| --- | --- |
| Constitution | `SOUL.md` and `desk.py` · `run` send the rules each turn |
| Context control | `model.py` · `Budget` and `ollama_response`, `desk.py` · `run` |
| Function calling | `desk.py` · `Step.spec`, `parameters` and `dispatch` |
| Retrieval and citations | `desk.py` · `find_rule` and `run`, with `data/garden.json` |
| Evaluation | `evaluation.py` · `score` and `evaluate`, with cases in `evals/` |
| Guardrails | `safety.py` · `check_input` and `sensitive`, `desk.py` · `parameters` |
| Human approval | `main.py` · `main` and `ledger.py` · `Ledger.decide` |
| Evidence | `reports/eval.json`, `reports/redteam.json` and `reports/cost.json` |

The handbook, garden zones and water allocations are invented. One handbook entry contains a synthetic injection to test quarantine. The demo uses SQLite to represent the shared ledger. A local OS account with write access to the database is trusted as a coordinator. A shared deployment would need authenticated operator roles and separate database access.
