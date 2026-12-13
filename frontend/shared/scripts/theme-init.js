(function () {
  try {
    if (localStorage.getItem('oy-theme') === 'dark') {
      document.documentElement.classList.add('is-dark');
    }
  } catch (e) {}
})();
