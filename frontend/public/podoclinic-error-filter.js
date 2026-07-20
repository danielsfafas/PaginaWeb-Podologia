/* Filtro PostHog/PerformanceServerTiming — script externo para evitar script-src 'unsafe-inline'. */
window.addEventListener(
  'error',
  function (e) {
    if (
      e.error instanceof DOMException &&
      e.error.name === 'DataCloneError' &&
      e.message &&
      e.message.includes('PerformanceServerTiming')
    ) {
      e.stopImmediatePropagation();
      e.preventDefault();
    }
  },
  true,
);
