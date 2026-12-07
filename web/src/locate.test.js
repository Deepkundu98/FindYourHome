import { describe, expect, it, vi } from 'vitest';
import { LOCATE_MESSAGES, locate, locateErrorMessage, pickOnMap } from './locate.js';

function geoThatFails(err) {
  return { getCurrentPosition: vi.fn((ok, bad) => bad(err)) };
}

const perms = (state) => ({ query: () => Promise.resolve({ state }) });

// the reason arrives after the browser's own settings have been read
function located(opts) {
  return new Promise((resolve) => {
    locate({ ...opts, onError: (m) => { if (opts.onError) opts.onError(m); resolve(m); } });
  });
}

describe('locate', () => {
  it('reports a denied permission and does not ask again', async () => {
    const geo = geoThatFails({ code: 1 });
    const onError = vi.fn();
    await located({ geo, perms: perms('denied'), secure: true, onOk: vi.fn(), onError });
    expect(geo.getCurrentPosition).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledWith(LOCATE_MESSAGES.denied);
  });

  it('blames the device, not the visitor, when the site is allowed but the device refuses', async () => {
    const geo = geoThatFails({ code: 1 });
    const onError = vi.fn();
    await located({ geo, perms: perms('granted'), secure: true, onOk: vi.fn(), onError });
    expect(onError).toHaveBeenCalledWith(LOCATE_MESSAGES.deniedButAllowed);
  });

  it('asks again without high accuracy when the device has no fix', () => {
    const geo = {
      getCurrentPosition: vi.fn((ok, bad, opts) => {
        if (opts.enableHighAccuracy) bad({ code: 2 });
        else ok({ coords: { longitude: 77.2, latitude: 28.5 } });
      }),
    };
    const onOk = vi.fn();
    const onError = vi.fn();
    locate({ geo, perms: perms('granted'), secure: true, onOk, onError });
    expect(geo.getCurrentPosition).toHaveBeenCalledTimes(2);
    expect(geo.getCurrentPosition.mock.calls[1][2].enableHighAccuracy).toBe(false);
    expect(onOk).toHaveBeenCalledWith({ coords: { longitude: 77.2, latitude: 28.5 } });
    expect(onError).not.toHaveBeenCalled();
  });

  it('reports the reason when the second try also fails', async () => {
    const geo = geoThatFails({ code: 2 });
    const onError = vi.fn();
    await located({ geo, perms: perms('granted'), secure: true, onOk: vi.fn(), onError });
    expect(geo.getCurrentPosition).toHaveBeenCalledTimes(2);
    expect(onError).toHaveBeenCalledWith(LOCATE_MESSAGES.unavailable);
  });

  it('asks again when the first try times out', () => {
    const geo = geoThatFails({ code: 3 });
    locate({ geo, perms: perms('granted'), secure: true, onOk: vi.fn(), onError: vi.fn() });
    expect(geo.getCurrentPosition).toHaveBeenCalledTimes(2);
  });

  it('does not ask the browser on a page that may not ask', () => {
    const geo = geoThatFails({ code: 1 });
    const onError = vi.fn();
    locate({ geo, secure: false, onOk: vi.fn(), onError });
    expect(geo.getCurrentPosition).not.toHaveBeenCalled();
    expect(onError).toHaveBeenCalledWith(LOCATE_MESSAGES.insecure);
  });

  it('says so when the browser has no geolocation at all', () => {
    const onError = vi.fn();
    locate({ geo: null, secure: true, onOk: vi.fn(), onError });
    expect(onError).toHaveBeenCalledWith(LOCATE_MESSAGES.unsupported);
  });

  it('shows the busy state only while a request is in flight', () => {
    const busy = [];
    const geo = {
      getCurrentPosition: (ok) => {
        busy.push('asking');
        ok({ coords: { longitude: 77.2, latitude: 28.5 } });
      },
    };
    locate({ geo, secure: true, onOk: () => busy.push('done'), onError: vi.fn(), onBusy: (v) => busy.push(v) });
    expect(busy).toEqual([true, 'asking', false, 'done']);
  });

  it('gives up when the browser never answers', async () => {
    vi.useFakeTimers();
    try {
      const geo = { getCurrentPosition: vi.fn(() => {}) }; // a browser with no location provider
      const onError = vi.fn();
      const onBusy = vi.fn();
      locate({ geo, perms: perms('granted'), secure: true, onOk: vi.fn(), onError, onBusy });
      expect(onBusy).toHaveBeenCalledWith(true);
      await vi.advanceTimersByTimeAsync(10000);
      await vi.advanceTimersByTimeAsync(10000);
      expect(onError).toHaveBeenCalledWith(LOCATE_MESSAGES.timeout);
      expect(onBusy).toHaveBeenLastCalledWith(false);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('locateErrorMessage', () => {
  it('maps the browser codes to what the visitor can do', () => {
    expect(locateErrorMessage({ code: 1 }, 'denied')).toBe(LOCATE_MESSAGES.denied);
    expect(locateErrorMessage({ code: 1 }, 'granted')).toBe(LOCATE_MESSAGES.deniedButAllowed);
    expect(locateErrorMessage({ code: 2 })).toBe(LOCATE_MESSAGES.unavailable);
    expect(locateErrorMessage({ code: 3 })).toBe(LOCATE_MESSAGES.timeout);
    expect(locateErrorMessage({})).toBe(LOCATE_MESSAGES.unknown);
  });
});

describe('pickOnMap', () => {
  const fakeMap = () => {
    const handlers = {};
    return {
      canvas: { style: { cursor: '' } },
      getCanvas() { return this.canvas; },
      on(ev, fn) { handlers[ev] = fn; },
      off(ev) { delete handlers[ev]; },
      handlers,
    };
  };

  it('takes the next click on the map as the position', () => {
    const map = fakeMap();
    const onPicked = vi.fn();
    expect(pickOnMap(map, onPicked)).toBe(true);
    expect(map.canvas.style.cursor).toBe('crosshair');
    map.handlers.click({ lngLat: { lng: 77.38, lat: 28.56 } });
    expect(onPicked).toHaveBeenCalledWith([77.38, 28.56]);
    expect(map.canvas.style.cursor).toBe('');
  });

  it('listens only once', () => {
    const map = fakeMap();
    const onPicked = vi.fn();
    pickOnMap(map, onPicked);
    map.handlers.click({ lngLat: { lng: 1, lat: 2 } });
    expect(map.handlers.click).toBeUndefined();
  });

  it('says no when there is no map', () => {
    expect(pickOnMap(null, vi.fn())).toBe(false);
  });
});
