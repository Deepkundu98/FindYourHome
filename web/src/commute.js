// Straight-line distances from a society to the offices people commute to.
// Pure and testable: the pipeline ships the office points, the browser does the math.

const EARTH_M = 6371008.8; // mean Earth radius in metres
const toRad = (d) => (d * Math.PI) / 180;

export function haversineM(a, b) {
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * EARTH_M * Math.asin(Math.min(1, Math.sqrt(h)));
}

const hasPoint = (o) => Number.isFinite(o?.lat) && Number.isFinite(o?.lng);

// Every office with a distance, nearest first. Offices without coordinates are dropped.
export function rankOffices(society, offices) {
  if (!hasPoint(society)) return [];
  return (offices || [])
    .filter(hasPoint)
    .map((o) => ({ ...o, m: haversineM(society, o) }))
    .sort((a, b) => a.m - b.m || String(a.name).localeCompare(String(b.name)));
}

export function nearestOffices(society, offices, n = 5) {
  return rankOffices(society, offices).slice(0, n);
}

// The distance to one chosen office, or null when either point is missing.
export function officeDistance(society, office) {
  if (!hasPoint(society) || !hasPoint(office)) return null;
  return haversineM(society, office);
}

export function formatDistance(m) {
  if (m == null) return '';
  return m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m / 10) * 10} m`;
}

// The metro a city belongs to. It is published with the city in /data/cities.json, so the app
// and the pipeline's validator read the same mapping and cannot drift apart.
export function cityMetro(cityId, cities) {
  return cities?.[cityId]?.metro || null;
}

// The offices a city shows: the ones in its own metro. An office row without a metro falls
// back to the metro of its own city, so a row can never be dropped without a word.
export function officesForCity(offices, cityId, cities) {
  const metro = cityMetro(cityId, cities);
  if (!metro) return [];
  return (offices || []).filter((o) => (o.metro || cities?.[o.city]?.metro) === metro);
}
