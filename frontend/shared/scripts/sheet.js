(function () {
  document.querySelectorAll('dialog.oy-sheet').forEach(function (dlg) {
    dlg.addEventListener('click', function (e) {
      if (e.target === dlg) dlg.close();
    });
  });
})();
