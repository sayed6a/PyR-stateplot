// Which rows are visible, and which are kept in memory. No React and no Tauri here.

export type Cell = string | null; // null: a missing value
export type Row = Cell[];

export const ROW_HEIGHT = 24;
export const BLOCK_SIZE = 256;
export const MAX_BLOCKS = 64; // at most 16,384 rows, as in the Qt shell
/** WebKit cannot lay out elements much taller than this. */
export const MAX_HEIGHT = 30_000_000;

export function contentHeight(rows: number): number {
  return Math.min(rows * ROW_HEIGHT, MAX_HEIGHT);
}

export interface Window {
  first: number;
  count: number;
  /** Where the first row is drawn. */
  top: number;
}

export function visibleWindow(scrollTop: number, viewport: number, rows: number): Window {
  const fits = Math.ceil(viewport / ROW_HEIGHT) + 1;
  const last = Math.max(0, rows - Math.floor(viewport / ROW_HEIGHT));
  const scroll = Math.max(0, scrollTop);
  if (rows * ROW_HEIGHT <= MAX_HEIGHT) {
    const first = Math.min(Math.floor(scroll / ROW_HEIGHT), last);
    return { first, count: Math.min(fits, rows - first), top: first * ROW_HEIGHT };
  }
  // Too tall to lay out: the scroll bar moves through the rows in proportion.
  const range = Math.max(1, MAX_HEIGHT - viewport);
  const first = Math.min(Math.round((Math.min(scroll, range) / range) * last), last);
  return { first, count: Math.min(fits, rows - first), top: Math.min(scroll, range) };
}

type Load = (start: number, count: number) => Promise<Row[]>;

/** Loads blocks of rows when they are needed and forgets the ones used longest ago. */
export class BlockCache {
  private blocks = new Map<number, Row[]>(); // in order of use
  private loading = new Set<number>();
  private load: Load;
  private changed: () => void;
  private failed: (error: unknown) => void;

  constructor(load: Load, changed: () => void, failed: (error: unknown) => void) {
    this.load = load;
    this.changed = changed;
    this.failed = failed;
  }

  get size(): number {
    return this.blocks.size;
  }

  row(index: number): Row | undefined {
    return this.blocks.get(Math.floor(index / BLOCK_SIZE))?.[index % BLOCK_SIZE];
  }

  /** Make sure these rows are loaded or being loaded. */
  need(first: number, count: number): void {
    const from = Math.floor(first / BLOCK_SIZE);
    const to = Math.floor((first + Math.max(1, count) - 1) / BLOCK_SIZE);
    for (let block = from; block <= to; block++) {
      const held = this.blocks.get(block);
      if (held) {
        this.blocks.delete(block); // becomes the most recently used
        this.blocks.set(block, held);
      } else if (!this.loading.has(block)) {
        this.loading.add(block);
        void this.fetch(block);
      }
    }
  }

  private async fetch(block: number): Promise<void> {
    try {
      const rows = await this.load(block * BLOCK_SIZE, BLOCK_SIZE);
      this.blocks.set(block, rows);
      for (const oldest of this.blocks.keys()) {
        if (this.blocks.size <= MAX_BLOCKS) break;
        this.blocks.delete(oldest);
      }
      this.changed();
    } catch (error) {
      this.failed(error);
    } finally {
      this.loading.delete(block);
    }
  }
}
