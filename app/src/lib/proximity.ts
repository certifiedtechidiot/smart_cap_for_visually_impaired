export type Direction = 'left' | 'center' | 'right';
export type ProximityLevel = 'clear' | 'caution' | 'critical';
export type PresetId = 'clear' | 'stairs' | 'overhead' | 'wall' | 'curb';

export const MIN_DISTANCE_CM = 20;
export const MAX_DISTANCE_CM = 300;
export const CRITICAL_BELOW_CM = 80;
export const CAUTION_BELOW_CM = 150;

export interface HazardPreset {
  id: PresetId;
  label: string;
  hint: string;
  distanceCm: number;
  direction: Direction;
  hazardLabel: string;
  isClear: boolean;
}

export interface ProximityTelemetry {
  distanceCm: number;
  direction: Direction;
  hazardLabel: string;
  level: ProximityLevel;
  spokenAlert: string;
}

export interface LiveReading {
  distanceCm: number;
  zone: string;
  hazardLabel: string;
  timestamp: string;
}

export interface CuePattern {
  intervalMs: number;
  frequencyHz: number;
  pan: number;
  volume: number;
}

export const HAZARD_PRESETS: HazardPreset[] = [
  {
    id: 'clear',
    label: 'Clear Path',
    hint: 'Open walkway. Nothing in range.',
    distanceCm: 240,
    direction: 'center',
    hazardLabel: 'Clear path',
    isClear: true,
  },
  {
    id: 'stairs',
    label: 'Stairs / Drop Ahead',
    hint: 'Step down ahead. Stop and check.',
    distanceCm: 120,
    direction: 'center',
    hazardLabel: 'Stairs or drop ahead',
    isClear: false,
  },
  {
    id: 'overhead',
    label: 'Low Overhead',
    hint: 'Branch or sign at head height.',
    distanceCm: 65,
    direction: 'center',
    hazardLabel: 'Low overhead obstacle',
    isClear: false,
  },
  {
    id: 'wall',
    label: 'Wall / Person Near',
    hint: 'Close obstacle on your left.',
    distanceCm: 45,
    direction: 'left',
    hazardLabel: 'Wall or person close on your left',
    isClear: false,
  },
  {
    id: 'curb',
    label: 'Side Curb',
    hint: 'Curb or step on your right.',
    distanceCm: 95,
    direction: 'right',
    hazardLabel: 'Curb on your right side',
    isClear: false,
  },
];

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function directionPhrase(direction: Direction): string {
  if (direction === 'left') return 'on your left';
  if (direction === 'right') return 'on your right';
  return 'straight ahead';
}

export function directionShortLabel(direction: Direction): string {
  if (direction === 'left') return 'Left';
  if (direction === 'right') return 'Right';
  return 'Ahead';
}

export function classifyLevel(distanceCm: number, hasHazard: boolean): ProximityLevel {
  if (distanceCm < CRITICAL_BELOW_CM) return 'critical';
  if (distanceCm < CAUTION_BELOW_CM || hasHazard) return 'caution';
  return 'clear';
}

function buildSpokenAlert(level: ProximityLevel, distanceCm: number, hazardLabel: string): string {
  if (level === 'critical') return `Warning. ${hazardLabel}. ${distanceCm} centimetres. Stop and check your path.`;
  if (level === 'caution') return `${hazardLabel}. ${distanceCm} centimetres. Go slowly.`;
  return `Path clear. ${distanceCm} centimetres.`;
}

export function deriveSimulatedTelemetry(preset: HazardPreset, distanceCm: number): ProximityTelemetry {
  const distance = clamp(Math.round(distanceCm), MIN_DISTANCE_CM, MAX_DISTANCE_CM);
  const hazardLabel = preset.isClear && distance < CAUTION_BELOW_CM ? 'Object detected ahead' : preset.hazardLabel;
  const level = classifyLevel(distance, !preset.isClear);
  return {
    distanceCm: distance,
    direction: preset.direction,
    hazardLabel,
    level,
    spokenAlert: buildSpokenAlert(level, distance, hazardLabel),
  };
}

export function deriveLiveTelemetry(reading: LiveReading): ProximityTelemetry {
  const distance = clamp(Math.round(reading.distanceCm), MIN_DISTANCE_CM, MAX_DISTANCE_CM);
  const zone = reading.zone.toLowerCase();
  const direction: Direction = zone.includes('left') ? 'left' : zone.includes('right') ? 'right' : 'center';
  const isClearLabel = /\b(clear|no obstacle|open path|nothing ahead)\b/i.test(reading.hazardLabel);
  const hazardLabel = isClearLabel && distance < CAUTION_BELOW_CM ? 'Object detected ahead' : reading.hazardLabel;
  const level = classifyLevel(distance, !isClearLabel);
  return {
    distanceCm: distance,
    direction,
    hazardLabel,
    level,
    spokenAlert: buildSpokenAlert(level, distance, hazardLabel),
  };
}

export function getCuePattern(level: ProximityLevel, distanceCm: number, direction: Direction): CuePattern {
  const closeness = clamp((MAX_DISTANCE_CM - distanceCm) / (MAX_DISTANCE_CM - MIN_DISTANCE_CM), 0, 1);
  let intervalMs = 900 - closeness * 810;
  let frequencyHz = 470 + closeness * 550;
  let volume = 0.09 + closeness * 0.14;

  if (level === 'clear') {
    intervalMs = Math.max(intervalMs, 620);
    frequencyHz = Math.min(frequencyHz, 560);
    volume = 0.08;
  }
  if (level === 'critical') {
    intervalMs = Math.min(intervalMs, 200);
    frequencyHz = Math.max(frequencyHz, 900);
    volume = 0.24;
  }

  return {
    intervalMs: Math.round(intervalMs),
    frequencyHz: Math.round(frequencyHz),
    pan: direction === 'left' ? -0.75 : direction === 'right' ? 0.75 : 0,
    volume,
  };
}

export function getHapticPattern(level: ProximityLevel): number | number[] {
  if (level === 'critical') return [180, 80, 180];
  if (level === 'caution') return [70];
  return [20];
}

function readDistanceCm(value: unknown): number | null {
  const numeric = typeof value === 'number' ? value : typeof value === 'string' && value.trim() !== '' ? Number(value) : NaN;
  if (!Number.isFinite(numeric) || numeric < 0) return null;
  return clamp(Math.round(numeric), MIN_DISTANCE_CM, MAX_DISTANCE_CM);
}

/** Accepts the Pi bridge JSON contract: { distance_cm, zone, hazard_label, timestamp }. */
export function parseTelemetry(raw: unknown): LiveReading | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null;
  const record = raw as Record<string, unknown>;
  const distanceCm = readDistanceCm(record.distance_cm);
  if (distanceCm === null) return null;

  const rawZone = typeof record.zone === 'string' ? record.zone.trim().slice(0, 24) : '';
  const zone = rawZone || 'center';
  const rawHazard = typeof record.hazard_label === 'string' ? record.hazard_label.trim().slice(0, 80) : '';
  const hazardLabel = rawHazard || (distanceCm >= CAUTION_BELOW_CM ? 'Clear path' : 'Obstacle ahead');

  let timestamp = new Date().toISOString();
  if (typeof record.timestamp === 'string' && record.timestamp.trim()) {
    timestamp = record.timestamp.trim().slice(0, 40);
  } else if (typeof record.timestamp === 'number' && Number.isFinite(record.timestamp)) {
    timestamp = new Date(record.timestamp).toISOString();
  }

  return { distanceCm, zone, hazardLabel, timestamp };
}

export type BridgeTarget =
  | { ok: true; url: string; kind: 'websocket' | 'http' }
  | { ok: false; error: string };

export function parseBridgeUrl(raw: string): BridgeTarget {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: false, error: 'Enter a bridge address first, for example ws://192.168.1.50:8765.' };
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return { ok: false, error: 'Enter a full bridge address, for example ws://192.168.1.50:8765.' };
  }
  if (parsed.protocol === 'ws:' || parsed.protocol === 'wss:') {
    return { ok: true, url: parsed.toString(), kind: 'websocket' };
  }
  if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
    return { ok: true, url: parsed.toString(), kind: 'http' };
  }
  return { ok: false, error: 'Use an address that starts with ws://, wss://, http://, or https://.' };
}
