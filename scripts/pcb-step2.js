const summarize = async (api, fields) => {
  const arr = (await api.getAll()) || [];
  const records = arr.map((o) => {
    const v = {};
    for (const f of fields) {
      try { if (typeof o[f] === 'function') v[f] = o[f](); else if (o[f] !== undefined) v[f] = o[f]; } catch (e) { v[f] = 'ERROR: ' + e.message; }
    }
    return v;
  });
  return {count: arr.length, records};
};
const lines = await summarize(eda.pcb_PrimitiveLine, ['getState_PrimitiveId','getState_LineWidth','getState_Width','getState_Layer','getState_LayerId']);
const vias = await summarize(eda.pcb_PrimitiveVia, ['getState_PrimitiveId','getState_HoleDiameter','getState_Diameter','getState_OuterDiameter']);
const pads = await summarize(eda.pcb_PrimitivePad, ['getState_PrimitiveId']);
const strings = await summarize(eda.pcb_PrimitiveString, ['getState_PrimitiveId']);
const distribution = {};
for (const r of lines.records) { const w = r.getState_LineWidth ?? r.getState_Width ?? 'unknown'; distribution[String(w)] = (distribution[String(w)] || 0) + 1; }
const nums = a => a.map(r=>r.getState_HoleDiameter).filter(Number.isFinite);
const outs = a => a.map(r=>r.getState_Diameter ?? r.getState_OuterDiameter).filter(Number.isFinite);
return {lines:{count:lines.count,widthDistribution:distribution,records:lines.records}, vias:{count:vias.count,minHoleDiameter:Math.min(...nums(vias.records)),minOuterDiameter:Math.min(...outs(vias.records)),records:vias.records},pads: pads.count,strings:strings.count};
