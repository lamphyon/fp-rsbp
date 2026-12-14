(function () {
  var activeGrid = document.getElementById('activeSchemesGrid');
  var collapsedDetails = document.getElementById('collapsedSchemesDetails');
  var collapsedGrid = document.getElementById('collapsedSchemesGrid');
  var collapsedLabel = document.getElementById('collapsedSchemesCount');
  var emptyBox = document.getElementById('catalogSearchEmpty');
  var resultCount = document.getElementById('catalogResultCount');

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

  // ---------------- Smart Filter & Mobile Sheet ----------------
  var filterForm = document.getElementById('catalogFilterForm');
  var desktopStatus = document.getElementById('desktopStatusSelect');
  var quickOpenToggle = document.getElementById('quickOpenToggle');
  var mobileOpenToggle = document.getElementById('mobileOpenToggle');
  var openMobileFilterBtn = document.getElementById('openMobileFilterBtn');
  var mobileFilterSheet = document.getElementById('mobileFilterSheet');

  if (filterForm) {
    filterForm.querySelectorAll('.ss-filter-select').forEach(function (sel) {
      sel.addEventListener('change', function () {
        filterForm.submit();
      });
    });

    function toggleOpenStatus() {
      if (!desktopStatus) return;
      desktopStatus.value = desktopStatus.value === 'dibuka' ? '' : 'dibuka';
      filterForm.submit();
    }
    if (quickOpenToggle) quickOpenToggle.addEventListener('click', toggleOpenStatus);
    if (mobileOpenToggle) mobileOpenToggle.addEventListener('click', toggleOpenStatus);

    document.addEventListener('click', function (event) {
      filterForm.querySelectorAll('details.ss-filter-pop[open]').forEach(function (pop) {
        if (!pop.contains(event.target)) {
          pop.open = false;
        }
      });
    });
  }

  if (openMobileFilterBtn && mobileFilterSheet) {
    openMobileFilterBtn.addEventListener('click', function () {
      if (typeof mobileFilterSheet.showModal === 'function') {
        mobileFilterSheet.showModal();
      }
    });
  }

  // ---------------- Progressive Profiling (+ Isi Modal) ----------------
  var quickFillDialog = document.getElementById('quickFillDialog');
  var quickFillMetaEl = document.getElementById('quickFillMeta');
  var quickFillMeta = null;
  if (quickFillMetaEl) {
    try {
      quickFillMeta = JSON.parse(quickFillMetaEl.textContent || '{}');
    } catch (_e) {
      quickFillMeta = null;
    }
  }

  function buildInputControl(kind, fieldId) {
    var wrap = document.getElementById('quickFillInputWrap');
    var titleEl = document.getElementById('quickFillTitle');
    var descEl = document.getElementById('quickFillDesc');
    var eyebrowEl = document.getElementById('quickFillEyebrow');
    if (!wrap || !quickFillMeta) return false;
    wrap.innerHTML = '';

    if (kind === 'document') {
      var doc = (quickFillMeta.documents || {})[fieldId];
      if (!doc) return false;
      eyebrowEl.textContent = 'Status dokumen';
      titleEl.textContent = doc.label;
      descEl.textContent = doc.help || 'Tandai apakah dokumen ini sudah siap.';
      var selDoc = document.createElement('select');
      selDoc.name = 'value';
      selDoc.required = true;
      selDoc.innerHTML = '<option value="1">Sudah siap</option><option value="0">Belum siap</option>';
      wrap.appendChild(selDoc);
      return true;
    }

    var attr = (quickFillMeta.attributes || {})[fieldId];
    if (!attr) return false;

    if (kind === 'commitment' || attr.type === 'bool') {
      eyebrowEl.textContent = kind === 'commitment' ? 'Konfirmasi komitmen' : 'Lengkapi profil';
      titleEl.textContent = attr.label;
      descEl.textContent = attr.help || 'Pilih jawaban yang sesuai dengan kondisimu saat ini.';
      var selBool = document.createElement('select');
      selBool.name = 'value';
      selBool.required = true;
      selBool.innerHTML =
        '<option value="">— pilih jawaban —</option>' +
        '<option value="ya">Ya</option>' +
        '<option value="tidak">Tidak</option>';
      wrap.appendChild(selBool);
      return true;
    }

    eyebrowEl.textContent = 'Lengkapi profil';
    titleEl.textContent = attr.label;
    descEl.textContent = attr.help || 'Satu isian ini otomatis memperbarui hasil seluruh beasiswa terkait.';

    if (attr.type === 'enum' || attr.type === 'level') {
      var sel = document.createElement('select');
      sel.name = 'value';
      sel.required = true;
      var defOpt = document.createElement('option');
      defOpt.value = '';
      defOpt.textContent = '— pilih opsi —';
      sel.appendChild(defOpt);
      (attr.options || []).forEach(function (opt) {
        var o = document.createElement('option');
        o.value = opt.value;
        o.textContent = opt.label;
        sel.appendChild(o);
      });
      wrap.appendChild(sel);
      return true;
    }

    var inp = document.createElement('input');
    inp.name = 'value';
    inp.required = true;
    if (attr.type === 'date') {
      inp.type = 'date';
    } else if (attr.type === 'month') {
      inp.type = 'month';
    } else if (attr.type === 'float') {
      inp.type = 'number';
      inp.step = '0.01';
      if (attr.min !== null && attr.min !== undefined) inp.min = String(attr.min);
      if (attr.max !== null && attr.max !== undefined) inp.max = String(attr.max);
      inp.placeholder = fieldId === 'ielts' ? 'mis. 6.50' : 'mis. 3.45';
    } else {
      inp.type = 'number';
      inp.step = '1';
      if (attr.min !== null && attr.min !== undefined) inp.min = String(attr.min);
      if (attr.max !== null && attr.max !== undefined) inp.max = String(attr.max);
      if (attr.unit === 'idr') inp.placeholder = 'mis. 3500000';
    }
    wrap.appendChild(inp);
    return true;
  }

  if (quickFillDialog && quickFillMeta) {
    document.addEventListener('click', function (event) {
      var btn = event.target.closest('.ss-quick-fill-btn');
      if (!btn) return;
      event.preventDefault();
      event.stopPropagation();
      var kind = btn.getAttribute('data-kind') || 'attribute';
      var fieldId = btn.getAttribute('data-field') || '';
      if (!buildInputControl(kind, fieldId)) return;
      var kindInp = document.getElementById('quickFillKind');
      var fieldInp = document.getElementById('quickFillField');
      var nextInp = document.getElementById('quickFillNext');
      if (kindInp) kindInp.value = kind;
      if (fieldInp) fieldInp.value = fieldId;
      if (nextInp) nextInp.value = window.location.pathname + window.location.search;
      if (typeof quickFillDialog.showModal === 'function') {
        quickFillDialog.showModal();
      }
      var firstInput = quickFillDialog.querySelector('#quickFillInputWrap input, #quickFillInputWrap select');
      if (firstInput) firstInput.focus();
    });
  }

  // ---------------- Live Client Search ----------------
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
    if (resultCount) {
      resultCount.innerHTML = '<b>' + totalShown + '</b> beasiswa ditemukan';
    }
    if (emptyBox) {
      emptyBox.hidden = !(q && totalShown === 0);
    }
  }
  inp.addEventListener('input', applySearch);
})();
