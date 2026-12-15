import { describe, expect, it } from 'vitest';
import { formatDistance, haversineM, nearestOffices, officeDistance, officesForCity, rankOffices } from './commute.js';

const DELHI = { lat: 28.6139, lng: 77.209 };
const GURUGRAM = { lat: 28.4595, lng: 77.0266 };
const society = { lat: 28.4973, lng: 77.0918 }; // Cyber City

const off = (name, lat, lng) => ({ id: name, name, lat, lng });

describe('haversineM', () => {
  it('gives the straight-line distance between two known points', () => {
    const m = haversineM(DELHI, GURUGRAM);
    expect(m).toBeGreaterThan(24000);
    expect(m).toBeLessThan(26000);
  });
  it('is zero for the same point', () => {
    expect(haversineM(DELHI, DELHI)).toBeCloseTo(0, 6);
  });
  it('is symmetric', () => {
    expect(haversineM(DELHI, GURUGRAM)).toBeCloseTo(haversineM(GURUGRAM, DELHI), 6);
  });
});

describe('rankOffices', () => {
  it('sorts nearest first and adds the distance', () => {
    const near = off('Near', 28.5, 77.1);
    const far = off('Far', 28.61, 77.21);
    const ranked = rankOffices(society, [far, near]);
    expect(ranked.map((o) => o.name)).toEqual(['Near', 'Far']);
    expect(ranked[0].m).toBeLessThan(ranked[1].m);
  });
  it('drops offices without coordinates', () => {
    expect(rankOffices(society, [off('ok', 28.5, 77.1), { id: 'none', name: 'No point' }])).toHaveLength(1);
  });
  it('returns nothing when the society has no point', () => {
    expect(rankOffices({}, [off('ok', 28.5, 77.1)])).toEqual([]);
  });
});

describe('nearestOffices', () => {
  it('limits to the five closest', () => {
    const offices = Array.from({ length: 9 }, (_, i) => off(`o${i}`, 28.5 + i * 0.01, 77.1));
    const top = nearestOffices(society, offices, 5);
    expect(top).toHaveLength(5);
    expect(top.map((o) => o.name)).toEqual(['o0', 'o1', 'o2', 'o3', 'o4']);
  });
});

describe('officeDistance', () => {
  it('is null when either point is missing', () => {
    expect(officeDistance({}, off('x', 28.5, 77.1))).toBeNull();
    expect(officeDistance(society, {})).toBeNull();
  });
});

describe('formatDistance', () => {
  it('shows metres under a kilometre and km above', () => {
    expect(formatDistance(480)).toBe('480 m');
    expect(formatDistance(1234)).toBe('1.2 km');
  });
});

describe('officesForCity', () => {
  const cities = {
    gurgaon: { name: 'Gurugram', metro: 'ncr' },
    noida: { name: 'Noida', metro: 'ncr' },
    mumbai: { name: 'Mumbai', metro: 'mumbai' },
  };
  const inNcr = { id: 'a', city: 'gurgaon', metro: 'ncr' };
  const inNcrWithoutMetro = { id: 'b', city: 'noida' };
  const inMumbai = { id: 'c', city: 'mumbai', metro: 'mumbai' };

  it('keeps the offices of the same metro and drops the others', () => {
    expect(officesForCity([inNcr, inMumbai], 'gurgaon', cities).map((o) => o.id)).toEqual(['a']);
  });
  it('keeps an office row that has no metro of its own when its city is in the metro', () => {
    expect(officesForCity([inNcrWithoutMetro], 'noida', cities).map((o) => o.id)).toEqual(['b']);
  });
  it('shows the offices of the metro whichever city of it is open', () => {
    expect(officesForCity([inNcr, inNcrWithoutMetro], 'noida', cities)).toHaveLength(2);
  });
  it('returns nothing when the city has no metro of its own', () => {
    expect(officesForCity([inNcr], 'bengaluru', cities)).toEqual([]);
  });
});
