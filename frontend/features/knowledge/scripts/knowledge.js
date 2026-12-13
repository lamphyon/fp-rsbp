(function () {
  var inp = document.getElementById('sourceSearch');
  var tbl = document.getElementById('sourcesTable');
  if (!inp || !tbl) return;
  inp.addEventListener('input', function () {
    var q = (inp.value || '').trim().toLowerCase();
    tbl.querySelectorAll('tbody tr').forEach(function (tr) {
      var hay = tr.getAttribute('data-search') || '';
      tr.style.display = (!q || hay.indexOf(q) !== -1) ? '' : 'none';
    });
  });
})();
