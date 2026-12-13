(function () {
  var syncScroll = function () {
    document.documentElement.classList.toggle('is-scrolled', window.scrollY > 24);
  };
  syncScroll();
  window.addEventListener('scroll', syncScroll, { passive: true });
})();
