(function () {
  window.setLook = function (dark) {
    document.documentElement.classList.toggle('is-dark', !!dark);
    var l = document.getElementById('lookLight');
    var d = document.getElementById('lookDark');
    if (l) l.classList.toggle('active', !dark);
    if (d) d.classList.toggle('active', !!dark);
    try { localStorage.setItem('oy-theme', dark ? 'dark' : 'light'); } catch (e) {}
  };

  var isDark = document.documentElement.classList.contains('is-dark');
  var lBtn = document.getElementById('lookLight');
  var dBtn = document.getElementById('lookDark');
  if (lBtn) lBtn.classList.toggle('active', !isDark);
  if (dBtn) dBtn.classList.toggle('active', isDark);
})();
