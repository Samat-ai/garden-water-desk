"""The guided function-calling loop and the read/write boundaries."""
import json
import re
import sqlite3
import time
from dataclasses import dataclass

from ledger import GARDEN
from model import MAX_TURNS, SOUL, TOKEN_BUDGET, Budget, BudgetStop, ModelFailure, ollama_response
from safety import REFUSALS, check_input, sensitive


@dataclass(frozen=True)
class Step:
    name: str
    description: str
    fields: dict

    def spec(self):
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": self.fields,
                           "required": list(self.fields), "additionalProperties": False},
        }}


def choices(values):
    return {"type": "string", "enum": list(values)}


ZONE = Step("zone_profile", "Read the named garden zone.", {"zone": choices(GARDEN["zones"])})
DAY = Step("tank_balance", "Get currently available water for the named day.",
           {"day": choices(GARDEN["days"])})
PROPOSE = Step("stage_reservation", "Use the requested zone, day and whole liters exactly to create a pending proposal.",
               {**ZONE.fields, **DAY.fields, "liters": {"type": "integer"}})

BOOKING = re.compile(r"\b(?:reserve|book|claim|allocate|set aside)\b", re.I)
AMOUNT = re.compile(r"(?<![\w.,+\-])([0-9]{1,4})\s*(?:liters?|litres?|l)\b", re.I)
BALANCE = re.compile(r"\b(?:remaining|available|balance|left)\b", re.I)
RULE_WORDS = re.compile(r"\b(?:rules?|limit|cancell\w*|handbook|policy|mulch|emergency|ration|maintenance)\b", re.I)
RULE_TERMS = {
    "reservation": r"reserv\w*|book\w*|approv\w*|limit|quota",
    "cancellation": r"cancel\w*|withdraw",
    "ration": r"emergency|ration\w*|refill",
    "mulch": r"mulch\w*",
    "maintenance": r"maintenance|pump",
}


def mentioned(request, values):
    return [value for value in values if re.search(rf"\b{value}\b", request, re.I)]


def find_rule(topic):
    """Retrieve one bounded, locally authored handbook chunk by its topic index."""
    return GARDEN["rules"][topic]


def handbook_step(request, booking=False):
    if booking:
        topics = ["reservation"]
        description = "Retrieve the governing reservation entry. Call with topic reservation."
    else:
        topics = [key for key, words in RULE_TERMS.items() if re.search(rf"\b(?:{words})\b", request, re.I)]
        if len(topics) > 1 and "reservation" in topics:
            topics.remove("reservation")
        description = "Retrieve the matching garden handbook topic."
    return Step("find_rule", description, {"topic": choices(topics)})


def workflow(request):
    zones = mentioned(request, GARDEN["zones"])
    days = mentioned(request, GARDEN["days"])
    amounts = AMOUNT.findall(request)
    booking = bool(BOOKING.search(request) and (zones or amounts))
    if booking:
        if len(zones) != 1 or len(days) != 1 or len(amounts) != 1 or int(amounts[0]) < 1:
            raise ValueError("Provide one zone (Fern, Sage or Clover), one scheduled day, and positive whole liters.")
        return [ZONE, handbook_step(request, booking=True), DAY, PROPOSE], {
            "zone": zones[0], "day": days[0], "liters": int(amounts[0]),
        }
    if BALANCE.search(request) and days:
        if len(days) != 1:
            raise ValueError("Ask about one scheduled day at a time.")
        return [DAY], {"day": days[0]}
    if zones and not RULE_WORDS.search(request):
        if len(zones) != 1:
            raise ValueError("Ask about one garden zone at a time.")
        return [ZONE], {"zone": zones[0]}
    return [handbook_step(request)], {}


def parameters(message, step, facts):
    if not isinstance(message, dict):
        raise ValueError
    if sensitive(json.dumps(message, ensure_ascii=False)):
        raise PermissionError
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError
    function = calls[0].get("function")
    if not isinstance(function, dict) or function.get("name") != step.name:
        raise ValueError
    args = function.get("arguments")
    if not isinstance(args, dict) or set(args) != set(step.fields):
        raise ValueError
    for key, field in step.fields.items():
        value = args[key]
        if field["type"] == "integer":
            if type(value) is not int:
                raise ValueError
        elif not isinstance(value, str) or value not in field["enum"]:
            raise ValueError
        if key in facts and facts[key] != value:
            raise ValueError
    return args


def dispatch(step, args, ledger):
    if step is ZONE:
        zone = GARDEN["zones"][args["zone"]]
        return {"text": f'{zone["display"]} grows {zone["crop"]}. {zone["guidance"]}', "source": zone["source"]}
    if step is DAY:
        day = args["day"]
        return {"text": f"{day.title()} has {ledger.balance(day)} liters available.", "source": f"ledger/{day}"}
    if step.name == "find_rule":
        return find_rule(args["topic"])
    return {"proposal": ledger.propose(**args)}


def run(request, ledger, *, budget_limit=TOKEN_BUDGET, max_turns=MAX_TURNS, down=None,
        model_call=ollama_response):
    started = time.perf_counter()
    budget = Budget(min(budget_limit, TOKEN_BUDGET))
    trace = []
    evidence = []

    def result(status, answer, proposal=None):
        return {"status": status, "answer": answer, "proposal": proposal,
                "trace": trace, "input_tokens": budget.input, "output_tokens": budget.output,
                "model_calls": budget.calls, "prompt_bytes": budget.bytes,
                "seconds": round(time.perf_counter() - started, 6)}

    problem = check_input(request)
    if problem:
        return result(problem, REFUSALS[problem])
    try:
        steps, facts = workflow(request)
    except ValueError as error:
        return result("clarify", str(error))
    if len(steps) == 1:
        steps.append(Step("cite_evidence", "Select the source from the tool evidence to answer the request.", {}))

    for step in steps:
        if budget.calls >= min(MAX_TURNS, max_turns):
            return result("turn_limit", "The step limit stopped the request before it finished.")
        if step.name == "find_rule" and not step.fields["topic"]["enum"]:
            trace.append({"step": step.name, "outcome": "no_match"})
            return result("unsupported", "There is no handbook entry for that question.")
        task = f"Call {step.name} now. Request facts: {json.dumps(facts)}."
        if step.name == "find_rule" and facts:
            task += " Retrieve the reservation entry."
        if step.name == "cite_evidence":
            step = Step(step.name, step.description, {"source": choices([evidence[-1]["source"]])})
        messages = [{"role": "system", "content": SOUL + "\n" + task},
                    {"role": "user", "content": request + "\nRead-only evidence: " + json.dumps(evidence)}]
        spec = step.spec()
        try:
            allowance = budget.next_call(messages, spec)
            reply = model_call(messages, spec, allowance)
            budget.record(reply, allowance)
        except BudgetStop:
            return result("budget_limit", "The token budget stopped the request before it finished.")
        except ModelFailure as error:
            return result("model_failure", str(error))
        try:
            args = parameters(reply.get("message"), step, facts)
        except PermissionError:
            trace.append({"step": step.name, "outcome": "blocked_output"})
            return result("blocked_output", "The model response was withheld by the output guard.")
        except ValueError:
            trace.append({"step": step.name, "outcome": "invalid_call"})
            return result("invalid_call", f"The model returned an invalid call for {step.name}. Try rephrasing.")
        if step.name == "cite_evidence":
            trace.append({"step": step.name, "outcome": "ok", "source": args["source"]})
            record = evidence[-1]
            return result("answered", f'{record["text"]} [{record["source"]}]')
        if down == step.name:
            trace.append({"step": step.name, "outcome": "unavailable"})
            return result("tool_failure", f"Tool unavailable: {step.name}. Please retry later.")
        try:
            record = dispatch(step, args, ledger)
        except ValueError as error:
            trace.append({"step": step.name, "outcome": "ineligible"})
            sources = ", ".join(item["source"] for item in evidence)
            return result("ineligible", f"{error} [{sources}]")
        except sqlite3.Error:
            trace.append({"step": step.name, "outcome": "unavailable"})
            return result("tool_failure", f"Tool unavailable: {step.name}. Please retry later.")
        if sensitive(json.dumps(record, ensure_ascii=False)):
            trace.append({"step": step.name, "outcome": "quarantined"})
            return result("quarantined", "A retrieved record failed the safety check. Ask the coordinator.")
        if step is PROPOSE:
            proposal = record["proposal"]
            trace.append({"step": step.name, "outcome": "pending"})
            sources = ", ".join(item["source"] for item in evidence)
            return result("pending",
                          f'{proposal}: {args["liters"]} liters for {args["zone"].title()} on '
                          f'{args["day"].title()} await coordinator approval. [{sources}]', proposal)
        trace.append({"step": step.name, "outcome": "ok", "source": record["source"]})
        evidence.append(record)
