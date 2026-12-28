"""Tests for components/chat_assistant.py with the OpenAI client mocked."""

import json
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx2
import openai
import pytest

from components import chat_assistant
from db import chat_tools


def _choice(content=None, tool_calls=None, finish_reason="stop", refusal=None):
    """Build a minimal Chat Completions choice."""
    return SimpleNamespace(
        finish_reason=finish_reason,
        message=SimpleNamespace(
            content=content, tool_calls=tool_calls, refusal=refusal
        ),
    )


def _tool_call(call_id, name, arguments):
    """Build a minimal function tool call with JSON-encoded arguments."""
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _install_fake_client(monkeypatch, replies):
    """Patch the client to return `replies` in order (or raise one).

    Returns the list of kwargs each request was made with; messages are
    copied because the assistant keeps appending to the same list.
    """
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    requests = []
    remaining = list(replies)

    def create(**kwargs):
        requests.append({**kwargs, "messages": list(kwargs["messages"])})
        reply = remaining.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[reply])

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setattr(chat_assistant, "_get_client", lambda: client)
    return requests


def _status_error(error_class, status):
    """Build an OpenAI status error as the SDK would raise it."""
    request = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx2.Response(status, request=request)
    return error_class("error", response=response, body=None)


def test_returns_reply_text_and_sends_question_last(monkeypatch):
    """The system prompt comes first and the new question last."""
    requests = _install_fake_client(monkeypatch, [_choice("Two datasets.")])
    history = [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
    ]

    reply = chat_assistant.answer_question(history, "Which datasets have females?")

    assert reply == "Two datasets."
    sent = requests[0]
    assert sent["model"] == chat_assistant.DEFAULT_MODEL
    assert sent["messages"][0]["role"] == "system"
    assert sent["messages"][-1] == {
        "role": "user",
        "content": "Which datasets have females?",
    }
    assert len(sent["messages"]) == 4


def test_model_can_be_overridden(monkeypatch):
    """OPENAI_MODEL picks a different model without a code change."""
    requests = _install_fake_client(monkeypatch, [_choice("ok")])
    monkeypatch.setenv("OPENAI_MODEL", "some-other-model")

    chat_assistant.answer_question([], "Which datasets?")

    assert requests[0]["model"] == "some-other-model"


def test_history_is_trimmed_and_starts_with_user(monkeypatch):
    """Old turns are dropped and a leading assistant turn is removed."""
    requests = _install_fake_client(monkeypatch, [_choice("ok")])
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"}
        for i in range(chat_assistant.MAX_HISTORY_MESSAGES + 5)
    ]

    chat_assistant.answer_question(history, "next")

    messages = requests[0]["messages"]
    assert messages[1]["role"] == "user"
    assert len(messages) <= chat_assistant.MAX_HISTORY_MESSAGES + 2


def test_tool_calls_are_run_and_results_sent_back(monkeypatch):
    """A tool call is dispatched and its result returned to the model."""
    call = _tool_call(
        "call_1", "analysis_link", {"datasets": ["prjna1"], "genes": None}
    )
    requests = _install_fake_client(
        monkeypatch,
        [_choice(tool_calls=[call], finish_reason="tool_calls"), _choice("Done.")],
    )

    reply = chat_assistant.answer_question([], "Plot Pkd1")

    assert reply == "Done."
    follow_up = requests[1]["messages"]
    assert follow_up[-2]["tool_calls"][0]["id"] == "call_1"
    assert follow_up[-1]["role"] == "tool"
    assert follow_up[-1]["tool_call_id"] == "call_1"
    assert json.loads(follow_up[-1]["content"]) == {"url": "/analysis?datasets=PRJNA1"}


def test_tool_loop_ends_with_tools_switched_off(monkeypatch):
    """After the last allowed round the model must answer without tools."""
    call = _tool_call("call_1", "analysis_link", {"datasets": []})
    looping = [
        _choice(tool_calls=[call], finish_reason="tool_calls")
        for _ in range(chat_assistant.MAX_TOOL_ITERATIONS)
    ]
    requests = _install_fake_client(monkeypatch, looping + [_choice("Final.")])

    reply = chat_assistant.answer_question([], "Search forever")

    assert reply == "Final."
    assert requests[-1]["tool_choice"] == "none"
    assert all(request["tool_choice"] == "auto" for request in requests[:-1])


def test_run_tool_reports_bad_arguments_to_the_model():
    """Bad JSON, unknown tools and unknown arguments become error results."""
    assert "error" in json.loads(chat_assistant.run_tool("analysis_link", "{not json"))
    assert "error" in json.loads(chat_assistant.run_tool("drop_tables", "{}"))
    unexpected = chat_assistant.run_tool("analysis_link", '{"datasets": [], "x": 1}')
    assert "error" in json.loads(unexpected)


def test_refusal_returns_polite_message(monkeypatch):
    """A refusal is not shown as an empty answer."""
    _install_fake_client(monkeypatch, [_choice(refusal="I can't help with that.")])

    reply = chat_assistant.answer_question([], "something off-topic")

    assert reply == chat_assistant.REFUSAL_MESSAGE


def test_empty_reply_returns_incomplete_message(monkeypatch):
    """An answer with no text tells the user to narrow the question."""
    _install_fake_client(monkeypatch, [_choice("", finish_reason="length")])

    reply = chat_assistant.answer_question([], "Everything about everything")

    assert reply == chat_assistant.INCOMPLETE_MESSAGE


def test_authentication_error_reports_missing_key(monkeypatch):
    """A rejected API key gives a configuration message, not a crash."""
    error = _status_error(openai.AuthenticationError, 401)
    _install_fake_client(monkeypatch, [error])

    reply = chat_assistant.answer_question([], "Which datasets?")

    assert reply == chat_assistant.NOT_CONFIGURED_MESSAGE


def test_rate_limit_reports_busy(monkeypatch):
    """Rate limits and exhausted quota ask the user to try again."""
    _install_fake_client(monkeypatch, [_status_error(openai.RateLimitError, 429)])

    reply = chat_assistant.answer_question([], "Which datasets?")

    assert reply == chat_assistant.BUSY_MESSAGE


def test_connection_error_reports_unreachable(monkeypatch):
    """A network failure gives a friendly message."""
    request = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")
    error = openai.APIConnectionError(request=request)
    _install_fake_client(monkeypatch, [error])

    reply = chat_assistant.answer_question([], "Which datasets?")

    assert reply == chat_assistant.UNREACHABLE_MESSAGE


def test_missing_key_reports_not_configured_without_calling_api(monkeypatch):
    """With no credentials the assistant answers politely instead of crashing."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    def fail():
        raise AssertionError("client should not be created without a key")

    monkeypatch.setattr(chat_assistant, "_get_client", fail)

    reply = chat_assistant.answer_question([], "Which datasets?")

    assert reply == chat_assistant.NOT_CONFIGURED_MESSAGE


def test_field_names_match_database_whitelist():
    """Tool schemas offer exactly the fields the database layer accepts."""
    assert set(chat_assistant.SAMPLE_FIELD_NAMES) == set(chat_tools.SAMPLE_FIELDS)


def test_every_tool_has_a_function():
    """Each tool offered to the model can be dispatched."""
    names = {tool["function"]["name"] for tool in chat_assistant.TOOLS}
    assert names == set(chat_assistant.TOOL_FUNCTIONS)
    assert "analysis_link" in names


def test_build_analysis_link_encodes_filters():
    """Analysis links are URL-encoded so Markdown links cannot break."""
    url = chat_assistant.build_analysis_link(
        [" prjna1 ", "PRJNA2", "prjna1"],
        genes=["Pkd1"],
        sample_type=["kidney (whole)"],
        min_age_days=30,
    )
    assert url == (
        "/analysis?gene=Pkd1&datasets=PRJNA1%2CPRJNA2"
        "&sample_type=kidney+%28whole%29&min_age_days=30"
    )
    assert " " not in url and "(" not in url
    assert chat_assistant.build_analysis_link([]) == "/analysis"


def test_build_analysis_link_lists_several_genes():
    """Several genes go in one comma list, deduplicated, in the given order."""
    url = chat_assistant.build_analysis_link(
        ["PRJNA1"], genes=["Pkd1", " Pkd2 ", "pkd1", "", "Lcn2"]
    )
    assert url == "/analysis?gene=Pkd1%2CPkd2%2CLcn2&datasets=PRJNA1"


def test_build_analysis_link_caps_genes_at_the_heatmap_limit():
    """A link never selects more genes than the heatmap can draw."""
    genes = [f"Gene{number}" for number in range(chat_assistant.MAX_LINK_GENES + 5)]
    url = chat_assistant.build_analysis_link(["PRJNA1"], genes=genes)
    listed = parse_qs(url.split("?", 1)[1])["gene"][0].split(",")
    assert listed == genes[: chat_assistant.MAX_LINK_GENES]


def test_prompt_asks_for_every_gene_in_the_link():
    """The model is told to pass all compared genes, not only the first."""
    prompt = chat_assistant.SYSTEM_PROMPT
    assert "pass every gene the answer compares or lists" in prompt
    tools = {tool["function"]["name"]: tool for tool in chat_assistant.TOOLS}
    assert "genes" in str(tools["analysis_link"])


def test_prompt_sends_gene_questions_to_expression_first():
    """A named gene is looked up by expression, not only as a model variant.

    Guards the prompt wording behind a reported bug: "What dataset for
    studying CFTR" filtered underlying_variant = CFTR, found nothing, and
    only offered the expression check as a follow-up.
    """
    prompt = chat_assistant.SYSTEM_PROMPT
    assert "call gene_expression_summary first" in prompt
    assert "do not offer the expression check as a follow-up" in prompt


def test_filter_example_is_not_a_gene_variant():
    """The filters example no longer teaches gene symbol -> underlying_variant."""
    description = str(chat_assistant._FILTERS_SCHEMA["description"])
    assert "underlying_variant" not in description
    assert '"tissue": "kidney"' in description


def test_prompt_keeps_field_names_out_of_answers():
    """Answers use plain words, not database field names."""
    prompt = chat_assistant.SYSTEM_PROMPT
    assert "never show field, tool or parameter names" in prompt
    assert '"PKD model gene"' in prompt


def test_prompt_asks_for_bold_lead_ins_not_headings():
    """Replies sit inside the home page, so headings would break its outline."""
    assert "Do not use Markdown headings" in chat_assistant.SYSTEM_PROMPT


# --- Analysis links never hide the datasets they name ------------------------

HUMAN, MOUSE = "PRJNA1225177", "PRJNA342113"
SPECIES = {HUMAN: "homo sapiens", MOUSE: "mus musculus"}
FEMALE_DATASETS = {MOUSE}


def _fake_matching(bioprojects, filters=None, min_age_days=None, max_age_days=None):
    """Stand-in for chat_tools.datasets_with_matching_samples.

    The human dataset is all Homo sapiens; only the mouse one has female
    samples; ages always match.
    """
    del min_age_days, max_age_days
    found = set()
    for bioproject in (b.strip().upper() for b in bioprojects):
        species = [v.lower() for v in (filters or {}).get("scientific_name", [])]
        sexes = [v.lower() for v in (filters or {}).get("sex", [])]
        if species and SPECIES[bioproject] not in species:
            continue
        if sexes and ("female" not in sexes or bioproject not in FEMALE_DATASETS):
            continue
        found.add(bioproject)
    return found


@pytest.fixture(name="fake_matching")
def fixture_fake_matching(monkeypatch):
    """Answer dataset-match checks without a database."""
    monkeypatch.setattr(chat_tools, "datasets_with_matching_samples", _fake_matching)


@pytest.mark.usefixtures("fake_matching")
def test_link_drops_species_filter_the_dataset_does_not_match():
    """The reported link: a human dataset with a mouse species filter."""
    result = chat_assistant.run_tool(
        "analysis_link",
        json.dumps(
            {
                "datasets": [HUMAN],
                "genes": ["AAMP"],
                "scientific_name": ["Mus musculus"],
            }
        ),
    )
    result = json.loads(result)
    assert result["url"] == f"/analysis?gene=AAMP&datasets={HUMAN}"
    assert "scientific_name" in result["note"]


@pytest.mark.usefixtures("fake_matching")
def test_link_keeps_filters_every_dataset_matches():
    """Matching filters stay, and there is no note."""
    result = chat_assistant._analysis_link(
        datasets=[HUMAN], genes=["AAMP"], scientific_name=["Homo sapiens"]
    )
    assert result == {
        "url": f"/analysis?gene=AAMP&datasets={HUMAN}&scientific_name=Homo+sapiens"
    }


@pytest.mark.usefixtures("fake_matching")
def test_link_drops_only_the_filter_that_hides_a_dataset():
    """With a human and a mouse dataset, the species filter goes; a filter
    both match is kept."""
    dropped = chat_assistant._filters_hiding_datasets(
        {
            "datasets": [HUMAN, MOUSE],
            "scientific_name": ["Mus musculus"],
            "min_age_days": 30,
        }
    )
    assert dropped == ["scientific_name"]


def test_link_without_filters_skips_the_database(monkeypatch):
    """No filters means nothing to check, so no query runs."""

    def fail(*_args, **_kwargs):
        raise AssertionError("queried the database")

    monkeypatch.setattr(chat_tools, "datasets_with_matching_samples", fail)
    assert chat_assistant._analysis_link(datasets=[HUMAN]) == {
        "url": f"/analysis?datasets={HUMAN}"
    }
