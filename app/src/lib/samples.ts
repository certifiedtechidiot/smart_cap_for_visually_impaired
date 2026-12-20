import type { SafetyAnalysis } from '../types';

export type SampleId = 'medicine' | 'warning' | 'crosswalk' | 'lowlight';

export interface SampleScenario {
  id: SampleId;
  label: string;
  shortLabel: string;
  blurb: string;
  imageSrc: string;
  imageAlt: string;
  analysis: SafetyAnalysis;
}

function svgDataUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg.trim())}`;
}

/* All four scenes below are invented for this demo. They do not show real labels, real places, or real people. */

const MEDICINE_SVG = svgDataUrl(`
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#dbe7f0"/>
      <stop offset="1" stop-color="#b7c9d8"/>
    </linearGradient>
  </defs>
  <rect width="800" height="500" fill="url(#bg)"/>
  <rect x="66" y="44" width="668" height="414" rx="22" fill="#ffffff" stroke="#18222e" stroke-width="5"/>
  <rect x="66" y="44" width="668" height="74" rx="22" fill="#123a5c"/>
  <rect x="66" y="92" width="668" height="26" fill="#123a5c"/>
  <text x="100" y="92" font-family="Arial, Helvetica, sans-serif" font-size="25" font-weight="700" fill="#ffffff" letter-spacing="2">RIVERBEND PHARMACY</text>
  <rect x="492" y="62" width="214" height="34" rx="17" fill="#ffe28a"/>
  <text x="599" y="85" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="15" font-weight="700" fill="#1a1300">SYNTHETIC SAMPLE</text>
  <text x="104" y="176" font-family="Arial, Helvetica, sans-serif" font-size="53" font-weight="700" fill="#0e1a24">Amoxicillin 500 mg</text>
  <text x="106" y="212" font-family="Arial, Helvetica, sans-serif" font-size="24" fill="#44576a">Capsules · 10 day supply</text>
  <line x1="104" y1="236" x2="696" y2="236" stroke="#c8d4de" stroke-width="3"/>
  <text x="104" y="286" font-family="Arial, Helvetica, sans-serif" font-size="32" font-weight="700" fill="#0e1a24">Take 1 capsule 3 times a day</text>
  <text x="104" y="326" font-family="Arial, Helvetica, sans-serif" font-size="27" fill="#1e3346">Take with food. Do not take with dairy.</text>
  <text x="104" y="364" font-family="Arial, Helvetica, sans-serif" font-size="27" fill="#1e3346">Finish all 10 days. Keep out of reach of children.</text>
  <g fill="#0e1a24">
    <rect x="104" y="396" width="5" height="38"/><rect x="114" y="396" width="2" height="38"/><rect x="121" y="396" width="7" height="38"/><rect x="132" y="396" width="3" height="38"/><rect x="140" y="396" width="4" height="38"/><rect x="149" y="396" width="8" height="38"/><rect x="161" y="396" width="2" height="38"/><rect x="168" y="396" width="5" height="38"/><rect x="178" y="396" width="3" height="38"/><rect x="186" y="396" width="6" height="38"/><rect x="197" y="396" width="2" height="38"/><rect x="204" y="396" width="4" height="38"/>
  </g>
  <text x="696" y="424" text-anchor="end" font-family="Arial, Helvetica, sans-serif" font-size="16" fill="#64798c">Fictional label · not for real use</text>
</svg>
`);

const WARNING_SVG = svgDataUrl(`
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <rect width="800" height="500" fill="#ffd21f"/>
  <rect x="24" y="24" width="752" height="452" rx="10" fill="none" stroke="#141414" stroke-width="10"/>
  <rect x="24" y="24" width="752" height="86" rx="10" fill="#141414"/>
  <rect x="24" y="80" width="752" height="30" fill="#141414"/>
  <g transform="translate(74 92)">
    <path d="M0 -34 L36 28 L-36 28 Z" fill="#ffd21f" stroke="#ffd21f" stroke-width="8" stroke-linejoin="round"/>
    <rect x="-4" y="-15" width="8" height="24" rx="3" fill="#141414"/>
    <circle cx="0" cy="18" r="4.5" fill="#141414"/>
  </g>
  <text x="134" y="77" font-family="Arial, Helvetica, sans-serif" font-size="29" font-weight="700" fill="#ffffff" letter-spacing="3">PUBLIC WARNING</text>
  <rect x="540" y="46" width="204" height="34" rx="17" fill="#ffd21f"/>
  <text x="642" y="69" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="15" font-weight="700" fill="#141414">SYNTHETIC SAMPLE</text>
  <text x="400" y="180" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="56" font-weight="700" fill="#141414">WATER NOT SAFE</text>
  <text x="400" y="242" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="56" font-weight="700" fill="#141414">TO DRINK</text>
  <rect x="86" y="278" width="628" height="4" fill="#141414"/>
  <text x="400" y="330" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="31" font-weight="700" fill="#141414">Boil water for 1 full minute before drinking.</text>
  <text x="400" y="374" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="28" fill="#141414">Do not use tap water for baby formula.</text>
  <text x="400" y="422" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="28" font-weight="700" fill="#141414">Until further notice.</text>
  <text x="400" y="457" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="15" fill="#4b3d00">Fictional notice for demonstration only</text>
</svg>
`);

const CROSSWALK_SVG = svgDataUrl(`
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1c2a3c"/>
      <stop offset="1" stop-color="#7d8fa3"/>
    </linearGradient>
    <linearGradient id="road" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#2b333d"/>
      <stop offset="1" stop-color="#151a20"/>
    </linearGradient>
  </defs>
  <rect width="800" height="300" fill="url(#sky)"/>
  <g fill="#263342">
    <rect x="0" y="112" width="120" height="160"/><rect x="136" y="70" width="104" height="202"/><rect x="256" y="130" width="96" height="142"/><rect x="452" y="96" width="112" height="176"/><rect x="580" y="54" width="100" height="218"/><rect x="696" y="126" width="104" height="146"/>
  </g>
  <g fill="#f6d57a" opacity="0.85">
    <rect x="154" y="92" width="16" height="20"/><rect x="188" y="92" width="16" height="20"/><rect x="154" y="132" width="16" height="20"/><rect x="188" y="132" width="16" height="20"/><rect x="600" y="78" width="16" height="20"/><rect x="634" y="78" width="16" height="20"/><rect x="600" y="120" width="16" height="20"/><rect x="634" y="120" width="16" height="20"/><rect x="478" y="126" width="16" height="20"/><rect x="512" y="126" width="16" height="20"/>
  </g>
  <rect x="0" y="258" width="800" height="36" fill="#aab3bc"/>
  <rect x="0" y="286" width="800" height="14" fill="#d7dde2"/>
  <rect x="0" y="300" width="800" height="200" fill="url(#road)"/>
  <g fill="#f1f3f5">
    <polygon points="318,314 339,314 282,500 184,500"/>
    <polygon points="362,314 383,314 354,500 288,500"/>
    <polygon points="406,314 427,314 426,500 392,500"/>
    <polygon points="450,314 471,314 498,500 496,500"/>
    <polygon points="494,314 515,314 570,500 600,500"/>
  </g>
  <g>
    <rect x="36" y="306" width="206" height="82" rx="22" fill="#2f6fe4"/>
    <path d="M86 312 Q102 264 148 264 L202 264 Q236 268 252 312 Z" fill="#3f83f4"/>
    <path d="M104 306 Q116 276 150 276 L198 276 Q220 280 232 306 Z" fill="#b8d7ff"/>
    <circle cx="86" cy="388" r="25" fill="#10151b"/><circle cx="86" cy="388" r="11" fill="#9aa6b2"/>
    <circle cx="204" cy="388" r="25" fill="#10151b"/><circle cx="204" cy="388" r="11" fill="#9aa6b2"/>
    <circle cx="240" cy="334" r="11" fill="#ffe27a"/>
    <rect x="36" y="342" width="16" height="12" rx="4" fill="#ff5b5b"/>
  </g>
  <g>
    <polygon points="558,312 528,418 590,418" fill="#ff7a1a"/>
    <polygon points="550,337 536,378 580,378 567,337" fill="#fff7e6"/>
    <rect x="514" y="414" width="102" height="17" rx="6" fill="#d8550a"/>
    <ellipse cx="565" cy="438" rx="78" ry="12" fill="#0d1117" opacity="0.35"/>
  </g>
  <rect x="42" y="40" width="270" height="38" rx="19" fill="#0d1117" opacity="0.9"/>
  <text x="177" y="65" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="16" font-weight="700" fill="#ffffff" letter-spacing="1.5">SYNTHETIC SAMPLE SCENE</text>
</svg>
`);

const LOWLIGHT_SVG = svgDataUrl(`
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">
  <defs>
    <linearGradient id="night" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#12161c"/>
      <stop offset="1" stop-color="#262a31"/>
    </linearGradient>
    <filter id="soft" x="-20%" y="-20%" width="140%" height="140%">
      <feGaussianBlur stdDeviation="13"/>
    </filter>
    <filter id="verySoft" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="24"/>
    </filter>
  </defs>
  <rect width="800" height="500" fill="url(#night)"/>
  <circle cx="650" cy="110" r="95" fill="#b98a45" opacity="0.35" filter="url(#verySoft)"/>
  <g filter="url(#soft)" opacity="0.85">
    <rect x="150" y="120" width="440" height="260" rx="20" fill="#bfc6cd" opacity="0.26"/>
    <rect x="205" y="175" width="270" height="30" rx="12" fill="#e4e8ec" opacity="0.55"/>
    <rect x="205" y="230" width="330" height="22" rx="10" fill="#e4e8ec" opacity="0.45"/>
    <rect x="205" y="276" width="240" height="22" rx="10" fill="#e4e8ec" opacity="0.4"/>
    <circle cx="560" cy="300" r="34" fill="#ffbb55" opacity="0.55"/>
  </g>
  <g filter="url(#soft)" opacity="0.5">
    <polygon points="360,360 420,360 470,500 310,500" fill="#090b0e"/>
  </g>
  <rect x="42" y="40" width="330" height="38" rx="19" fill="#0d1117" opacity="0.94"/>
  <text x="207" y="65" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="16" font-weight="700" fill="#ffffff" letter-spacing="1.5">LOW-LIGHT / BLURRY TEST SAMPLE</text>
</svg>
`);

export const SAMPLES: SampleScenario[] = [
  {
    id: 'medicine',
    label: 'Medicine Dosage Label',
    shortLabel: 'Medicine label',
    blurb: 'Synthetic dosage label with a timing and food warning.',
    imageSrc: MEDICINE_SVG,
    imageAlt:
      'Synthetic pharmacy label for a fictional medicine. It reads Amoxicillin 500 mg. Take 1 capsule 3 times a day. Take with food. Do not take with dairy. Finish all 10 days.',
    analysis: {
      title: 'Medicine dosage label',
      critical: {
        level: 'caution',
        heading: 'Dosage check — confirm before you take it',
        detail:
          'This synthetic label says Amoxicillin 500 mg. Take 1 capsule 3 times a day for 10 days. Take it with food. Do not take it with dairy.',
      },
      summary:
        'This is a made-up medicine label. It lists a 500 mg capsule, taken three times a day for ten days. It says to take it with food and not with dairy.',
      nextStep:
        'Show this label to a pharmacist or doctor before taking any medicine. Do not start, stop, or change a medicine based only on this app.',
      spokenText:
        'Safety first. Dosage check. This synthetic label says Amoxicillin 500 milligrams. Take 1 capsule 3 times a day for 10 days. Take it with food. Do not take it with dairy. Next step. Show this label to a pharmacist or doctor before taking any medicine. Do not start, stop, or change a medicine based only on this app.',
      sourceLabel: 'Synthetic sample',
    },
  },
  {
    id: 'warning',
    label: 'Public Warning Notice',
    shortLabel: 'Warning notice',
    blurb: 'Synthetic water safety notice with a clear “do not drink” warning.',
    imageSrc: WARNING_SVG,
    imageAlt:
      'Synthetic yellow public warning notice. It reads: Water not safe to drink. Boil water for 1 full minute before drinking. Do not use tap water for baby formula. Until further notice.',
    analysis: {
      title: 'Public warning notice',
      critical: {
        level: 'critical',
        heading: 'Do not drink the tap water',
        detail:
          'The notice says the water is not safe to drink. Boil water for 1 full minute before drinking. Do not use tap water for baby formula. This warning stays active until further notice.',
      },
      summary:
        'This is a made-up public warning about tap water. It says the water is not safe to drink unless it is boiled for one full minute first. It also says not to use tap water for baby formula.',
      nextStep:
        'Use boiled water, or another safe water source, until the warning ends. Tell someone you trust if you cannot boil water yourself. For real warnings, contact your local water authority.',
      spokenText:
        'Critical. Safety first. Do not drink the tap water. The notice says the water is not safe to drink. Boil water for 1 full minute before drinking. Do not use tap water for baby formula. This warning stays active until further notice. Next step. Use boiled water, or another safe water source, until the warning ends. For real warnings, contact your local water authority.',
      sourceLabel: 'Synthetic sample',
    },
  },
  {
    id: 'crosswalk',
    label: 'Crosswalk Obstacle Scene',
    shortLabel: 'Crosswalk scene',
    blurb: 'Synthetic street scene with a cone blocking part of a crossing.',
    imageSrc: CROSSWALK_SVG,
    imageAlt:
      'Synthetic drawing of a crosswalk. An orange traffic cone blocks the right half of the crossing about three steps ahead. A blue car waits on the left.',
    analysis: {
      title: 'Crosswalk obstacle scene',
      critical: {
        level: 'critical',
        heading: 'Crossing blocked on the right — stop',
        detail:
          'A traffic cone blocks the right half of the crosswalk about 3 steps ahead. A blue car is waiting on your left. The left half of the crossing looks open.',
      },
      summary:
        'This is a made-up crosswalk scene. You are at the curb. A cone blocks the right side of the crossing, about three steps ahead. A blue car is stopped on your left.',
      nextStep:
        'Stop at the curb. Move to the left half of the crossing to pass the cone. Listen for traffic and cross only when the road is safe.',
      spokenText:
        'Critical. Safety first. Crossing blocked on the right. Stop. A traffic cone blocks the right half of the crosswalk about 3 steps ahead. A blue car is waiting on your left. The left half of the crossing looks open. Next step. Stop at the curb. Move to the left half of the crossing to pass the cone. Listen for traffic and cross only when the road is safe.',
      sourceLabel: 'Synthetic sample',
    },
  },
  {
    id: 'lowlight',
    label: 'Blurry / Low-Light Test',
    shortLabel: 'Blurry test',
    blurb: 'A dark, blurred sample that checks the low-quality warning path.',
    imageSrc: LOWLIGHT_SVG,
    imageAlt: 'Synthetic dark and blurred sample image. Nothing in it can be read with confidence.',
    analysis: {
      title: 'Low-quality image test',
      critical: {
        level: 'caution',
        heading: 'Image is too dark and blurry to read safely',
        detail:
          'This synthetic sample is dark and out of focus. LumaGuide cannot confirm any text or obstacle in it. A guess here could be unsafe.',
      },
      summary:
        'The photo is too dark and blurred to check. The app cannot tell you what is in it without guessing.',
      nextStep:
        'Move to a brighter place. Hold the phone steady with both hands. Take a new photo, or ask someone nearby for help. Do not use this result for a safety decision.',
      spokenText:
        'Caution. Safety first. Image is too dark and blurry to read safely. The app cannot confirm any text or obstacle in it. Next step. Move to a brighter place. Hold the phone steady with both hands. Take a new photo, and do not use this result for a safety decision.',
      sourceLabel: 'Synthetic sample',
    },
  },
];
