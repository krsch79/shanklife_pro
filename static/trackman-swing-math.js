/* Pure calculations over finite, paired observations. Original SI data is immutable. */
export const isNumber = v => typeof v === 'number' && Number.isFinite(v);
export function compareClubs(a, b) {
  const rank = name => {
    if (/^Driver$/i.test(name)) return [0, 0];
    for (const [family, group] of [['Wood', 1], ['Hybrid', 2], ['Iron', 3]]) {
      const match = String(name).match(new RegExp('^(\\d+)' + family + '$', 'i'));
      if (match) return [group, Number(match[1])];
    }
    // Conventional bag positions, not measured lofts for the named wedges.
    const wedges = {pitchingwedge: 44, approachwedge: 50, gapwedge: 50, sandwedge: 56, lobwedge: 60};
    const named = wedges[String(name).toLowerCase()];
    if (named != null) return [4, named];
    const wedge = String(name).match(/^(\d+(?:\.\d+)?)Wedge$/i);
    if (wedge) return [4, Number(wedge[1])];
    if (/^Putter$/i.test(name)) return [5, 0];
    return [99, 0];
  };
  const x = rank(a), y = rank(b);
  return x[0] - y[0] || x[1] - y[1] || String(a).localeCompare(String(b), 'nb', {numeric: true, sensitivity: 'base'});
}
export function unpackDataset(data) {
  if (data.encoding !== 'columns-v1') return data;
  const expand = (values, fields) => Object.fromEntries(fields.flatMap((field,index) => values[index] != null ? [[field.key,values[index]]] : []));
  return {...data, events: data.events.map(row => ({...row, values:expand(row.values,data.metrics), context:expand(row.context,data.context_fields)}))};
}
export function quantile(sorted, p) {
  if (!sorted.length) return null;
  const position = (sorted.length - 1) * p, low = Math.floor(position), fraction = position - low;
  return sorted[low] + ((sorted[low + 1] ?? sorted[low]) - sorted[low]) * fraction;
}
export function summary(values) {
  const samples = values.filter(isNumber).sort((a, b) => a - b), n = samples.length;
  if (!n) return {n: 0, mean: null, median: null, sd: null, min: null, max: null, q1: null, q3: null};
  const mean = samples.reduce((a, b) => a + b, 0) / n;
  return {n, mean, median: quantile(samples, .5), sd: Math.sqrt(samples.reduce((a, b) => a + (b - mean) ** 2, 0) / n), min: samples[0], max: samples[n - 1], q1: quantile(samples, .25), q3: quantile(samples, .75)};
}
export function convert(value, metric, units) {
  if (!isNumber(value)) return null;
  const factor = metric.unit === 'speed' ? (units.speed === 'kmh' ? 3.6 : 3600 / 1609.344)
    : metric.unit === 'distance' ? (units.distance === 'yd' ? 1 / .9144 : 1)
    : metric.unit === 'mm' ? 1000 : metric.unit === 'cm' ? 100 : 1;
  return value * factor;
}
export function unitLabel(metric, units) {
  return {speed: units.speed === 'kmh' ? (units.language==='en'?'km/h':'km/t') : 'mph', distance: units.distance === 'yd' ? 'yd' : 'm', mm: 'mm', cm: 'cm', angle: '°', spin: 'rpm', time: 's', ratio: '', count: '', unknown: units.language==='en'?'raw':'rå verdi'}[metric.unit] ?? (units.language==='en'?'raw':'rå verdi');
}
export function paired(rows, xKey, yKey) {
  return rows.filter(r => isNumber(r.values[xKey]) && isNumber(r.values[yKey]));
}
export function correlation(rows, xKey, yKey) {
  const samples = paired(rows, xKey, yKey);
  if (samples.length < 3) return null;
  const xMean = summary(samples.map(r => r.values[xKey])).mean, yMean = summary(samples.map(r => r.values[yKey])).mean;
  let sum = 0, xVar = 0, yVar = 0;
  for (const row of samples) {const x = row.values[xKey] - xMean, y = row.values[yKey] - yMean; sum += x * y; xVar += x * x; yVar += y * y;}
  return xVar && yVar ? Math.max(-1, Math.min(1, sum / Math.sqrt(xVar * yVar))) : null;
}
export function filterRows(events, roundMap, filters) {
  return events.filter(row => {
    const round = roundMap.get(row.round_id); if (!round) return false;
    if (filters.round && String(row.round_id) !== filters.round) return false;
    if (filters.club && row.club !== filters.club) return false;
    if (filters.environment && round.environment !== filters.environment) return false;
    if (filters.scope !== 'all' && round.scope !== filters.scope) return false;
    if (filters.view !== 'events' && !row.eligible) return false;
    if (filters.kind === 'no-putter' && row.club === 'Putter') return false;
    if (filters.kind === 'putter' && row.club !== 'Putter') return false;
    if (filters.approach === 'regulation' && !row.regulation_approach) return false;
    if (filters.hole && String(row.hole) !== filters.hole) return false;
    if (filters.lie && row.lie !== filters.lie) return false;
    if (filters.result && row.result !== filters.result) return false;
    if (!filters.rehits && row.result === 'Rehit') return false;
    const date = round.date?.slice(0, 10);
    if ((filters.from || filters.to) && !date) return false;
    if (filters.from && date < filters.from) return false;
    if (filters.to && date > filters.to) return false;
    if (isNumber(filters.minCarry) && (!isNumber(row.values['measurement.carry']) || row.values['measurement.carry'] < filters.minCarry)) return false;
    return true;
  });
}
export function grouped(rows, key) {
  const groups = new Map();
  for (const row of rows) {const id = key(row); if (!groups.has(id)) groups.set(id, []); groups.get(id).push(row);}
  return groups;
}
export function holeCoverage(round, events, selected) {
  const holes = new Map(), own = row => String(row.round_id) === String(round.id);
  const key = (phase, number) => (phase || 'round') + ':' + number;
  function ensure(phase, number, par, played) {
    if (!isNumber(number) || number < 1) return null;
    const id = key(phase, number);
    if (!holes.has(id)) holes.set(id, {phase: phase || 'round', number, par: isNumber(par) ? par : null, played, count: 0, first: null});
    const hole = holes.get(id);if (hole.par == null && isNumber(par)) hole.par = par;
    return hole;
  }
  for (const hole of round.holes || []) ensure(hole.phase, hole.number, hole.par, hole.played);
  for (const row of events.filter(own)) {
    const hole = ensure(row.phase, row.hole, row.par);
    if (!hole || !row.eligible) continue;
    if (!hole.first || (isNumber(row.number) ? row.number : Infinity) < (isNumber(hole.first.number) ? hole.first.number : Infinity)) hole.first = row;
  }
  let unplaced = 0;
  for (const row of selected.filter(own)) {
    const hole = holes.get(key(row.phase, row.hole));if (hole) hole.count++;else unplaced++;
  }
  const rows = [...holes.values()].sort((a,b) => Number(a.phase === 'playoff') - Number(b.phase === 'playoff') || a.number - b.number);
  return {holes: rows, matched: rows.filter(hole => hole.count > 0).length, total: rows.length, unplaced};
}
export function sortRows(rows, metricKey, direction = 'desc') {
  return [...rows].sort((a, b) => {
    const x = a.values[metricKey], y = b.values[metricKey];
    if (!isNumber(x)) return !isNumber(y) ? 0 : 1;
    if (!isNumber(y)) return -1;
    return (x - y) * (direction === 'asc' ? 1 : -1);
  });
}
export function csvCell(value) {
  let text = value == null ? '' : typeof value === 'number' ? String(value).replace('.', ',') : typeof value === 'object' ? JSON.stringify(value) : String(value);
  if (typeof value !== 'number' && /^[\s]*[=+\-@\t\r]/.test(text)) text = "'" + text;
  return '"' + text.replaceAll('"', '""') + '"';
}
