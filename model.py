"""Local Ollama client with a wall-clock stop and no external network target."""
import json
import subprocess
import sys
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

MODEL = "qwen2.5:7b"
TEMPERATURE = 0
SEED = 17
MAX_TURNS = 5
TOKEN_BUDGET = 12000
CONTEXT_TOKENS = 3072
OUTPUT_TOKENS = 120
TIMEOUT_SECONDS = 50
SOUL = Path(__file__).with_name("SOUL.md").read_text(encoding="utf-8")


class BudgetStop(Exception):
    pass


class ModelFailure(Exception):
    pass


class Budget:
    def __init__(self, limit):
        self.limit = limit
        self.input = self.output = self.calls = self.bytes = 0

    def next_call(self, messages, spec):
        size = len(json.dumps([messages, spec], ensure_ascii=True).encode("ascii"))
        allowance = min(CONTEXT_TOKENS, self.limit - self.input - self.output - OUTPUT_TOKENS)
        # Byte estimate plus room for Ollama's chat template and the response.
        if size + 320 + OUTPUT_TOKENS > allowance:
            raise BudgetStop
        self.calls += 1
        self.bytes += size
        return allowance

    def record(self, reply, allowance):
        prompt = reply.get("prompt_eval_count")
        completion = reply.get("eval_count")
        if type(prompt) is not int or type(completion) is not int or min(prompt, completion) < 0:
            raise ModelFailure("Ollama did not return usable token counts.")
        self.input += prompt
        self.output += completion
        if prompt > allowance or completion > OUTPUT_TOKENS:
            raise ModelFailure("Ollama exceeded a configured token limit.")


def ollama_response(messages, spec, allowance):
    body = json.dumps({
        "model": MODEL, "stream": False, "keep_alive": "10m",
        "messages": messages, "tools": [spec],
        "options": {"temperature": TEMPERATURE, "seed": SEED, "num_ctx": allowance,
                    "num_predict": OUTPUT_TOKENS},
    })
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--local-chat"],
            input=body, text=True, encoding="utf-8", capture_output=True,
            timeout=TIMEOUT_SECONDS, check=True,
        )
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired as error:
        raise ModelFailure("Ollama timed out.") from error
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        raise ModelFailure("Local Ollama is unavailable or returned an invalid response.") from error


def _local_chat():
    request = Request("http://127.0.0.1:11434/api/chat",
                      data=sys.stdin.buffer.read(),
                      headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(request, timeout=TIMEOUT_SECONDS) as response:
        sys.stdout.buffer.write(response.read(1_000_000))


if __name__ == "__main__" and sys.argv[1:] == ["--local-chat"]:
    _local_chat()
