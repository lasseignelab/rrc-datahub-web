"""
OpenAI-backed assistant that answers questions about the DataHub's data.

The assistant gets the DataHub's read-only tools (defined once in
db/datahub_tools.py, which the MCP server serves too) through OpenAI Chat
Completions function calling. This module turns those tool definitions into
OpenAI's format and runs the tool loop itself: each tool call the model makes
is dispatched with datahub_tools.run_tool and its JSON result is sent back
until the model writes its answer. Conversation history between turns is
kept as plain text only, which keeps the browser-side history store small.

Requires OPENAI_API_KEY in the environment (loaded from .env). OPENAI_MODEL
optionally overrides the default model.
"""

import json
import logging
import os

import openai
from dotenv import load_dotenv
from openai.types.chat import (
    ChatCompletionFunctionToolParam,
    ChatCompletionMessageParam,
)

from db import datahub_tools

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gpt-5.4-mini"
API_KEY_ENV = "OPENAI_API_KEY"
MODEL_ENV = "OPENAI_MODEL"
# Caps how many tool round-trips one question may take, bounding cost and
# latency if the model keeps searching.
MAX_TOOL_ITERATIONS = 8
# Only the most recent turns are replayed, so a long session cannot grow the
# request (and its cost) without bound.
MAX_HISTORY_MESSAGES = 20

NOT_CONFIGURED_MESSAGE = (
    "The data assistant isn't configured yet (missing or invalid API key)."
)
BUSY_MESSAGE = "The data assistant is busy right now. Please try again in a minute."
ERROR_MESSAGE = "Sorry, the data assistant hit an error. Please try again."
UNREACHABLE_MESSAGE = "The data assistant couldn't be reached. Please try again later."
REFUSAL_MESSAGE = "Sorry, I can't help with that question."
INCOMPLETE_MESSAGE = (
    "I couldn't finish answering that. Try asking a narrower question, "
    "for example about one gene or one dataset."
)

SYSTEM_PROMPT = (
    """\
You are the data assistant for the PKD RRC DataHub, a public portal of \
polycystic kidney disease (PKD) RNA-seq datasets from GEO. Researchers ask \
you questions about which datasets and samples exist and how genes are \
expressed in them.

Answer only from what the tools return. You may use biological knowledge to \
help interpret the data and guide the user. Questions unrelated to the \
DataHub's data are out of scope: say briefly that you can only help with the \
DataHub's datasets.

"""
    # Shared with the MCP server's instructions.
    + datahub_tools.DATA_GUIDE
    + """

Answers appear on the DataHub website. Write the Analysis link as relative \
Markdown, e.g. [View Pkd1 plots for these datasets](/analysis?...) or \
[Compare Pkd1, Pkd2 and Lcn2 in these datasets](/analysis?...).

Keep answers short and readable: lead with the direct answer, then a \
compact table or list when there are several datasets or groups. Report \
sample counts so readers can judge how much data supports a number. Do not \
use Markdown headings (#, ##, ###); answers appear inside a web page, so \
introduce a section with a bold lead-in line instead, e.g. **Best options**.\
"""
)


def _openai_tool(spec: datahub_tools.ToolSpec) -> ChatCompletionFunctionToolParam:
    """Return one shared tool definition in the Chat Completions format."""
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": spec.input_schema,
        },
    }


TOOLS: list[ChatCompletionFunctionToolParam] = [
    _openai_tool(spec) for spec in datahub_tools.TOOL_SPECS
]

_client: openai.OpenAI | None = None


def _get_client() -> openai.OpenAI:
    """Return a shared OpenAI client, created on first use."""
    global _client
    if _client is None:
        _client = openai.OpenAI()
    return _client


def run_tool(name: str, arguments_json: str) -> str:
    """Run one tool call and return its result as a JSON string.

    Bad JSON or arguments are reported back to the model as an error result
    rather than raised, so it can correct itself on the next round. Links
    stay relative, since the answer is shown on the site itself.
    """
    try:
        arguments = json.loads(arguments_json or "{}")
    except ValueError:
        result: dict = {"error": "Tool arguments must be valid JSON."}
    else:
        result = datahub_tools.run_tool(name, arguments)
    return json.dumps(result, default=str)


def _build_messages(history: list[dict], question: str):
    """Turn the text-only history plus the new question into API messages."""
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]
    turns: list[ChatCompletionMessageParam] = []
    for turn in history[-MAX_HISTORY_MESSAGES:]:
        content = str(turn.get("content") or "")
        if not content:
            continue
        if turn.get("role") == "user":
            turns.append({"role": "user", "content": content})
        elif turn.get("role") == "assistant":
            turns.append({"role": "assistant", "content": content})
    # Trimming can leave an assistant turn first; start with a question.
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    messages.extend(turns)
    messages.append({"role": "user", "content": question})
    return messages


def _complete(messages, model: str, allow_tools: bool):
    """Make one Chat Completions request and return its first choice."""
    response = _get_client().chat.completions.create(
        model=model,
        messages=messages,
        tools=TOOLS,
        # On the last round tools are switched off so the model has to
        # answer with what it has found instead of searching again.
        tool_choice="auto" if allow_tools else "none",
    )
    return response.choices[0]


def _run_conversation(messages, model: str) -> str:
    """Run the tool loop until the model answers; return its reply."""
    for iteration in range(MAX_TOOL_ITERATIONS + 1):
        choice = _complete(messages, model, iteration < MAX_TOOL_ITERATIONS)
        message = choice.message
        if message.refusal or choice.finish_reason == "content_filter":
            return REFUSAL_MESSAGE
        tool_calls = [
            call for call in message.tool_calls or [] if call.type == "function"
        ]
        if not tool_calls:
            if choice.finish_reason == "length":
                logger.warning("Data chat reply hit the token limit")
            return (message.content or "").strip() or INCOMPLETE_MESSAGE
        messages.append(
            {
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in tool_calls
                ],
            }
        )
        for call in tool_calls:
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": run_tool(call.function.name, call.function.arguments),
                }
            )
    return INCOMPLETE_MESSAGE


def answer_question(history: list[dict], question: str) -> str:
    """Answer a question about the data, given earlier text-only turns.

    Args:
        history: Earlier turns as [{"role": "user"|"assistant", "content": str}].
        question: The new user question.

    Returns:
        The assistant's reply as Markdown. API failures are turned into a
        short user-facing message rather than raised, so the page never
        shows a stack trace.
    """
    # Without a key the SDK raises when the client is created; check up
    # front and answer politely instead.
    if not os.environ.get(API_KEY_ENV):
        return NOT_CONFIGURED_MESSAGE
    model = os.environ.get(MODEL_ENV) or DEFAULT_MODEL
    messages = _build_messages(history, question)
    try:
        return _run_conversation(messages, model)
    except (openai.AuthenticationError, openai.PermissionDeniedError):
        logger.exception("OpenAI rejected the API key")
        return NOT_CONFIGURED_MESSAGE
    except openai.RateLimitError:
        # Also raised when the account is out of credit (insufficient_quota).
        logger.warning("OpenAI rate limit or quota hit")
        return BUSY_MESSAGE
    except openai.APIConnectionError:
        logger.exception("Could not reach the OpenAI API")
        return UNREACHABLE_MESSAGE
    except openai.APIError:
        logger.exception("OpenAI API error")
        return ERROR_MESSAGE
