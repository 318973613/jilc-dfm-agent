// CLI async function body. Supply parser expectations via --args (see run.py).
// Read-only: never modifies/saves primitives or the project.
const args = __CLI__.args || {};
const result = { version: await eda.sys_Environment.getEditorCurrentVersion(),
  expected: args, attempts: [], status: 'unverified' };
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const attempt = async fn => {
  try { const value = await fn(); return value === undefined ? null : value; }
  catch (error) { return { error: String(error) }; }
};
// A false treeReady is diagnostic, not permission to declare an empty PCB valid.
for (let i = 0; i < 4; i++) {
  const sample = { attempt: i + 1 };
  result.attempts.push(sample);
  sample.projectReady = await attempt(() => eda.dmt_Project.waitForReady(undefined, 8000));
  sample.projectState = await attempt(() => eda.dmt_Project.getReadyState());
  sample.currentProject = await attempt(() => eda.dmt_Project.getCurrentProjectInfo());
  sample.pcbs = await attempt(() => eda.dmt_Pcb.getAllPcbsInfo());
  const pcb = Array.isArray(sample.pcbs) && sample.pcbs.length
    ? sample.pcbs.find(p => p.uuid === args.pcbUuid) || sample.pcbs[0]
    : args.pcbUuid ? { uuid: args.pcbUuid } : null;
  if (pcb) {
    sample.tabId = await attempt(() => eda.dmt_EditorControl.openDocument(pcb.uuid));
    if (typeof sample.tabId === 'string') {
      sample.activated = await attempt(() => eda.dmt_EditorControl.activateDocument(sample.tabId));
      sample.documentReady = await attempt(() => eda.dmt_EditorControl.waitForDocumentReady(sample.tabId, 8000));
      sample.readyState = await attempt(() => eda.dmt_EditorControl.getDocumentReadyState(sample.tabId));
    } else {
      sample.documentReady = false;
      sample.reason = 'openDocument returned no tab; following getAll calls are diagnostic only';
    }
    const lines = await attempt(() => eda.pcb_PrimitiveLine.getAll());
    const vias = await attempt(() => eda.pcb_PrimitiveVia.getAll());
    sample.lineCount = Array.isArray(lines) ? lines.length : null;
    sample.viaCount = Array.isArray(vias) ? vias.length : null;
    if (!Array.isArray(lines)) sample.lineError = lines;
    if (!Array.isArray(vias)) sample.viaError = vias;
    sample.objects = [];
    for (const expected of args.objects || []) {
      const pool = expected.kind === 'line' ? lines : vias;
      const primitive = Array.isArray(pool) && pool.find(p => p.getState_PrimitiveId() === expected.id);
      const mil = primitive ? (expected.kind === 'line'
        ? primitive.getState_LineWidth() : primitive.getState_Diameter()) : null;
      const mm = typeof mil === 'number' ? mil * 0.0254 : null;
      sample.objects.push({ ...expected, mil, mm,
        matches: mm !== null && Math.abs(mm - expected.mm) < 1e-6 });
    }
    sample.countsMatch = sample.lineCount === args.lineCount && sample.viaCount === args.viaCount;
    if (sample.activated === true && sample.documentReady === true && sample.countsMatch &&
        sample.objects.length > 0 && sample.objects.every(o => o.matches)) {
      result.status = 'verified';
      break;
    }
  }
  await delay((i + 1) * 2000);
}
result.reason = result.status === 'verified' ? 'PCB counts and dimensions match offline parser'
  : 'PCB readiness, primitive counts or dimensions could not be confirmed; inspect attempts';
return result;
