// Keep the existing footer design; update only the year on each page load.
(() => {
  const year = document.querySelector('[data-copyright-year]');
  if (year) {
    year.textContent = String(new Date().getFullYear());
  }
})();
