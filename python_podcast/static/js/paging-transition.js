// No view transition for list paging while the list shows a Podlove player.
(function () {
  function asElement(value) {
    return value instanceof Element ? value : null;
  }

  function targetsPagingArea(event) {
    var detail = event && event.detail ? event.detail : {};
    var target = asElement(detail.target);
    if (target && target.id === "paging-area") {
      return true;
    }
    var elt = asElement(detail.elt);
    return !!(elt && elt.id === "paging-area");
  }

  document.addEventListener("htmx:beforeTransition", function (event) {
    if (!targetsPagingArea(event)) {
      return;
    }
    var pagingArea = document.querySelector("#paging-area");
    if (!pagingArea) {
      return;
    }
    if (pagingArea.querySelector("podlove-player")) {
      event.preventDefault();
    }
  });
})();
