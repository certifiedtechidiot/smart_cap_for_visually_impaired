import { clamp, directionShortLabel, type Direction, type ProximityLevel } from '../lib/proximity';

interface RadarScopeProps {
  direction: Direction;
  distanceCm: number;
  level: ProximityLevel;
}

const CENTER_X = 180;
const CENTER_Y = 208;
const MAX_RADIUS = 160;
const LEVEL_COLORS: Record<ProximityLevel, string> = {
  clear: '#48e0c0',
  caution: '#ffc83d',
  critical: '#ff5a5f',
};

const SECTORS: Array<{ direction: Direction; start: number; end: number }> = [
  { direction: 'left', start: -84, end: -26 },
  { direction: 'center', start: -26, end: 26 },
  { direction: 'right', start: 26, end: 84 },
];

function polar(radius: number, angleDegrees: number): { x: number; y: number } {
  const angle = (angleDegrees * Math.PI) / 180;
  return {
    x: CENTER_X + radius * Math.sin(angle),
    y: CENTER_Y - radius * Math.cos(angle),
  };
}

function arcPath(radius: number): string {
  const start = polar(radius, -90);
  const end = polar(radius, 90);
  return `M ${start.x} ${start.y} A ${radius} ${radius} 0 0 1 ${end.x} ${end.y}`;
}

function wedgePath(radius: number, startAngle: number, endAngle: number): string {
  const start = polar(radius, startAngle);
  const end = polar(radius, endAngle);
  return `M ${CENTER_X} ${CENTER_Y} L ${start.x} ${start.y} A ${radius} ${radius} 0 0 1 ${end.x} ${end.y} Z`;
}

function markerPosition(direction: Direction, distanceCm: number): { x: number; y: number } {
  const closeness = clamp((distanceCm - 20) / 280, 0, 1);
  const radius = 36 + closeness * (MAX_RADIUS - 44);
  const angle = direction === 'left' ? -55 : direction === 'right' ? 55 : 0;
  return polar(radius, angle);
}

export function RadarScope({ direction, distanceCm, level }: RadarScopeProps) {
  const color = LEVEL_COLORS[level];
  const marker = markerPosition(direction, distanceCm);
  const directionLabel = directionShortLabel(direction).toLowerCase();
  const description = `Direction radar. The ${directionLabel} sector is active. The obstacle marker is ${distanceCm} centimetres away.`;

  return (
    <div className="radar-shell">
      <svg
        viewBox="0 0 360 236"
        className="h-auto w-full"
        role="img"
        aria-label={description}
        focusable="false"
      >
        <title>{description}</title>

        <g fill="none" stroke="var(--line)" strokeWidth="1.2">
          {[160, 120, 80, 40].map((radius) => (
            <path
              key={radius}
              d={arcPath(radius)}
              strokeDasharray={radius === 160 ? undefined : '3 7'}
            />
          ))}
          <line x1="18" y1={CENTER_Y} x2="342" y2={CENTER_Y} />
        </g>

        {[-84, -26, 26, 84].map((angle) => {
          const edge = polar(MAX_RADIUS, angle);
          return (
            <line
              key={angle}
              x1={CENTER_X}
              y1={CENTER_Y}
              x2={edge.x}
              y2={edge.y}
              stroke="var(--line)"
              strokeWidth="1"
              strokeDasharray="2 6"
              opacity="0.8"
            />
          );
        })}

        {SECTORS.map((sector) => {
          const active = sector.direction === direction;
          return (
            <path
              key={sector.direction}
              d={wedgePath(MAX_RADIUS, sector.start, sector.end)}
              fill={active ? color : 'rgba(255,255,255,0.018)'}
              fillOpacity={active ? 0.28 : 1}
              className={active ? 'radar-active' : undefined}
            />
          );
        })}

        <line
          x1={CENTER_X}
          y1={CENTER_Y}
          x2={marker.x}
          y2={marker.y}
          stroke={color}
          strokeWidth="2"
          strokeDasharray="2 5"
          opacity="0.75"
        />

        <circle cx={marker.x} cy={marker.y} r="18" fill={color} opacity="0.2" />
        <circle cx={marker.x} cy={marker.y} r="9.5" fill={color} stroke="var(--panel-3)" strokeWidth="3.5" />

        <circle cx={CENTER_X} cy={CENTER_Y} r="5" fill="var(--ink)" />

        <text
          x="20"
          y="229"
          fontFamily="inherit"
          fontSize="11.5"
          fontWeight="700"
          letterSpacing="1.2"
          fill={direction === 'left' ? color : 'var(--muted)'}
        >
          LEFT
        </text>
        <text
          x="180"
          y="229"
          textAnchor="middle"
          fontFamily="inherit"
          fontSize="11.5"
          fontWeight="700"
          letterSpacing="1.2"
          fill={direction === 'center' ? color : 'var(--muted)'}
        >
          AHEAD
        </text>
        <text
          x="340"
          y="229"
          textAnchor="end"
          fontFamily="inherit"
          fontSize="11.5"
          fontWeight="700"
          letterSpacing="1.2"
          fill={direction === 'right' ? color : 'var(--muted)'}
        >
          RIGHT
        </text>
      </svg>
    </div>
  );
}
