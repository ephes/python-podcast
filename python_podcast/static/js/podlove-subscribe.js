// Subscribe page: hand the podcast data to the Podlove Subscribe Button and open its popup from our own link.
(function() {
  window.podcastData = JSON.parse(document.getElementById("podlove-subscribe-data").textContent);

  var trigger = document.getElementById("podlove-subscribe-trigger");
  var container = document.querySelector(".cast-platform-buttons");
  if (container) {
    container.insertBefore(trigger, container.firstChild);
  }
  trigger.addEventListener("click", function(e) {
    e.preventDefault();
    if (window.subscribeButtons && window.subscribeButtons[0]) {
      window.subscribeButtons[0].openPopup(window.subscribeButtons[0].options);
    }
  });
})();
