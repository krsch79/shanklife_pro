// SI measurements remain unchanged; only the visible speed values are converted.
const speed = document.getElementById('round-shot-speed');
if (speed) speed.addEventListener('change', () => {
  const kmh = speed.value === 'kmh';
  const format = new Intl.NumberFormat('nb-NO', {minimumFractionDigits: 1, maximumFractionDigits: 1});
  for (const node of document.querySelectorAll('[data-speed-ms]')) {
    const value = Number(node.dataset.speedMs);
    if (!Number.isFinite(value)) continue;
    node.querySelector('.round-shot-value').textContent = format.format(value * (kmh ? 3.6 : 3600 / 1609.344));
    node.querySelector('.round-shot-unit').textContent = kmh ? 'km/t' : 'mph';
  }
});
