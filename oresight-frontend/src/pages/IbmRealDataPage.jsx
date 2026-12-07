// "IBM real data" view: MOIL mines as reported in Indian Bureau of Mines (IBM)
// MCDR inspection reports (backend /ibm/*, loaded from data/ibm/).
//
// Everything here is real and sourced: each row links to the IBM PDF it was
// transcribed from. A value the report did not state is shown as
// "not reported by IBM" -- never filled in. The rest of the app's daily
// production series stays synthetic and keeps its own labels.
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertTriangle, Database, ExternalLink, FileText, RefreshCw } from 'lucide-react';
import { api } from '../api/client';

const NOT_REPORTED = 'not reported by IBM';
const PROPOSED = 'hsl(var(--accent) / .55)';
const PROPOSED_INFERRED = 'hsl(var(--accent) / .22)';
const ACTUAL = 'hsl(var(--primary))';
const ACTUAL_INFERRED = 'hsl(var(--primary) / .38)';
const SITE_ORDER = ['balaghat', 'nagpur', 'bhandara'];

function useLoad(load, deps) {
  const [state, setState] = useState({ loading: true, error: null, data: null });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let active = true;
    setState({ loading: true, error: null, data: null });
    load().then(
      (data) => active && setState({ loading: false, error: null, data }),
      (error) => active && setState({ loading: false, error, data: null }),
    );
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);
  return { ...state, retry: () => setNonce((n) => n + 1) };
}

const num = (v, digits = 0) => (v === null || v === undefined ? null : Number(v).toLocaleString('en-IN', { maximumFractionDigits: digits }));

function Val({ value, digits = 0, unit = '' }) {
  const text = num(value, digits);
  return text === null ? <span className="muted ibm-nr">{NOT_REPORTED}</span> : <span>{text}{unit}</span>;
}

function SourceLink({ url, label = 'IBM report' }) {
  if (!url) return <span className="muted">{NOT_REPORTED}</span>;
  return <a className="ibm-src" href={url} target="_blank" rel="noreferrer" title={url}><FileText size={11} /> {label} <ExternalLink size={10} /></a>;
}

function RealBadge() {
  return <span className="pill real" data-testid="badge-real-data"><Database size={11} /> Real data · IBM MCDR</span>;
}

function Loading() {
  return <div className="card section-card" aria-label="Loading">{[38, 78, 70, 62].map((w, i) => <div className="skeleton" key={i} style={{ width: `${w}%`, marginBottom: 12 }} />)}</div>;
}

function LoadError({ error, retry }) {
  const mock = error?.error_code === 'MOCK_UNAVAILABLE';
  return <div className="error-box">
    <strong>{mock ? 'IBM data needs the live API' : 'Could not load the IBM data'}</strong>
    <p className="subhead">{mock ? error.message : `${error?.message || 'The API did not return a usable response.'} If this persists, the IBM tables may not be loaded yet (alembic upgrade head, then python -m scripts.load_ibm_data).`}</p>
    {!mock && <button className="btn small" onClick={retry} data-testid="button-retry-ibm"><RefreshCw size={13} /> Retry</button>}
  </div>;
}

function Empty({ children }) {
  return <div className="empty"><Database size={22} /><div className="subhead">{children}</div></div>;
}

function ProductionTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return <div className="ibm-tooltip">
    <div className="mono" style={{ fontWeight: 700, marginBottom: 4 }}>FY {r.fiscal_year}{r.partial_year ? ' · partial year' : ''}</div>
    <div>Proposed: <Val value={r.rom_proposed_t} /> t</div>
    <div>Actual: <Val value={r.rom_actual_t} digits={2} /> t</div>
    <div>Shortfall: {r.shortfall_pct === null ? <span className="muted">{r.partial_year ? 'not computed (partial year)' : NOT_REPORTED}</span> : `${r.shortfall_pct}%`}</div>
    {r.column_label === 'inferred_by_match' && <div className="ibm-inferred-note">Columns inferred: this report's multi-year table is unlabelled; proposed/actual were assigned because its review-year pair matches the labelled figures.</div>}
    {r.note && <div className="muted" style={{ marginTop: 4, maxWidth: 260, whiteSpace: 'normal', fontSize: 10 }}>{r.note}</div>}
  </div>;
}

function ProductionChart({ production }) {
  if (!production.length) return <Empty>No annual production rows in the IBM reports for this mine.</Empty>;
  const anyInferred = production.some((r) => r.column_label === 'inferred_by_match');
  return <>
    <div style={{ height: 290 }} data-testid="chart-ibm-production">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={production} barGap={2} maxBarSize={56}>
          <CartesianGrid stroke="hsl(var(--border))" strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="fiscal_year" tick={{ fontSize: 10, fill: 'hsl(var(--muted-foreground))' }} axisLine={false} tickLine={false} />
          <YAxis tick={{ fontSize: 10, fill: 'hsl(var(--muted-foreground))' }} axisLine={false} tickLine={false} width={58} tickFormatter={(v) => num(v)} />
          <Tooltip content={<ProductionTooltip />} cursor={{ fill: 'hsl(var(--muted) / .5)' }} />
          <Legend wrapperStyle={{ fontSize: 10 }} />
          <Bar dataKey="rom_proposed_t" name="Proposed (approved plan)" fill={PROPOSED} radius={[3, 3, 0, 0]}>
            {production.map((r) => <Cell key={r.fiscal_year} fill={r.column_label === 'inferred_by_match' ? PROPOSED_INFERRED : PROPOSED} />)}
          </Bar>
          <Bar dataKey="rom_actual_t" name="Actual (reported to IBM)" fill={ACTUAL} radius={[3, 3, 0, 0]}>
            {production.map((r) => <Cell key={r.fiscal_year} fill={r.column_label === 'inferred_by_match' ? ACTUAL_INFERRED : ACTUAL} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
    {anyInferred && <div className="footer-note" style={{ marginTop: 6 }}>Lighter bars: columns inferred by match, not labelled in the report (hover for detail).</div>}
    {production.some((r) => r.partial_year) && <div className="footer-note" style={{ marginTop: 4 }}>A partial year is shown as reported; its shortfall is not computed.</div>}
  </>;
}

function ReservesTable({ reserves }) {
  if (!reserves.length) return <Empty>No reserve figures in the IBM reports for this mine.</Empty>;
  return <div className="table-wrap"><table data-testid="table-ibm-reserves"><thead><tr><th>As on</th><th>UNFC code</th><th>Category</th><th>Kind</th><th>Tonnes</th><th title="Our mapping from the UNFC code, not IBM's">Suggested confidence*</th><th>Source</th></tr></thead><tbody>
    {reserves.map((r, i) => <tr key={i}>
      <td className="mono">{r.as_on_date}</td>
      <td className="mono">{r.unfc_code || <span className="muted">not stated</span>}</td>
      <td style={{ whiteSpace: 'normal' }}>{r.category}{r.note && <div className="muted ibm-row-note">{r.note}</div>}</td>
      <td>{r.kind}</td>
      <td><Val value={r.tonnes} digits={2} /></td>
      <td>{r.suggested_confidence === null ? <span className="muted">-</span> : r.suggested_confidence.toFixed(2)}</td>
      <td><SourceLink url={r.source_url} label={r.inspection_date || 'IBM report'} /></td>
    </tr>)}
  </tbody></table><div className="footer-note">* Derived from the UNFC code (111 → 0.95 … 333 → 0.25); not an IBM figure.</div></div>;
}

function GradesTable({ grades }) {
  if (!grades.length) return <Empty>No grade-wise figures in the IBM reports for this mine.</Empty>;
  return <div className="table-wrap"><table data-testid="table-ibm-grades"><thead><tr><th>FY</th><th>Mn grade</th><th>Opening stock t</th><th>Production t</th><th>Despatch t</th><th>Closing stock t</th><th>Ex-mine price ₹/t</th></tr></thead><tbody>
    {grades.map((g, i) => <tr key={i}>
      <td className="mono">{g.fiscal_year}</td>
      <td className="mono">{g.grade_band_mn_pct}%{g.note && <div className="muted ibm-row-note">{g.note}</div>}</td>
      <td><Val value={g.opening_stock_t} digits={3} /></td>
      <td><Val value={g.production_t} digits={3} /></td>
      <td><Val value={g.despatch_t} digits={3} /></td>
      <td><Val value={g.closing_stock_t} digits={3} /></td>
      <td><Val value={g.ex_mine_price_inr_per_t} digits={2} /></td>
    </tr>)}
  </tbody></table></div>;
}

function EquipmentTable({ equipment }) {
  if (!equipment.length) return <Empty>No machinery listed in the IBM reports for this mine.</Empty>;
  return <div className="table-wrap"><table data-testid="table-ibm-equipment"><thead><tr><th>Equipment</th><th>Count</th><th>Capacity (as printed)</th></tr></thead><tbody>
    {equipment.map((e, i) => <tr key={i}>
      <td style={{ whiteSpace: 'normal' }}>{e.equipment_type}{e.note && <div className="muted ibm-row-note">{e.note}</div>}</td>
      <td><Val value={e.count} /></td>
      <td>{e.capacity === null ? <span className="muted ibm-nr">{NOT_REPORTED}</span> : <span>{num(e.capacity, 2)} {e.capacity_unit}</span>}</td>
    </tr>)}
  </tbody></table></div>;
}

function FindingsList({ findings }) {
  if (!findings.length) return <Empty>No findings recorded for this mine.</Empty>;
  return <div data-testid="list-ibm-findings">{findings.map((f, i) => <div className="ibm-finding" key={i}>
    <div className="ibm-finding-head">
      <span className={`pill ${f.finding_type === 'violation' ? 'critical' : 'good'}`}>{f.finding_type}</span>
      <span className="mono muted" style={{ fontSize: 10 }}>{f.inspection_date || 'date not reported'}{f.rule ? ` · ${f.rule}` : ''}</span>
    </div>
    <div className="ibm-finding-text">{f.text}</div>
    <SourceLink url={f.source_url} label="IBM inspection report (PDF)" />
  </div>)}</div>;
}

function MineHeader({ mine }) {
  const facts = [
    ['IBM mine code', mine.ibm_mine_code],
    ['District', mine.district && `${mine.district}, ${mine.state}`],
    ['Working', mine.working_type],
    ['Method', mine.mining_method],
    ['Lease area', mine.lease_area_ha !== null ? `${num(mine.lease_area_ha, 4)} ha` : null],
    ['First opened', mine.first_opened],
    ['IBM regional office', mine.ibm_regional_office],
    ['Latest inspection', mine.latest_inspection_date],
  ];
  return <section className="card section-card" style={{ marginBottom: 14 }}>
    <div className="card-head">
      <div><div className="card-title">{mine.mine_name}</div><div className="card-kicker">{mine.site_key ? `MANGANEX site: ${mine.site_key}` : 'Not assigned to a MANGANEX site'} · {mine.violation_count} violation{mine.violation_count === 1 ? '' : 's'}, {mine.observation_count} observation{mine.observation_count === 1 ? '' : 's'}</div></div>
      <SourceLink url={mine.latest_report_url} label="Latest IBM report" />
    </div>
    <div className="ibm-facts">{facts.map(([k, v]) => <div key={k}><div className="stat-label">{k}</div><div>{v ?? <span className="muted ibm-nr">{NOT_REPORTED}</span>}</div></div>)}</div>
  </section>;
}

function MineDetail({ mineId }) {
  const { data, loading, error, retry } = useLoad(() => api.getIbmMine(mineId), [mineId]);
  if (loading) return <Loading />;
  if (error) return <LoadError error={error} retry={retry} />;
  return <>
    <MineHeader mine={data.mine} />
    <div className="two-col">
      <section className="card section-card" style={{ alignSelf: 'start' }}><div className="card-head"><div><div className="card-title">Run-of-mine ore: plan vs actual</div><div className="card-kicker">tonnes per fiscal year (April-March) · annual, not daily</div></div></div><ProductionChart production={data.production} /></section>
      <section className="card section-card"><div className="card-head"><div><div className="card-title">Inspection findings</div><div className="card-kicker">IBM violations and observations</div></div><AlertTriangle size={15} /></div><FindingsList findings={data.findings} /></section>
    </div>
    <div className="section-stack" style={{ marginTop: 14 }}>
      <section className="card section-card"><div className="card-head"><div><div className="card-title">Reserves and resources</div><div className="card-kicker">by UNFC code · mine level, no polygons</div></div></div><ReservesTable reserves={data.reserves} /></section>
      <div className="two-col">
        <section className="card section-card"><div className="card-head"><div><div className="card-title">Ore by Mn grade band</div><div className="card-kicker">stocks, production, despatch, ex-mine price</div></div></div><GradesTable grades={data.grades} /></section>
        <section className="card section-card"><div className="card-head"><div><div className="card-title">Equipment roster</div><div className="card-kicker">machinery listed in the report</div></div></div><EquipmentTable equipment={data.equipment} /></section>
      </div>
    </div>
  </>;
}

export default function IbmRealDataPage() {
  const [params, setParams] = useSearchParams();
  const { data: mines, loading, error, retry } = useLoad(() => api.getIbmMines(), []);
  const groups = useMemo(() => {
    const out = {};
    for (const m of mines || []) (out[m.site_key || 'unassigned'] ||= []).push(m);
    return [...SITE_ORDER.filter((k) => out[k]).map((k) => [k, out[k]]), ...Object.entries(out).filter(([k]) => !SITE_ORDER.includes(k))];
  }, [mines]);
  const selected = params.get('mine') || mines?.[0]?.mine_id;

  return <main className="page">
    <div className="page-head">
      <div>
        <div className="eyebrow">Indian Bureau of Mines · MCDR inspection reports</div>
        <h1>Real mine data</h1>
        <p className="subhead">MOIL mines as IBM inspectors reported them: plan vs actual ore, reserves, grades, machinery and findings. Each figure links to the report PDF it was transcribed from; anything a report did not state reads “{NOT_REPORTED}”.</p>
      </div>
      <RealBadge />
    </div>
    <div className="alert-strip" style={{ marginBottom: 14 }}><AlertTriangle size={15} /><span>Annual figures from inspection reports, years differ by mine. The dashboard's daily production, equipment fleet and reserve zones remain synthetic demo data. Values were read from PDFs automatically and spot-checked; verify against the linked report before quoting.</span></div>
    {loading ? <Loading /> : error ? <LoadError error={error} retry={retry} /> : !mines.length ? <Empty>The IBM tables are empty. Run python -m scripts.load_ibm_data.</Empty> : <>
      <div className="card section-card" style={{ marginBottom: 14 }}>
        <div className="filter-row">
          <label className="stat-label" htmlFor="ibm-mine">Mine</label>
          <select id="ibm-mine" className="select" value={selected} onChange={(e) => setParams({ mine: e.target.value })} data-testid="select-ibm-mine">
            {groups.map(([key, list]) => <optgroup key={key} label={key === 'unassigned' ? 'Not assigned to a site' : key[0].toUpperCase() + key.slice(1)}>
              {list.map((m) => <option key={m.mine_id} value={m.mine_id}>{m.mine_name}</option>)}
            </optgroup>)}
          </select>
          <span className="muted" style={{ fontSize: 10 }}>{mines.length} mines · {mines.reduce((n, m) => n + m.violation_count, 0)} violations on record</span>
        </div>
      </div>
      {selected && <MineDetail mineId={selected} key={selected} />}
    </>}
  </main>;
}
