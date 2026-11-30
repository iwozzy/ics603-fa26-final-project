import { InvalidQuery } from './errors';
export function normalizeQuery(raw: string): string { const query = raw.trim(); if (Array.from(query).length < 1 || Array.from(query).length > 200) throw new InvalidQuery(); return query; }
