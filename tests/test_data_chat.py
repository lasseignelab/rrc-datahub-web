"""Tests for the home-page chat box callbacks and layout (components/data_chat.py)."""

import time

import pytest
from dash import dcc, html, no_update
from dash.testing.wait import until
from selenium.webdriver.common.keys import Keys

from components import data_chat


def _find_all(node, component_type):
    """Return every component of the given type in a layout tree."""
    found = [node] if isinstance(node, component_type) else []
    children = getattr(node, "children", None)
    if children is None:
        return found
    if not isinstance(children, list):
        children = [children]
    for child in children:
        found.extend(_find_all(child, component_type))
    return found


def test_input_has_associated_label():
    """Accessibility: the chat input has a <label for=...> pointing at it."""
    labels = _find_all(data_chat.layout, html.Label)
    assert [
        label
        for label in labels
        if getattr(label, "htmlFor", None) == "data-chat-input"
    ]


def test_log_and_status_are_announced():
    """Accessibility: replies and progress are exposed to screen readers."""
    divs = {
        getattr(div, "id", None): div for div in _find_all(data_chat.layout, html.Div)
    }
    assert getattr(divs["data-chat-log"], "role", None) == "log"
    assert getattr(divs["data-chat-status"], "role", None) == "status"
    # Read out, but not shown under the chat box.
    assert "visually-hidden" in divs["data-chat-status"].className.split()


def test_submit_appends_question_and_clears_input():
    """A typed question is added to history, marked pending, input cleared."""
    history, pending, value, queue = data_chat.submit_question(
        1, "  Which genes?  ", [], None, []
    )
    assert history == [{"role": "user", "content": "Which genes?"}]
    assert pending == "Which genes?"
    assert value == ""
    assert queue is no_update


def test_submit_ignores_blank_input():
    """Pressing Enter or Ask with nothing typed does nothing."""
    assert data_chat.submit_question(1, "   ", [], None, []) == (
        no_update,
        no_update,
        no_update,
        no_update,
    )


def test_submit_queues_a_question_asked_during_an_answer():
    """Enter while an answer is on its way queues the question and clears it."""
    history, pending, value, queue = data_chat.submit_question(
        2, "Next?", [{"role": "user", "content": "First?"}], "First?", ["A?"]
    )
    assert history is no_update and pending is no_update
    assert value == ""
    assert queue == ["A?", "Next?"]


def test_ask_next_queued_sends_the_oldest_question_after_an_answer():
    """When the answer arrives, the first queued question becomes pending."""
    earlier = [
        {"role": "user", "content": "First?"},
        {"role": "assistant", "content": "One."},
    ]
    history, pending, queue = data_chat.ask_next_queued(
        1, earlier, None, ["Second?", "Third?"]
    )
    assert history == earlier + [{"role": "user", "content": "Second?"}]
    assert pending == "Second?"
    assert queue == ["Third?"]


def test_ask_next_queued_waits_while_an_answer_is_on_its_way():
    """Nothing is sent while a question is still pending or the queue is empty."""
    nothing = (no_update, no_update, no_update)
    assert data_chat.ask_next_queued(1, [], "First?", ["Second?"]) == nothing
    assert data_chat.ask_next_queued(1, [], None, []) == nothing


def test_render_queue_shows_waiting_questions():
    """Queued questions are listed; line and timer are off when there are none."""
    assert data_chat.render_queue([]) == ("", True, True)
    text, hidden, timer_disabled = data_chat.render_queue(["Second?", "Third?"])
    assert hidden is False and timer_disabled is False
    assert "Second?" in text and "Third?" in text


def test_answer_pending_passes_earlier_turns_and_appends_reply(monkeypatch):
    """The pending question is answered with only the prior turns as context."""
    seen = {}

    def fake_answer(history, question):
        seen["history"] = history
        seen["question"] = question
        return "Answer."

    monkeypatch.setattr(data_chat, "answer_question", fake_answer)
    history = [
        {"role": "user", "content": "First?"},
        {"role": "assistant", "content": "One."},
        {"role": "user", "content": "Second?"},
    ]

    new_history, pending = data_chat.answer_pending("Second?", history)

    assert seen["question"] == "Second?"
    assert seen["history"] == history[:-1]
    assert new_history[-1] == {"role": "assistant", "content": "Answer."}
    assert pending is None


def test_answer_pending_always_finishes_the_question(monkeypatch):
    """An unexpected error still clears pending, so the queue keeps moving."""

    def broken_answer(_history, _question):
        raise RuntimeError("database went away")

    monkeypatch.setattr(data_chat, "answer_question", broken_answer)
    history = [{"role": "user", "content": "First?"}]

    new_history, pending = data_chat.answer_pending("First?", history)

    assert new_history[-1] == {"role": "assistant", "content": data_chat.ERROR_REPLY}
    assert pending is None


def test_render_log_hides_empty_log_and_renders_markdown_replies():
    """The log and disclaimer are hidden until used; replies are Markdown."""
    children, class_name, disclaimer_hidden, new_hidden = data_chat.render_log([])
    assert children == []
    assert "data-chat-log-empty" in class_name
    assert disclaimer_hidden is True
    assert new_hidden is True

    children, class_name, disclaimer_hidden, new_hidden = data_chat.render_log(
        [
            {"role": "user", "content": "Q"},
            {"role": "assistant", "content": "**A**"},
        ]
    )
    assert len(children) == 2
    assert "data-chat-log-empty" not in class_name
    assert disclaimer_hidden is False
    assert new_hidden is False
    assert _find_all(children[1], dcc.Markdown)


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("### Best overall options\n- PRJNA1", "**Best overall options**\n- PRJNA1"),
        ("# Title #\ntext", "**Title**\ntext"),
        ("## ", ""),
        ("Summary\n===\nmore", "**Summary**\nmore"),
        ("Summary\n---\nmore", "**Summary**\n\n---\nmore"),
    ],
)
def test_headings_as_bold_converts_headings(reply, expected):
    """Markdown headings in a reply become bold lines."""
    assert data_chat.headings_as_bold(reply) == expected


@pytest.mark.parametrize(
    "reply",
    [
        "#hashtag and ####### seven hashes",
        "```\n# a code comment\n```",
        "    # indented code",
        "text\n\n---\n\nmore",  # horizontal rule
        "- item\n---",  # rule after a list, not a heading
        "| a | b |\n|---|---|\n| 1 | 2 |",  # table
    ],
)
def test_headings_as_bold_leaves_other_markdown_alone(reply):
    """Only headings change; code, rules, lists and tables are kept."""
    assert data_chat.headings_as_bold(reply) == reply


def test_reply_headings_do_not_reach_the_page_outline(dash_duo, monkeypatch):
    """A reply with headings adds no h1-h6 to the home page (axe
    heading-order: the page's only heading before the chat is its H1)."""
    from app import app

    monkeypatch.setattr(
        data_chat,
        "answer_question",
        lambda _history, _question: "### Best overall options\n\n- PRJNA1\n\n"
        "## More\n\nText",
    )
    dash_duo.start_server(app)
    box = dash_duo.wait_for_element("#data-chat-input")
    box.send_keys("Which datasets?", Keys.ENTER)
    dash_duo.wait_for_contains_text(
        ".data-chat-assistant", "Best overall options", timeout=10
    )
    assert not dash_duo.find_elements(
        ".data-chat-log h1, .data-chat-log h2, .data-chat-log h3, "
        ".data-chat-log h4, .data-chat-log h5, .data-chat-log h6"
    )
    assert dash_duo.find_element(".data-chat-assistant strong").text == (
        "Best overall options"
    )


def test_render_log_shows_searching_message_while_pending():
    """A pending question gets a searching message at the bottom of the
    log, which the answer replaces."""
    question = [{"role": "user", "content": "Q"}]
    children, _, _, _ = data_chat.render_log(question, "Q")
    assert len(children) == 2
    assert "data-chat-searching" in children[-1].className
    assert data_chat.SEARCHING_MESSAGE in str(children[-1])

    answered = question + [{"role": "assistant", "content": "A"}]
    children, _, _, _ = data_chat.render_log(answered, None)
    assert len(children) == 2
    assert "data-chat-searching" not in children[-1].className


def test_searching_message_is_replaced_by_the_answer(dash_duo, monkeypatch):
    """While waiting, the log ends with the searching message; then the
    answer takes its place and the status line stays empty."""
    from app import app

    def slow_answer(_history, question):
        time.sleep(1.5)
        return f"Answer to {question}"

    monkeypatch.setattr(data_chat, "answer_question", slow_answer)
    dash_duo.start_server(app)

    box = dash_duo.wait_for_element("#data-chat-input")
    box.send_keys("Which datasets?", Keys.ENTER)
    dash_duo.wait_for_contains_text(
        ".data-chat-message:last-child", "Searching the data"
    )
    assert dash_duo.find_element("#data-chat-status").text == ""

    dash_duo.wait_for_contains_text(
        ".data-chat-message:last-child", "Answer to Which datasets?", timeout=10
    )
    assert not dash_duo.find_elements(".data-chat-searching")
    assert len(dash_duo.find_elements(".data-chat-message")) == 2


def test_home_page_renders_chat_box(dash_duo):
    """The chat box replaces the gene search box on the home page."""
    from app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_element("#data-chat-input")
    assert not dash_duo.find_elements("#gene-search-input")
    # Enter or the up-arrow Ask button sends the question; the old Ask
    # button next to the field is gone.
    assert not dash_duo.find_elements("#data-chat-submit")
    dash_duo.wait_for_text_to_equal(
        "#data-chat-input-hint", "Press Enter to ask, or Shift+Enter for a new line."
    )


def test_history_is_kept_for_the_tab_but_pending_is_not():
    """The conversation persists per tab; the in-flight flag never does."""
    stores = {
        getattr(store, "id", None): store
        for store in _find_all(data_chat.layout, dcc.Store)
    }
    assert stores["data-chat-history"].storage_type == "session"
    assert getattr(stores["data-chat-pending"], "storage_type", "memory") == "memory"


def test_conversation_survives_a_page_reload(dash_duo, monkeypatch):
    """A reload in the same tab shows the earlier conversation again."""
    from app import app

    monkeypatch.setattr(
        data_chat, "answer_question", lambda history, question: "Saved answer."
    )
    dash_duo.start_server(app)
    # Enter submits the question (n_submit); a click on the button can be
    # intercepted while the page is still laying out.
    dash_duo.wait_for_element("#data-chat-input").send_keys(
        "Which datasets?", Keys.ENTER
    )
    dash_duo.wait_for_contains_text("#data-chat-log", "Saved answer.")

    dash_duo.driver.refresh()

    dash_duo.wait_for_contains_text("#data-chat-log", "Which datasets?")
    dash_duo.wait_for_contains_text("#data-chat-log", "Saved answer.")


# Distance (px) from the top of the log's visible area to the top of the last
# element matching a selector; 0 means it sits at the top of the box.
_OFFSET_IN_LOG_JS = """
var log = document.getElementById("data-chat-log");
var items = log.querySelectorAll(arguments[0]);
var item = items[items.length - 1];
return item.getBoundingClientRect().top - log.getBoundingClientRect().top;
"""


def _ask(dash_duo, question, expected_count):
    """Type a question, press Enter and wait for its answer to be drawn."""
    dash_duo.wait_for_element("#data-chat-input").send_keys(question, Keys.ENTER)
    until(
        lambda: len(dash_duo.find_elements(".data-chat-message")) == expected_count,
        timeout=10,
    )


def test_ask_button_is_an_up_arrow_with_a_name():
    """The icon-only Ask button is named for screen readers."""
    button = _find_by_id(data_chat.layout, "data-chat-ask")
    assert button is not None
    assert button.to_plotly_json()["props"]["aria-label"] == "Ask"
    assert button.type == "button"
    icon = button.children
    assert "bi-arrow-up" in icon.className
    assert icon.to_plotly_json()["props"]["aria-hidden"] == "true"


def test_ask_button_sends_the_question(dash_duo, monkeypatch):
    """Clicking the arrow asks, clears the field and refocuses it."""
    from app import app

    monkeypatch.setattr(data_chat, "answer_question", lambda h, q: "An answer.")
    dash_duo.start_server(app)
    field = dash_duo.wait_for_element("#data-chat-input")
    field.send_keys("Which datasets?")
    button = dash_duo.find_element("#data-chat-ask")
    assert button.accessible_name == "Ask"

    # Inside the field's right edge, level with its bottom.
    field_box, button_box = dash_duo.driver.execute_script(
        "return ['data-chat-input', 'data-chat-ask'].map(function (id) {"
        "  return document.getElementById(id).getBoundingClientRect(); });"
    )
    assert field_box["left"] < button_box["left"]
    assert button_box["right"] <= field_box["right"]
    assert field_box["top"] < button_box["top"]
    assert button_box["bottom"] <= field_box["bottom"]

    button.click()
    until(lambda: len(dash_duo.find_elements(".data-chat-message")) == 2, 10)
    assert dash_duo.find_elements(".data-chat-user")[0].text.endswith("Which datasets?")
    until(lambda: field.get_attribute("value") == "", 5)
    assert (
        dash_duo.driver.execute_script("return document.activeElement.id")
        == "data-chat-input"
    )


def _offset_in_log(dash_duo, selector):
    """Return how far below the top of the log box the element sits."""
    return dash_duo.driver.execute_script(_OFFSET_IN_LOG_JS, selector)


def test_long_answer_is_scrolled_to_its_start(dash_duo, monkeypatch):
    """A long new answer is shown from its first line, not its end."""
    from app import app

    long_answer = "\n\n".join(f"Line {number}" for number in range(40))
    monkeypatch.setattr(data_chat, "answer_question", lambda h, q: long_answer)
    dash_duo.start_server(app)

    _ask(dash_duo, "First?", 2)
    _ask(dash_duo, "Second?", 4)

    until(
        lambda: 0 <= _offset_in_log(dash_duo, ".data-chat-assistant") <= 20,
        timeout=5,
    )


def test_newest_question_and_short_answer_are_in_view(dash_duo, monkeypatch):
    """After many short exchanges the newest question and answer are visible."""
    from app import app

    monkeypatch.setattr(data_chat, "answer_question", lambda h, q: f"Answer to {q}")
    dash_duo.start_server(app)

    for number in range(1, 9):
        _ask(dash_duo, f"Question {number}?", number * 2)

    def newest_exchange_visible():
        """True when the last question and answer are both inside the box."""
        return dash_duo.driver.execute_script("""
            var log = document.getElementById("data-chat-log");
            var box = log.getBoundingClientRect();
            var q = log.querySelectorAll(".data-chat-user");
            var a = log.querySelectorAll(".data-chat-assistant");
            var top = q[q.length - 1].getBoundingClientRect().top;
            var bottom = a[a.length - 1].getBoundingClientRect().bottom;
            return log.scrollTop > 0 && top >= box.top && bottom <= box.bottom;
            """)

    until(newest_exchange_visible, timeout=5)


def test_first_answer_scrolls_on_a_slow_browser(dash_duo, monkeypatch):
    """A slow first answer with a Markdown table is still scrolled into view.

    The Markdown component loads on demand and a slow machine draws it late;
    scrolling must wait for the drawn answer, not the Dash update.
    """
    from app import app

    rows = "\n".join(f"| PRJNA{number} | {number} |" for number in range(25))
    answer = f"Several datasets match.\n\n| Dataset | Samples |\n|---|---|\n{rows}"

    def slow_answer(_history, _question):
        time.sleep(1)
        return answer

    monkeypatch.setattr(data_chat, "answer_question", slow_answer)
    dash_duo.start_server(app)
    dash_duo.driver.execute_cdp_cmd("Emulation.setCPUThrottlingRate", {"rate": 6})

    _ask(dash_duo, "Which datasets?", 2)

    until(
        lambda: 0 <= _offset_in_log(dash_duo, ".data-chat-assistant") <= 20,
        timeout=5,
    )


def test_results_come_before_the_question_box():
    """The conversation is shown above the question field, as in a chat."""
    ids_in_order = [
        getattr(child, "id", None) or getattr(child, "className", None)
        for child in data_chat.layout.children
    ]
    # The log sits in data-chat-log-area with the New chat button.
    assert ids_in_order.index("data-chat-log-area") < ids_in_order.index(
        "data-chat-form"
    )


def test_answer_keeps_log_and_question_box_on_screen(dash_duo, monkeypatch):
    """After an answer the page shows the log's top and the question field."""
    from app import app

    monkeypatch.setattr(data_chat, "answer_question", lambda h, q: "Short answer.")
    dash_duo.start_server(app)
    dash_duo.driver.set_window_size(1200, 900)

    _ask(dash_duo, "Which datasets?", 2)

    def chat_on_screen():
        """True when the log's top and the input's bottom are in the window."""
        return dash_duo.driver.execute_script("""
            var log = document.getElementById("data-chat-log");
            var input = document.getElementById("data-chat-input");
            return log.getBoundingClientRect().top >= 0
                && input.getBoundingClientRect().bottom <= window.innerHeight;
            """)

    until(chat_on_screen, timeout=5)


def test_disclaimer_sits_right_under_the_answers_and_starts_hidden():
    """The AI disclaimer follows the log directly and is hidden at first."""
    children = data_chat.layout.children
    ids = [getattr(child, "id", None) for child in children]
    # The log is the last thing in data-chat-log-area, after the New chat
    # button, so the disclaimer comes right after the area.
    log_index = [getattr(child, "className", None) for child in children].index(
        "data-chat-log-area"
    )
    assert children[log_index].children[-1].id == "data-chat-log"
    assert ids[log_index + 1] == "data-chat-disclaimer"
    assert children[log_index + 1].hidden is True


def test_enter_during_an_answer_is_answered_next(dash_duo, monkeypatch):
    """Typing ahead and pressing Enter while waiting still gets an answer."""
    from app import app

    def slow_answer(_history, question):
        time.sleep(1.5)
        return f"Answer to {question}"

    monkeypatch.setattr(data_chat, "answer_question", slow_answer)
    dash_duo.start_server(app)

    box = dash_duo.wait_for_element("#data-chat-input")
    box.send_keys("First?", Keys.ENTER)
    dash_duo.wait_for_contains_text("#data-chat-log", "First?")
    box.send_keys("Second?", Keys.ENTER)
    dash_duo.wait_for_contains_text("#data-chat-queued", "Second?")

    dash_duo.wait_for_contains_text("#data-chat-log", "Answer to Second?", timeout=10)
    answers = [
        element.text for element in dash_duo.find_elements(".data-chat-assistant")
    ]
    assert [answer.splitlines()[-1] for answer in answers] == [
        "Answer to First?",
        "Answer to Second?",
    ]
    assert not dash_duo.find_element("#data-chat-queued").is_displayed()


def test_new_chat_clears_history_queue_and_pending():
    """Starting over empties the conversation, the queue and any stuck question."""
    history, queue, pending, status = data_chat.start_new_conversation(1, "Stuck?")
    assert history == [] and queue == [] and pending is None
    assert status == "Started a new chat."
    # With nothing pending, pending is left alone.
    assert data_chat.start_new_conversation(1, None)[2] is no_update


def _find_by_id(component, component_id):
    """Return the component with this id in a Dash layout tree, or None."""
    if getattr(component, "id", None) == component_id:
        return component
    children = getattr(component, "children", None)
    if not isinstance(children, (list, tuple)):
        children = [children]
    for child in children:
        if hasattr(child, "to_plotly_json"):
            found = _find_by_id(child, component_id)
            if found is not None:
                return found
    return None


def test_new_chat_button_has_a_pen_icon_and_text():
    """The button shows a decorative pen icon next to its visible name."""
    button = _find_by_id(data_chat.layout, "data-chat-new")
    assert button is not None
    icon, label = button.children
    assert isinstance(icon, html.I)
    assert "bi-pencil-square" in icon.className
    assert icon.to_plotly_json()["props"]["aria-hidden"] == "true"
    assert label == "New chat"


def test_new_chat_button_comes_before_the_log():
    """The button is with the answers, not by the question field."""
    area = next(
        child
        for child in data_chat.layout.children
        if getattr(child, "className", "") == "data-chat-log-area"
    )
    toolbar, log = area.children
    assert _find_by_id(toolbar, "data-chat-new") is not None
    assert log.id == "data-chat-log"
    form = next(
        child
        for child in data_chat.layout.children
        if getattr(child, "className", "") == "data-chat-form"
    )
    assert _find_by_id(form, "data-chat-new") is None


def _boxes(dash_duo):
    """Return the New chat button's and the log's boxes in the window."""
    return dash_duo.driver.execute_script(
        "return ['data-chat-new', 'data-chat-log'].map(function (id) {"
        "  return document.getElementById(id).getBoundingClientRect(); });"
    )


def test_new_chat_button_placement(dash_duo, monkeypatch):
    """At the card's left, level with the log's top, when there is room;
    above the log otherwise."""
    from app import app

    monkeypatch.setattr(data_chat, "answer_question", lambda h, q: "An answer.")
    dash_duo.start_server(app)
    dash_duo.driver.set_window_size(1300, 900)
    _ask(dash_duo, "Which datasets?", 2)
    new_button = dash_duo.find_element("#data-chat-new")
    until(new_button.is_displayed, timeout=5)
    assert new_button.accessible_name == "New chat"

    button_box, log_box = _boxes(dash_duo)
    assert button_box["right"] <= log_box["left"]
    assert abs(button_box["top"] - log_box["top"]) < 2
    # Near the chat card's left edge (16px in from its 1px border).
    card_left = dash_duo.driver.execute_script(
        "return document.querySelector('.hero-section')"
        ".getBoundingClientRect().left;"
    )
    assert abs(button_box["left"] - card_left - 17) < 2

    # A phone-width window has no room beside the chat.
    dash_duo.driver.set_window_size(400, 900)
    until(lambda: _boxes(dash_duo)[0]["bottom"] <= _boxes(dash_duo)[1]["top"], 5)
    button_box, log_box = _boxes(dash_duo)
    assert abs(button_box["left"] - log_box["left"]) < 2


def test_new_chat_button_clears_the_chat(dash_duo, monkeypatch):
    """The button appears with a conversation, clears it, and refocuses."""
    from app import app

    monkeypatch.setattr(data_chat, "answer_question", lambda h, q: "An answer.")
    dash_duo.start_server(app)
    assert not dash_duo.find_element("#data-chat-new").is_displayed()

    _ask(dash_duo, "Which datasets?", 2)
    new_button = dash_duo.find_element("#data-chat-new")
    until(new_button.is_displayed, timeout=5)
    # Pressed from the keyboard: a mouse click can land while the page is
    # still smooth-scrolling the chat into view.
    new_button.send_keys(Keys.ENTER)

    until(lambda: not dash_duo.find_elements(".data-chat-message"), timeout=5)
    until(lambda: not new_button.is_displayed(), timeout=5)
    assert not dash_duo.find_element("#data-chat-log").is_displayed()
    # Announced to screen readers but hidden from view, so read the text
    # from the page rather than what Selenium sees.
    status = dash_duo.find_element("#data-chat-status")
    until(lambda: status.get_attribute("textContent") == "Started a new chat.", 5)
    assert status.size["height"] <= 1
    assert (
        dash_duo.driver.execute_script("return document.activeElement.id")
        == "data-chat-input"
    )

    # Cleared for good: a reload doesn't bring the old conversation back.
    dash_duo.driver.refresh()
    dash_duo.wait_for_element("#data-chat-input")
    assert not dash_duo.find_elements(".data-chat-message")


def _field_height(dash_duo):
    """Return the question field's rendered height in pixels."""
    return dash_duo.driver.execute_script(
        'return document.getElementById("data-chat-input").offsetHeight;'
    )


def test_question_field_grows_and_shift_enter_adds_a_line(dash_duo, monkeypatch):
    """Shift+Enter adds lines and grows the field; Enter asks and shrinks it."""
    from app import app

    asked = []

    def record(_history, question):
        asked.append(question)
        return "An answer."

    monkeypatch.setattr(data_chat, "answer_question", record)
    dash_duo.start_server(app)
    field = dash_duo.wait_for_element("#data-chat-input")
    until(lambda: _field_height(dash_duo) > 0, timeout=5)
    one_line = _field_height(dash_duo)

    field.send_keys("Which datasets")
    for line in ("include female mice", "and male mice?"):
        field.send_keys(Keys.SHIFT, Keys.ENTER, Keys.SHIFT, line)
    until(lambda: _field_height(dash_duo) > one_line * 2, timeout=5)
    assert not dash_duo.find_elements(".data-chat-message")

    field.send_keys(Keys.ENTER)
    dash_duo.wait_for_contains_text("#data-chat-log", "An answer.")
    assert asked == ["Which datasets\ninclude female mice\nand male mice?"]
    question = dash_duo.find_element(".data-chat-user p")
    assert question.text == "Which datasets\ninclude female mice\nand male mice?"
    until(lambda: _field_height(dash_duo) == one_line, timeout=5)


def test_question_field_describes_its_keys():
    """Screen readers are told how Enter and Shift+Enter behave."""
    paragraphs = {
        getattr(paragraph, "id", None): paragraph
        for paragraph in _find_all(data_chat.layout, html.P)
    }
    hint = paragraphs["data-chat-input-hint"]
    assert "Enter" in hint.children and "Shift" in hint.children


def test_question_field_turns_off_writing_assistants(dash_duo):
    """Grammarly and LanguageTool are told to leave the question field alone."""
    from app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_element("#data-chat-input")
    expected = {
        "data-gramm": "false",
        "data-gramm_editor": "false",
        "data-enable-grammarly": "false",
        "data-lt-active": "false",
    }

    def field_attributes():
        field = dash_duo.find_element("#data-chat-input")
        return {name: field.get_attribute(name) for name in expected}

    until(lambda: field_attributes() == expected, timeout=5)


def test_question_field_is_linked_to_its_hint(dash_duo):
    """The hint is attached to the field with aria-describedby."""
    from app import app

    dash_duo.start_server(app)
    dash_duo.wait_for_element("#data-chat-input")
    until(
        lambda: dash_duo.find_element("#data-chat-input").get_attribute(
            "aria-describedby"
        )
        == "data-chat-input-hint",
        timeout=5,
    )
