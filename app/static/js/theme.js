(() => {
  const root = document.documentElement;
  const buttons = document.querySelectorAll('[data-theme-toggle]');

  function syncButtons() {
    const light = root.dataset.theme === 'light';
    buttons.forEach((button) => {
      button.setAttribute('aria-pressed', String(light));
      button.querySelector('[data-theme-icon]').textContent = light ? '☾' : '☀';
    });
  }

  buttons.forEach((button) => button.addEventListener('click', () => {
    const theme = root.dataset.theme === 'light' ? 'dark' : 'light';
    root.dataset.theme = theme;
    try { localStorage.setItem('bbhuge_theme', theme); } catch (e) {}
    syncButtons();
    window.dispatchEvent(new CustomEvent('bbhuge:themechange', { detail: { theme } }));
  }));

  syncButtons();
})();
