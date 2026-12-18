'use client';

// The planner.html tuning bar as a read-only what-if. Off by default: the
// table shows the live nightly numbers and no math runs. On: the loaded rows
// are re-estimated in the browser (src/lib/whatif.ts) and the deltas shown.

import { cloneSettings, DEFAULT_SETTINGS, type Abc, type SsMode, type WhatIfSettings } from '@/lib/whatif.ts';

interface Props {
  on: boolean;
  onToggle: (on: boolean) => void;
  settings: WhatIfSettings;
  onChange: (s: WhatIfSettings) => void;
  changed: number | null;
}

const ABC: Abc[] = ['A', 'B', 'C'];

function NumIn({
  value,
  onChange,
  label,
  min,
  max,
  step,
  disabled,
}: {
  value: number;
  onChange: (v: number) => void;
  label: string;
  min: number;
  max: number;
  step: number;
  disabled?: boolean;
}) {
  return (
    <input
      type="number"
      aria-label={label}
      min={min}
      max={max}
      step={step}
      value={value}
      disabled={disabled}
      onChange={(e) => {
        const v = Number(e.target.value);
        if (Number.isFinite(v)) onChange(Math.min(max, Math.max(min, v)));
      }}
    />
  );
}

export default function WhatIfPanel({ on, onToggle, settings: s, onChange, changed }: Props) {
  const set = (fn: (x: WhatIfSettings) => void) => {
    const n = cloneSettings(s);
    fn(n);
    onChange(n);
  };
  return (
    <section className="whatif" aria-label="What-if tuning">
      <div className="head">
        <p>
          <strong>What-if tuning.</strong>{' '}
          {on
            ? `Estimates only, in this browser: nothing is saved or sent. ${changed ?? 0} rows in view differ from the nightly min/max.`
            : 'Off: the table shows the live nightly numbers. Turn on to try service levels, safety stock, caps, cycles and hub settings on the loaded rows.'}
        </p>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          {on && (
            <button className="btn ghost sm" onClick={() => onChange(cloneSettings(DEFAULT_SETTINGS))}>
              Reset to nightly settings
            </button>
          )}
          <label className="tog">
            <input type="checkbox" checked={on} onChange={(e) => onToggle(e.target.checked)} /> {on ? 'On' : 'Off (live nightly numbers)'}
          </label>
        </div>
      </div>
      {on && (
        <div className="controls">
          <div className="field">
            <span className="lbl">Service level A / B / C (%)</span>
            <div className="sl">
              {ABC.map((k) => (
                <NumIn
                  key={k}
                  label={`Service level ${k}`}
                  min={50}
                  max={99.9}
                  step={0.5}
                  value={s.sl[k]}
                  disabled={s.ssMode === 'weeks'}
                  onChange={(v) => set((x) => (x.sl[k] = v))}
                />
              ))}
            </div>
          </div>
          <div className="field">
            <label htmlFor="ssMode">Safety stock method</label>
            <select id="ssMode" value={s.ssMode} onChange={(e) => set((x) => (x.ssMode = e.target.value as SsMode))}>
              <option value="calc">Calculated from service level</option>
              <option value="weeks">Weeks of demand</option>
              <option value="units">Calculated × adjust %</option>
            </select>
          </div>
          {s.ssMode === 'weeks' && (
            <div className="field">
              <span className="lbl">Safety stock weeks A / B / C</span>
              <div className="sl">
                {ABC.map((k) => (
                  <NumIn key={k} label={`Safety stock weeks ${k}`} min={0} max={26} step={0.25} value={s.sw[k]} onChange={(v) => set((x) => (x.sw[k] = v))} />
                ))}
              </div>
            </div>
          )}
          {s.ssMode === 'units' && (
            <div className="field">
              <label htmlFor="ssPct">Adjust calculated safety stock (%)</label>
              <NumIn label="Adjust calculated safety stock" min={0} max={300} step={5} value={s.ssPct} onChange={(v) => set((x) => (x.ssPct = v))} />
            </div>
          )}
          {s.ssMode !== 'weeks' && (
            <div className="field">
              <span className="lbl">Safety stock cap, weeks A / B / C</span>
              <div className="sl">
                {ABC.map((k) => (
                  <NumIn key={k} label={`Safety stock cap weeks ${k}`} min={0} max={26} step={0.5} value={s.cap[k]} onChange={(v) => set((x) => (x.cap[k] = v))} />
                ))}
              </div>
            </div>
          )}
          <div className="field">
            <span className="lbl">Order cycle, weeks: drywall / steel / other</span>
            <div className="sl">
              <NumIn label="Drywall order cycle weeks" min={0.5} max={13} step={0.5} value={s.cyc.dw} onChange={(v) => set((x) => (x.cyc.dw = v))} />
              <NumIn label="Steel order cycle weeks" min={0.5} max={13} step={0.5} value={s.cyc.st} onChange={(v) => set((x) => (x.cyc.st = v))} />
              <NumIn label="Other order cycle weeks" min={0.5} max={13} step={0.5} value={s.cyc.ot} onChange={(v) => set((x) => (x.cyc.ot = v))} />
            </div>
          </div>
          <div className="field">
            <span className="lbl">Hub transfers: days typical / slow, refill weeks</span>
            <div className="sl">
              <NumIn label="Hub transfer days typical" min={0.5} max={14} step={0.5} value={s.hub.lt} onChange={(v) => set((x) => (x.hub.lt = v))} />
              <NumIn label="Hub transfer days slow" min={0.5} max={21} step={0.5} value={s.hub.lp} onChange={(v) => set((x) => (x.hub.lp = v))} />
              <NumIn label="Refill cycle weeks" min={0.5} max={4} step={0.5} value={s.hub.cyc} onChange={(v) => set((x) => (x.hub.cyc = v))} />
              <label className="tog">
                <input type="checkbox" checked={s.hub.on} onChange={(e) => set((x) => (x.hub.on = e.target.checked))} /> Hub on
              </label>
            </div>
          </div>
          <div className="field">
            <label htmlFor="minHits">Stock it if sold on at least (orders / yr)</label>
            <NumIn label="Minimum orders per year" min={1} max={52} step={1} value={s.minHits} onChange={(v) => set((x) => (x.minHits = Math.round(v)))} />
          </div>
        </div>
      )}
      {on && (
        <p className="note" style={{ margin: 0 }}>
          Safety stock is rescaled from the nightly figure (the weekly demand spread is not published), so these are
          estimates. Orders per year are not published yet, so the stock threshold keeps each row&apos;s stocked flag. The
          nightly engine stays the source of truth.
        </p>
      )}
    </section>
  );
}
