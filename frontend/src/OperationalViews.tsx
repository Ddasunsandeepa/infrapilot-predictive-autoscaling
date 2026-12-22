import { useEffect, useState } from 'react';
import { HistoryCharts } from './HistoryCharts';
import { ageSeconds, explainAdmission, forecastTone, type ForecastLatest } from './forecast';

type Row = Record<string, unknown>;
function format(value: unknown): string {
  if (value === null || value === undefined) return 'Unknown';
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
}
function Table({rows, columns}: {rows: Row[]; columns: string[]}) {
  return rows.length ? <div className="table-scroll"><table><thead><tr>{columns.map(c=><th key={c}>{c.replaceAll('_',' ')}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={i}>{columns.map(c=><td key={c}>{format(row[c])}</td>)}</tr>)}</tbody></table></div> : <p>No observed records available.</p>;
}
function Experiment({report}:{report:Row}) {
 const summary=(report.summary??{}) as Row;
 const modes=summary.modes&&typeof summary.modes==='object'?Object.entries(summary.modes).map(([mode,value])=>({mode,...(value as Row)})):[];
 return <details><summary>{String(report.id)} · Schema {format(summary.schema_version)} · {format(summary.runner_status)}</summary><p>Run: {format(summary.run_id)}. Missing values represent unavailable measurements. Pod-hours do not measure cloud billing.</p><Table rows={modes} columns={['mode','repetition_count','requests','failures','p95_ms','p95_ms_range','full_window_pod_hours']}/><details><summary>Full recorded evidence</summary><pre>{JSON.stringify(summary,null,2)}</pre></details><button onClick={()=>{const blob=new Blob([JSON.stringify(summary,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download=`${report.id}.json`;link.click();URL.revokeObjectURL(url);}}>Export report JSON</button></details>;
}

function ForecastDecision({latest}:{latest:ForecastLatest}) {
 const tone=forecastTone(latest);
 const age=ageSeconds(latest.generated_at, Date.now()/1000);
 const value=typeof latest.demand_rps==='number'&&Number.isFinite(latest.demand_rps)?latest.demand_rps.toFixed(2)+' req/s':'Unknown';
 return <div className="decision"><h3>Live forecast decision <span className={`status ${tone}`}>{tone==='ok'?'Used for scaling':tone==='warn'?'Not used: rejected':tone==='bad'?'Not used: unavailable':'Unknown'}</span></h3>
  <p>{explainAdmission(latest.admission_reason)}</p>
  <dl><dt>Forecast</dt><dd>{value} at +{format(latest.horizon_seconds)} s</dd>
  <dt>Age</dt><dd>{age===null?'Unknown':`${age.toFixed(0)} s (fresh limit 45 s)`}</dd>
  <dt>Model in use</dt><dd>{format(latest.effective_model)}{latest.model_override?' (explicit override)':''}</dd>
  <dt>Validation winner</dt><dd>{format(latest.validation_winner)}</dd>
  <dt>Training source</dt><dd>{format(latest.source)}</dd>
  {latest.last_error&&<><dt>Last error</dt><dd role="alert">{latest.last_error}</dd></>}</dl>
  <p className="muted">When a forecast is not used, KEDA scales on actual offered demand only. Admission is a heuristic guard, not a calibrated confidence score.</p>
  <details><summary>Raw forecast service response</summary><pre>{JSON.stringify(latest,null,2)}</pre></details></div>;
}

export function OperationalViews({page}:{page:string}) {
  const [data,setData]=useState<Row|null>(null); const [error,setError]=useState<string|null>(null);
  const [history,setHistory]=useState<Row[]>([]); const [historyError,setHistoryError]=useState<string|null>(null);
  useEffect(()=>{let active=true;setHistory([]);setHistoryError(null);const load=async()=>{if(!['Autoscaling','Predictive analytics'].includes(page))return;try{const response=await fetch('/api/v1/scaling/history',{signal:AbortSignal.timeout(8000)});if(!response.ok)throw Error(`History HTTP ${response.status}`);const value=await response.json();if(active){setHistory(Array.isArray(value.measurements)?value.measurements:[]);setHistoryError(value.error??(Object.values(value.errors??{}).some(Boolean)?JSON.stringify(value.errors):null));}}catch(e){if(active){setHistory([]);setHistoryError(String(e));}}};void load();const timer=setInterval(()=>void load(),10000);return()=>{active=false;clearInterval(timer);};},[page]);
  const endpoint:Record<string,string>={'Infrastructure':'infrastructure','Events':'events','Experiments':'experiments','Autoscaling':'scaling/history','Predictive analytics':'forecast/latest'};
  useEffect(()=>{let active=true;setData(null);setError(null); const load=async()=>{if(!endpoint[page])return;try{const r=await fetch(`/api/v1/${endpoint[page]}`,{signal:AbortSignal.timeout(8000)});if(!r.ok)throw Error(`HTTP ${r.status}`);const d=await r.json();if(active){setData(d);setError(d.error??null);}}catch(e){if(active){setData(null);setError(String(e));}}};void load();const timer=setInterval(()=>void load(),5000);return()=>{active=false;clearInterval(timer);};},[page]);
  if(!endpoint[page])return null;
  const rows=(name:string):Row[]=>Array.isArray(data?.[name])?data[name] as Row[]:[];
  return <section className="panel"><h2>{page} evidence</h2>{error&&<p role="alert">Unavailable or partial data: {error}</p>}{!data&&!error&&<p role="status">Loading observed platform data...</p>}
  {['Autoscaling','Predictive analytics'].includes(page)&&<>{historyError&&<p role="alert">Historical data partial or unavailable: {historyError}</p>}<HistoryCharts rows={history}/></>}
  {page==='Infrastructure'&&<><p>Environment: {format(data?.environment)} · Namespace: {format(data?.namespace)}</p><h3>Nodes</h3><Table rows={rows('nodes')} columns={['name','status','cpu_capacity','memory_capacity']}/><h3>Deployments</h3><Table rows={rows('deployments')} columns={['name','desired','ready','available','image']}/><h3>Pods</h3><Table rows={rows('pods')} columns={['name','phase','ready','restarts','node']}/><h3>HPA and KEDA</h3><Table rows={rows('scalers')} columns={['name','type','conditions']}/><p>Azure resources are not deployed by this local inventory.</p></>}
  {page==='Events'&&<Table rows={rows('events')} columns={['timestamp','type','reason','resource','count','message']}/>}
  {page==='Autoscaling'&&<><p>Historical observations are separate from policy recommendations.</p><Table rows={rows('measurements').slice(-60)} columns={['timestamp','actual_rps','forecast_rps','ready_replicas','desired_replicas']}/>{data?.errors&&<pre>{JSON.stringify(data.errors,null,2)}</pre>}</>}
  {page==='Predictive analytics'&&data&&<ForecastDecision latest={data as ForecastLatest}/>}
  {page==='Experiments'&&<>{rows('reports').length===0&&<p>No published experimental evidence is available.</p>}{rows('reports').map(report=><Experiment key={String(report.id)} report={report}/>)}</>}
  </section>;
}
