(function () {
  var activeGrid = document.getElementById('activeSchemesGrid');
  var collapsedDetails = document.getElementById('collapsedSchemesDetails');
  var collapsedGrid = document.getElementById('collapsedSchemesGrid');
  var collapsedLabel = document.getElementById('collapsedSchemesCount');
  var emptyBox = document.getElementById('catalogSearchEmpty');

  function bindCardNavigation(grid) {
    if (!grid) return;
    grid.addEventListener('click', function (event) {
      if (event.defaultPrevented || event.button !== 0) return;
      if (event.target.closest('a, button, summary, input, select, textarea')) return;
      var selection = window.getSelection ? window.getSelection().toString().trim() : '';
      if (selection) return;
      var card = event.target.closest('.oy-scheme-card[data-detail-url]');
      if (!card) return;
      var url = card.getAttribute('data-detail-url');
      if (!url) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey) {
        window.open(url, '_blank', 'noopener');
      } else {
        window.location.href = url;
      }
    });
  }

  bindCardNavigation(activeGrid);
  bindCardNavigation(collapsedGrid);

  var inp = document.getElementById('catalogSearch');
  if (!inp) return;

  function applySearch() {
    var q = (inp.value || '').trim().toLowerCase();
    var totalShown = 0;
    var activeShown = 0;
    var collapsedShown = 0;

    if (activeGrid) {
      activeGrid.querySelectorAll('.oy-scheme-card').forEach(function (card) {
        var hay = card.getAttribute('data-search') || '';
        var show = !q || hay.indexOf(q) !== -1;
        card.style.display = show ? '' : 'none';
        if (show) { activeShown++; totalShown++; }
      });
    }
    if (collapsedGrid && collapsedDetails) {
      collapsedGrid.querySelectorAll('.oy-scheme-card').forEach(function (card) {
        var hay = card.getAttribute('data-search') || '';
        var show = !q || hay.indexOf(q) !== -1;
        card.style.display = show ? '' : 'none';
        if (show) { collapsedShown++; totalShown++; }
      });
      if (collapsedLabel) {
        collapsedLabel.textContent = 'Ditutup / Tidak cocok (' + collapsedShown + ' skema)';
      }
      if (q) {
        collapsedDetails.hidden = (collapsedShown === 0);
        if (collapsedShown > 0) collapsedDetails.open = true;
      } else {
        collapsedDetails.hidden = false;
        collapsedDetails.open = collapsedDetails.getAttribute('data-default-open') === '1';
      }
    }
    if (emptyBox) {
      emptyBox.hidden = !(q && totalShown === 0);
    }
  }
  inp.addEventListener('input', applySearch);
})();
