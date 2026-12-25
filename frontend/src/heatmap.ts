/**
 * Paints the forecast grid onto a small canvas that the map stretches over the corridor.
 *
 * All 49 hours are already in memory, and each pixel's four neighboring cells are worked
 * out once. A slider move therefore only blends numbers, which takes about a millisecond.
 */

import type { Heatmap, LonLat } from "./api";
import { LAYERS, type Layer, RISK_COLOR, RISKS, toRiskScale, UNKNOWN_COLOR } from "./risk";

const LONGEST_SIDE_PX = 400;
const COLOR_STEPS = 256;
const MAX_LEVEL = 4;
const LOWEST_ALPHA = 70; // Low risk stays faint, so real weather stands out.
const HIGHEST_ALPHA = 200;

export class HeatmapPainter {
  readonly canvas = document.createElement("canvas");
  /** Clockwise from the top left, as MapLibre expects. */
  readonly corners: [LonLat, LonLat, LonLat, LonLat];

  private readonly context: CanvasRenderingContext2D;
  private readonly image: ImageData;
  private readonly blend: Blend;
  private readonly levels = new Map<Layer, Float32Array>();

  constructor(private readonly heatmap: Heatmap) {
    const { cells, step_degrees: step } = heatmap;
    const lats = cells.map((cell) => cell.lat);
    const lons = cells.map((cell) => cell.lon);
    // One extra step on each side leaves room for the edge to fade out.
    const [south, north] = [Math.min(...lats) - step, Math.max(...lats) + step];
    const [west, east] = [Math.min(...lons) - step, Math.max(...lons) + step];
    this.corners = [[west, north], [east, north], [east, south], [west, south]];

    const spanX = ((east - west) * Math.PI) / 180;
    const spanY = mercator(north) - mercator(south);
    const scale = LONGEST_SIDE_PX / Math.max(spanX, spanY);
    this.canvas.width = Math.round(spanX * scale);
    this.canvas.height = Math.round(spanY * scale);
    // Pixels are written by the CPU and copied to the map each frame. Keeping the canvas in
    // CPU memory avoids a slow trip through the GPU.
    this.context = this.canvas.getContext("2d", { willReadFrequently: true })!;
    this.image = this.context.createImageData(this.canvas.width, this.canvas.height);
    this.blend = buildBlend(heatmap, this.canvas.width, this.canvas.height, {
      south,
      north,
      west,
      east,
    });
  }

  /** `hour` can fall between forecast hours, so playback stays smooth. */
  paint(layer: Layer, hour: number): void {
    const levels = this.levelsFor(layer);
    const columns = this.heatmap.hours + 1;
    const first = Math.min(Math.floor(hour), this.heatmap.hours);
    const second = Math.min(first + 1, this.heatmap.hours);
    const share = hour - first;
    const { cells, weights, coverage } = this.blend;
    const pixels = this.image.data;

    for (let pixel = 0; pixel < coverage.length; pixel++) {
      const covered = coverage[pixel]!;
      const target = pixel * 4;
      if (covered === 0) continue; // Outside the corridor: stays transparent.

      let sum = 0;
      let known = 0;
      let total = 0;
      for (let corner = 0; corner < 4; corner++) {
        const weight = weights[target + corner]!;
        if (weight === 0) continue;
        total += weight;
        const row = cells[target + corner]! * columns;
        const now = levels[row + first]!;
        const next = levels[row + second]!;
        const value = now + (next - now) * share;
        if (Number.isNaN(value)) continue;
        sum += value * weight;
        known += weight;
      }

      // Mostly missing data shows as grey, never as low risk.
      const color =
        known === 0 || known < total / 2
          ? UNKNOWN_INDEX
          : Math.min(Math.round((sum / known / MAX_LEVEL) * (COLOR_STEPS - 1)), COLOR_STEPS - 1);
      pixels[target] = COLORS[color * 4]!;
      pixels[target + 1] = COLORS[color * 4 + 1]!;
      pixels[target + 2] = COLORS[color * 4 + 2]!;
      pixels[target + 3] = COLORS[color * 4 + 3]! * covered;
    }
    this.context.putImageData(this.image, 0, 0);
  }

  private levelsFor(layer: Layer): Float32Array {
    let levels = this.levels.get(layer);
    if (!levels) {
      levels = buildLevels(this.heatmap, layer);
      this.levels.set(layer, levels);
    }
    return levels;
  }
}

interface Blend {
  cells: Int32Array; // Four cell indexes per pixel.
  weights: Float32Array; // Their weights, 0 where there is no cell.
  coverage: Float32Array; // How far inside the corridor the pixel is, from 0 to 1.
}

interface Bounds {
  south: number;
  north: number;
  west: number;
  east: number;
}

export function buildLevels(heatmap: Heatmap, layer: Layer): Float32Array {
  const columns = heatmap.hours + 1;
  const levels = new Float32Array(heatmap.cells.length * columns).fill(Number.NaN);
  heatmap.cells.forEach((cell, row) => {
    cell[layer].forEach((value, hour) => {
      if (value === null) return;
      levels[row * columns + hour] =
        layer === "risk" ? value : toRiskScale(value, LAYERS[layer].bands);
    });
  });
  return levels;
}

export function buildBlend(heatmap: Heatmap, width: number, height: number, box: Bounds): Blend {
  const step = heatmap.step_degrees;
  const index = new Map(
    heatmap.cells.map((cell, i) => [
      key(Math.round((cell.lat - box.south) / step), Math.round((cell.lon - box.west) / step)),
      i,
    ]),
  );
  const cells = new Int32Array(width * height * 4);
  const weights = new Float32Array(width * height * 4);
  const coverage = new Float32Array(width * height);
  const top = mercator(box.north);
  const bottom = mercator(box.south);

  for (let y = 0; y < height; y++) {
    const lat = inverseMercator(top + ((bottom - top) * (y + 0.5)) / height);
    const rowAt = (lat - box.south) / step;
    const row = Math.floor(rowAt);
    for (let x = 0; x < width; x++) {
      const columnAt = ((box.east - box.west) * (x + 0.5)) / width / step;
      const column = Math.floor(columnAt);
      const pixel = y * width + x;
      for (let corner = 0; corner < 4; corner++) {
        const up = corner >> 1;
        const right = corner & 1;
        const cell = index.get(key(row + up, column + right));
        if (cell === undefined) continue;
        const weight =
          (up ? rowAt - row : 1 - rowAt + row) * (right ? columnAt - column : 1 - columnAt + column);
        cells[pixel * 4 + corner] = cell;
        weights[pixel * 4 + corner] = weight;
        coverage[pixel]! += weight;
      }
    }
  }
  // The strip can be one cell wide, so only its outer half fades out.
  for (let i = 0; i < coverage.length; i++) coverage[i] = Math.min(coverage[i]! * 2, 1);
  return { cells, weights, coverage };
}

function key(row: number, column: number): number {
  return row * 100_000 + column;
}

function mercator(lat: number): number {
  return Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
}

function inverseMercator(y: number): number {
  return (Math.atan(Math.exp(y)) * 360) / Math.PI - 90;
}

const UNKNOWN_INDEX = COLOR_STEPS;
const COLORS = buildColors();

function buildColors(): Uint8ClampedArray {
  const stops = RISKS.map((risk) => parseHex(RISK_COLOR[risk]));
  const colors = new Uint8ClampedArray((COLOR_STEPS + 1) * 4);
  for (let i = 0; i < COLOR_STEPS; i++) {
    const level = (i / (COLOR_STEPS - 1)) * MAX_LEVEL;
    const lower = Math.min(Math.floor(level), MAX_LEVEL - 1);
    const share = level - lower;
    for (let channel = 0; channel < 3; channel++) {
      const from = stops[lower]![channel]!;
      colors[i * 4 + channel] = from + (stops[lower + 1]![channel]! - from) * share;
    }
    const strength = Math.min(level / 2, 1); // Full strength from High upward.
    colors[i * 4 + 3] = LOWEST_ALPHA + (HIGHEST_ALPHA - LOWEST_ALPHA) * strength;
  }
  colors.set([...parseHex(UNKNOWN_COLOR), 130], UNKNOWN_INDEX * 4);
  return colors;
}

function parseHex(hex: string): number[] {
  return [1, 3, 5].map((start) => Number.parseInt(hex.slice(start, start + 2), 16));
}
