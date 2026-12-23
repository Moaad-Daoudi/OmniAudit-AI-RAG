import { Area, AreaChart, CartesianGrid, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Row } from './api'
import { kinds, metrics, month } from './model'

type ChartProps = { rows: Row[]; period: string; choose: (period: string) => void }

export default function Charts({rows,period,choose}:ChartProps) {
  const types = metrics(rows).types.map((value,i)=>({name:kinds[i],value,fill:`var(--chart${['','-2','-3'][i]})`}))
  const sum = (values:number[])=>values.reduce((a,b)=>a+b,0)
  const total = sum(types.map(t=>t.value))
  const suppliers = [...new Set(rows.map(r=>r.supplier))].map(s=>({
    name:s, count:sum(rows.filter(r=>r.supplier===s).map(r=>sum(r.types)))
  })).filter(s=>s.count).sort((a,b)=>b.count-a.count).slice(0,6)
  const dates = [...new Set(rows.map(r=>period?r.date:r.date.slice(0,7)))].sort()
  const series = dates.map(d=>({date:d,label:period?d.slice(8):month(d),
    count:sum(rows.filter(r=>r.date.startsWith(d)).map(r=>sum(r.types)))}))
  return <div className="charts">
    <section className="panel"><h2>Écarts par type</h2>
      <div className="distribution"><div aria-hidden>
        <PieChart accessibilityLayer={false} width={136} height={136}><Pie data={types} dataKey="value" innerRadius={49} outerRadius={66} isAnimationActive={false}/></PieChart>
        <strong>{total}</strong></div>
        <ul>{types.map(t=><li key={t.name}><i style={{background:t.fill}}/>{t.name} <b>{t.value}</b></li>)}</ul>
      </div>
    </section>
    <section className="panel"><h2>Écarts par fournisseur</h2>
      {!suppliers.length&&<p>Aucun écart relevé.</p>}
      {suppliers.map(s=><div className="bar" key={s.name}>{s.name}<b>{s.count}</b>
        <div><div style={{width:s.count/Math.max(1,suppliers[0].count)*100+'%'}}/></div></div>)}
    </section>
    <section className="panel"><h2>Évolution des écarts</h2>
      <div aria-hidden className="plot">
        <ResponsiveContainer width="100%" height={130} minWidth={0}>
          <AreaChart accessibilityLayer={false} data={series} margin={{top:8,right:20,left:6,bottom:0}}>
            <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 4"/>
            <XAxis dataKey="label" hide/>
            <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={22} tick={{fontSize:11,fill:'var(--muted)'}}/>
            <Tooltip cursor={false} contentStyle={{background:'var(--surface)'}}/>
            <Area dataKey="count" name="Écarts" type="linear" stroke="var(--blue)" strokeWidth={2.5} fill="var(--blue)" fillOpacity={.11} dot={{r:4,fill:'var(--surface)'}} isAnimationActive={false}/>
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <div className="months" style={{justifyContent:series.length===1?'center':'space-between'}}>{series.map(s=>period?<span key={s.date}>{s.label}<span className="sr-only">, {s.count} écarts</span></span>:
        <button key={s.date} title={s.count+' écarts'} onClick={()=>choose(s.date)}>{s.label}<span className="sr-only">, {s.count} écarts</span></button>)}</div>
      {period && <button onClick={()=>choose('')}>Tous les mois</button>}
    </section>
  </div>
}
