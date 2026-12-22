import { segments, type HistoryRow } from './history';

function Chart({rows, keys, title, unit}:{rows:HistoryRow[];keys:[string,string];title:string;unit:string}) {
  const lines=keys.map(key=>segments(rows,key));
  const points=lines.flat(2);
  if(!points.length)return <section><h3>{title}</h3><p>No valid historical {unit} measurements are available.</p></section>;
  const start=Math.min(...points.map(p=>p.timestamp)); const end=Math.max(...points.map(p=>p.timestamp));
  const maximum=Math.max(1,...points.map(p=>p.value));
  const x=(time:number)=>45+(time-start)/Math.max(1,end-start)*700;
  const y=(value:number)=>155-value/maximum*135;
  const colors=['#39bba5','#eaa75c'];
  return <section><h3>{title}</h3><p>{keys.map((key,i)=><span key={key} style={{color:colors[i],marginRight:20}}>{key.replaceAll('_',' ')}</span>)} · {unit}</p>
    <svg viewBox="0 0 800 190" role="img" aria-label={`${title}, ${unit}. Missing values produce gaps.`}>
      <title>{title}</title><desc>Historical measurements plotted at their actual timestamps. Missing or invalid samples are omitted and break the line.</desc>
      <line x1="45" y1="155" x2="745" y2="155" stroke="currentColor" opacity=".3"/>
      <text x="0" y="25" fill="currentColor" fontSize="11">{maximum.toFixed(1)}</text><text x="20" y="155" fill="currentColor" fontSize="11">0</text>
      {lines.map((parts,i)=>parts.map((part,j)=><g key={`${i}-${j}`}><polyline fill="none" stroke={colors[i]} strokeWidth="2" points={part.map(p=>`${x(p.timestamp)},${y(p.value)}`).join(' ')}/>{part.length===1&&<circle cx={x(part[0].timestamp)} cy={y(part[0].value)} r="3" fill={colors[i]}/>}</g>))}
      <text x="45" y="180" fill="currentColor" fontSize="11">{new Date(start*1000).toLocaleTimeString()}</text><text x="745" y="180" textAnchor="end" fill="currentColor" fontSize="11">{new Date(end*1000).toLocaleTimeString()}</text>
    </svg></section>;
}
export function HistoryCharts({rows}:{rows:HistoryRow[]}) {
 return <><Chart rows={rows} keys={['actual_rps','forecast_rps']} title="Actual and forecast demand" unit="requests/second"/><Chart rows={rows} keys={['desired_replicas','ready_replicas']} title="Desired and ready capacity" unit="replicas"/></>;
}
