(function () {
  var tabs = { core: 'tab-core', additional: 'tab-additional', docs: 'tab-docs' };
  var hashMap = { '#inti': 'core', '#core': 'core', '#tambahan': 'additional', '#additional': 'additional', '#dokumen': 'docs', '#docs': 'docs' };

  window.showProfileTab = function (key) {
    if (!tabs[key]) key = 'core';
    Object.keys(tabs).forEach(function (k) {
      var panel = document.getElementById(tabs[k]);
      var btn = document.getElementById('btn-tab-' + k);
      var active = (k === key);
      if (panel) {
        panel.hidden = !active;
        if (active && panel.style.display === 'none') panel.style.display = '';
      }
      if (btn) {
        btn.classList.toggle('active', active);
        btn.setAttribute('aria-selected', active ? 'true' : 'false');
      }
    });
  };

  function syncFromHash() {
    var target = hashMap[window.location.hash];
    if (target) window.showProfileTab(target);
  }
  window.addEventListener('hashchange', syncFromHash);
  syncFromHash();

  var handlingInvalid = false;
  var form = document.getElementById('profileForm');
  if (form) {
    form.addEventListener('invalid', function (event) {
      if (handlingInvalid) return;
      handlingInvalid = true;
      var panel = event.target.closest('[role="tabpanel"]');
      if (panel && panel.hidden) window.showProfileTab(panel.id.slice(4));
      window.setTimeout(function () { handlingInvalid = false; }, 0);
    }, true);
  }

  var sel = document.querySelector('select[name="menerima_beasiswa_lain"]');
  if (sel) {
    var extras = ['jenis_beasiswa_lain', 'beasiswa_lain_mulai', 'beasiswa_lain_selesai'].map(function (f) {
      return document.querySelector('[data-field="' + f + '"]');
    }).filter(Boolean);
    function syncOther() {
      var show = sel.value === 'ya';
      extras.forEach(function (el) { el.style.display = show ? '' : 'none'; });
    }
    sel.addEventListener('change', syncOther);
    syncOther();
  }
})();
