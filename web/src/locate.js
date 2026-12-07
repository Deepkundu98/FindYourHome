// Find the visitor's location.
//
// The browser's geolocation is asked twice: first for a precise fix, then, if the device could not
// give one, again without it. A desktop or laptop has no GPS, so the precise request often fails
// with "position unavailable" while the ordinary one succeeds on the network.
//
// When the browser refuses, the reason is reported as it is, because "could not get your location"
// tells the visitor nothing about what to change. The refusal is not always the visitor's doing:
// the site can be allowed and the device still refuse, which happens when location services are
// switched off in the operating system. The permissions API says which of the two it is.

export const LOCATE_MESSAGES = {
  insecure: 'This page is not on HTTPS or localhost, so the browser will not share your location. Open it on localhost, or over HTTPS.',
  unsupported: 'This browser cannot find your location.',
  denied: 'Your browser blocked location access for this site. Allow it from the padlock icon beside the address, then try again.',
  deniedButAllowed: 'Your browser allows location for this site, but the device would not give a position. On Windows that is usually the Location services switch: Settings, Privacy & security, Location, turn Location services on, and allow Chrome under "Allow apps to access your location".',
  unavailable: 'Your device could not work out where you are. Check that location services are switched on in Windows Settings, Privacy & security, Location, then try again.',
  timeout: 'Finding your location took too long. Try again.',
  unknown: 'Could not get your location.',
  pick: 'Click the map to set your location.',
  picked: 'Location set from the map.',
};

// Why the browser refused, in the visitor's words.
export function locateErrorMessage(err, permission) {
  const code = err && err.code;
  if (code === 1) return permission === 'granted' ? LOCATE_MESSAGES.deniedButAllowed : LOCATE_MESSAGES.denied;
  if (code === 2) return LOCATE_MESSAGES.unavailable;
  if (code === 3) return LOCATE_MESSAGES.timeout;
  return LOCATE_MESSAGES.unknown;
}

// A denied permission is the visitor's own choice: asking again would only be ignored, so it is
// reported as it is. The other two failures are worth a second, coarser try.
function worthRetrying(err) {
  const code = err && err.code;
  return code === 2 || code === 3;
}

// What the browser's own settings say about this site, when it will say. The query is given a
// short life of its own: a browser that will not answer it must not hold up the reason either.
export function permissionState(perms) {
  const p = perms === undefined
    ? (typeof navigator !== 'undefined' && navigator.permissions ? navigator.permissions : null)
    : perms;
  if (!p || typeof p.query !== 'function') return Promise.resolve(null);
  const asked = p.query({ name: 'geolocation' })
    .then((r) => (r && r.state) || null)
    .catch(() => null);
  const giveUp = new Promise((resolve) => { setTimeout(() => resolve(null), 1000); });
  return Promise.race([asked, giveUp]);
}

/**
 * Let the visitor point at the map instead.
 *
 * A browser will not always share a location: the device may have no location service on, the
 * site may not be allowed to ask, or the page may not be on HTTPS. A button that does nothing is
 * no use, so the map is asked instead. The next click on the map is the position.
 *
 * @param {object} map   the map, with getCanvas, on and off
 * @param {(at: number[]) => void} onPicked  called with [lng, lat]
 * @returns {boolean} whether the map could be asked
 */
export function pickOnMap(map, onPicked) {
  if (!map || typeof map.on !== 'function') return false;
  const canvas = typeof map.getCanvas === 'function' ? map.getCanvas() : null;
  if (canvas) canvas.style.cursor = 'crosshair';
  const onPick = (e) => {
    map.off('click', onPick);
    if (canvas) canvas.style.cursor = '';
    onPicked([e.lngLat.lng, e.lngLat.lat]);
  };
  map.on('click', onPick);
  return true;
}

/**
 * Ask the browser where the visitor is.
 *
 * @param {object} o
 * @param {object} [o.geo]         the geolocation object, for tests
 * @param {object} [o.perms]       the permissions object, for tests
 * @param {boolean} [o.secure]     whether the page may ask at all
 * @param {(pos: object) => void} o.onOk       called with the position
 * @param {(message: string) => void} o.onError called with the reason
 * @param {(busy: boolean) => void} [o.onBusy] called while a request is in flight
 */
export function locate({ geo, perms, secure, onOk, onError, onBusy } = {}) {
  const g = geo === undefined ? (typeof navigator !== 'undefined' ? navigator.geolocation : null) : geo;
  const isSecure = secure === undefined
    ? (typeof window !== 'undefined' ? window.isSecureContext !== false : true)
    : secure;
  const busy = (v) => { if (onBusy) onBusy(v); };

  if (!isSecure) {
    onError(LOCATE_MESSAGES.insecure);
    return;
  }
  if (!g) {
    onError(LOCATE_MESSAGES.unsupported);
    return;
  }

  const report = (err) => permissionState(perms).then((state) => onError(locateErrorMessage(err, state)));

  const ask = (options, retry) => {
    busy(true);
    let settled = false;
    // The browser's own timeout does not fire when the browser has no location provider at all,
    // which is what an embedded browser does, so a second clock is kept here. Without it the
    // button would spin for ever.
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      if (retry) { ask({ enableHighAccuracy: false, timeout: 8000, maximumAge: 60000 }, false); return; }
      busy(false);
      report({ code: 3 });
    }, options.timeout + 2000);
    g.getCurrentPosition((pos) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      busy(false);
      onOk(pos);
    }, (err) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (retry && worthRetrying(err)) {
        ask({ enableHighAccuracy: false, timeout: 8000, maximumAge: 60000 }, false);
        return;
      }
      busy(false);
      report(err);
    }, options);
  };

  ask({ enableHighAccuracy: true, timeout: 8000 }, true);
}
