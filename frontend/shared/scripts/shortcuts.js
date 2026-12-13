(function () {
  document.addEventListener('keydown', function (e) {
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey) {
      var tag = (document.activeElement && document.activeElement.tagName) || '';
      if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') {
        var inp = document.getElementById('catalogSearch') || document.getElementById('sourceSearch');
        if (inp) {
          e.preventDefault();
          inp.focus();
        }
      }
    }
  });
})();
