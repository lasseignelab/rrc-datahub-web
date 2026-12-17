// Move keyboard focus to the top of the page after an internal link (navbar,
// in-page links) opens a page, so the next Tab reaches the skip link.
//
// Dash swaps the page content without a reload, so focus would otherwise stay
// on the clicked link, after the skip link in the tab order (WCAG 2.4.1).
(function () {
  "use strict";

  // Fired by dcc.Link / dbc links after client-side navigation, including a
  // link to the page that is already open.
  window.addEventListener("_dashprivate_pushstate", function () {
    // Links to a section (/about#faq) are focused by anchor-scroll.js.
    if (window.location.hash) {
      return;
    }
    const pageTop = document.getElementById("page-top");
    if (pageTop) {
      pageTop.focus({ preventScroll: true });
    }
  });
})();
