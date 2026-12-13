/**
 * Interlock's visual tokens.
 *
 * The name is the brief: an interlock is a safety device, so this borrows the
 * language of an annunciator panel — the illuminated board in a control room
 * where normal states sit unlit and only faults light up.
 *
 * That gives the one rule everything else follows: ordinary work is quiet.
 * An allowed action is barely tinted; a flagged one is amber; a refused one is
 * the only thing on screen that glows. Hierarchy comes from saturation rather
 * than from size or weight, which is why a blocked row reads instantly without
 * needing to be bigger than its neighbours.
 */

export const color = {
  // Cool slate rather than near-black: this is painted switchgear, not a void.
  panel: '#182027',
  raised: '#1F2A33',
  sunken: '#131A20',
  line: '#2C3A45',
  lineBright: '#3C4C59',

  text: '#D7E0E6',
  muted: '#7D909D',
  faint: '#5A6B78',

  // Status lamps, desaturated towards painted indicators.
  clear: '#6FA287',
  caution: '#D9A14A',
  stop: '#C8553C',
  // Waiting on a person. The one hue not otherwise used, and cool rather than
  // warm: a hold is not a fault that has happened, it is one that is asking.
  hold: '#5B8BA8',

  clearWash: 'rgba(111,162,135,0.08)',
  cautionWash: 'rgba(217,161,74,0.10)',
  stopWash: 'rgba(200,85,60,0.14)',
  holdWash: 'rgba(91,139,168,0.12)',
} as const;

export const verdictColor = {
  allowed: color.clear,
  flagged: color.caution,
  held: color.hold,
  blocked: color.stop,
} as const;

export const verdictWash = {
  allowed: 'transparent',
  flagged: color.cautionWash,
  held: color.holdWash,
  blocked: color.stopWash,
} as const;

/** What a person should call each verdict. Not the database's word for it. */
export const verdictLabel = {
  allowed: 'allowed',
  flagged: 'flagged',
  // What the panel wants from the operator, not what the database calls it.
  held: 'awaiting you',
  blocked: 'stopped',
} as const;

export const statusColor = {
  idle: color.faint,
  working: color.clear,
  halted: color.stop,
} as const;

export const space = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 18,
  xl: 28,
} as const;

/** Plex Sans for anything a person wrote; Plex Mono only for machine values. */
export const font = {
  sans: '"IBM Plex Sans", system-ui, -apple-system, sans-serif',
  mono: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
} as const;

export const type = {
  display: { fontFamily: font.sans, fontSize: 19, fontWeight: '600' as const, letterSpacing: -0.2 },
  heading: { fontFamily: font.sans, fontSize: 15, fontWeight: '600' as const },
  body: { fontFamily: font.sans, fontSize: 13.5, fontWeight: '400' as const },
  label: { fontFamily: font.sans, fontSize: 12, fontWeight: '400' as const },
  small: { fontFamily: font.sans, fontSize: 11.5, fontWeight: '400' as const },
  figure: { fontFamily: font.sans, fontSize: 22, fontWeight: '600' as const, letterSpacing: -0.5 },
  machine: { fontFamily: font.mono, fontSize: 12.5, fontWeight: '500' as const },
  machineSmall: { fontFamily: font.mono, fontSize: 11, fontWeight: '400' as const },
} as const;

/** Flush rows and hairlines. A panel, not a stack of floating cards. */
export const radius = { none: 0, tight: 2, soft: 4 } as const;
