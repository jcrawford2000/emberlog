// Map tiles and pins shared by the incident map and the feed map.

import { BellRing, CarFront, CircleHelp, Cross, Flame, Shield, Wrench } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { DISPATCH_CATEGORIES, type DispatchCategory } from './categories';

// Stadia Alidade Smooth Dark: a muted dark basemap drawn from OSM data, made for overlaying pins.
// {r} asks for @2x tiles on high-DPI screens. Keyless on localhost; production domains must be
// registered on the Stadia account (no key goes in the URL).
export const TILE_URL = 'https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png';
export const TILE_ATTRIBUTION =
  '&copy; <a href="https://stadiamaps.com/" target="_blank" rel="noreferrer">Stadia Maps</a> ' +
  '&copy; <a href="https://openmaptiles.org/" target="_blank" rel="noreferrer">OpenMapTiles</a> ' +
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';
export const MAX_ZOOM = 19;

export const PIN_SIZE: [number, number] = [32, 32];
// Badges sit centered on the location.
export const PIN_ANCHOR: [number, number] = [16, 16];

const PIN_ICON: Record<DispatchCategory, LucideIcon> = {
  Fire: Flame,
  EMS: Cross,
  MVC: CarFront,
  PD: Shield,
  Alarm: BellRing,
  Service: Wrench,
  Other: CircleHelp,
};

// Rendered once: Leaflet markers take HTML strings, not React elements.
const PIN_ICON_SVG = Object.fromEntries(
  DISPATCH_CATEGORIES.map((category) => [
    category,
    renderToStaticMarkup(createElement(PIN_ICON[category], { size: 18, strokeWidth: 2.25, 'aria-hidden': true })),
  ])
) as Record<DispatchCategory, string>;

/**
 * A round badge with the category's icon, in the current text color. Solid with a white icon
 * for a known location; dark, dashed and hollow for a likely (inferred) one.
 */
export function pinSvg(category: DispatchCategory, inferred: boolean): string {
  const shape = inferred
    ? 'border-2 border-dashed border-current bg-slate-900/85'
    : 'border-2 border-white bg-current [&_svg]:text-white';
  return (
    `<span class="flex h-8 w-8 items-center justify-center rounded-full shadow-md shadow-black/50 ${shape}">` +
    PIN_ICON_SVG[category] +
    '</span>'
  );
}
