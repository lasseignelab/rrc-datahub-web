// Question field of the home-page data chat (#data-chat-input, a textarea in
// components/data_chat.py):
//
// - Grows with its text, one line at first, up to MAX_HEIGHT_PX, then scrolls.
// - Enter, or the Ask (up arrow) button at the field's right edge, asks the
//   question: it sets the data-chat-send store to a fresh timestamp, which
//   starts submit_question(). Shift+Enter adds a new line. Enter while an input method is composing
//   text (e.g. Japanese or Chinese) is left alone so it can finish the
//   character.
// - Links the "Press Enter to ask" hint with aria-describedby, and turns off
//   writing-assistant extensions (Grammarly, LanguageTool), whose buttons
//   and underlines would sit on top of the question text. dcc.Textarea has
//   no props for these attributes. The browser's own spell check stays on.
//
// Listeners are attached to the document, so they keep working when Dash
// re-creates the field after navigating between pages.
(function () {
    "use strict";

    var FIELD_ID = "data-chat-input";
    var ASK_ID = "data-chat-ask";
    var HINT_ID = "data-chat-input-hint";
    var SEND_STORE_ID = "data-chat-send";
    var MAX_HEIGHT_PX = 200;
    // Attributes that tell writing-assistant extensions to leave the field
    // alone; they read them when the field gets focus.
    var NO_WRITING_ASSISTANT = {
        "data-gramm": "false",
        "data-gramm_editor": "false",
        "data-enable-grammarly": "false",
        "data-lt-active": "false",
    };
    // How long to watch for the server clearing the field after a question
    // is sent, so the box shrinks back to one line.
    var CLEAR_WATCH_MS = 10000;

    function resize(field) {
        // Reset first so the box can shrink as well as grow.
        field.style.height = "auto";
        var height = Math.min(field.scrollHeight + 2, MAX_HEIGHT_PX);
        field.style.height = height + "px";
        field.style.overflowY = field.scrollHeight + 2 > MAX_HEIGHT_PX
            ? "auto" : "hidden";
    }

    // Dash clears the field when the answer request is accepted; that
    // change does not fire an input event, so watch for it briefly.
    function shrinkWhenCleared(field) {
        var started = Date.now();
        var sentValue = field.value;
        var timer = window.setInterval(function () {
            var current = document.getElementById(FIELD_ID);
            if (!current || Date.now() - started > CLEAR_WATCH_MS) {
                window.clearInterval(timer);
                return;
            }
            if (current.value !== sentValue) {
                resize(current);
                window.clearInterval(timer);
            }
        }, 100);
    }

    document.addEventListener("input", function (event) {
        if (event.target && event.target.id === FIELD_ID) {
            resize(event.target);
        }
    });

    // Ask the question in the field (from Enter or the Ask button).
    function send(field) {
        var clientside = window.dash_clientside;
        if (clientside && clientside.set_props) {
            clientside.set_props(SEND_STORE_ID, {data: Date.now()});
            shrinkWhenCleared(field);
            // Count the question, never its text (assets/analytics_events.js).
            if (field.value.trim() && typeof window.datahubTrack === "function") {
                window.datahubTrack("chat_question");
            }
        }
    }

    document.addEventListener("keydown", function (event) {
        var field = event.target;
        if (!field || field.id !== FIELD_ID || event.key !== "Enter") {
            return;
        }
        if (event.shiftKey || event.isComposing || event.keyCode === 229) {
            return;
        }
        event.preventDefault();
        send(field);
    });

    // A click, or Enter or Space on the focused button (both fire click).
    document.addEventListener("click", function (event) {
        var button = event.target && event.target.closest &&
            event.target.closest("#" + ASK_ID);
        var field = document.getElementById(FIELD_ID);
        if (!button || !field) { return; }
        send(field);
        // Back to the field, ready for the next question, as after Enter.
        field.focus();
    });

    function turnOffWritingAssistants(field) {
        Object.keys(NO_WRITING_ASSISTANT).forEach(function (name) {
            if (field.getAttribute(name) !== NO_WRITING_ASSISTANT[name]) {
                field.setAttribute(name, NO_WRITING_ASSISTANT[name]);
            }
        });
    }

    // Runs whenever the page changes, so a field Dash re-creates is set up
    // again before it can get focus.
    function prepareField() {
        var field = document.getElementById(FIELD_ID);
        if (field) { turnOffWritingAssistants(field); }
        if (field && document.getElementById(HINT_ID) &&
                field.getAttribute("aria-describedby") !== HINT_ID) {
            field.setAttribute("aria-describedby", HINT_ID);
            resize(field);
        }
    }

    function start() {
        new MutationObserver(prepareField).observe(document.body, {
            childList: true,
            subtree: true,
        });
        prepareField();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
})();
