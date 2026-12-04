const ready = await eda.dmt_Project.waitForReady(undefined, 120000);
if (ready !== true) return {ready, error: '工程未在120秒内就绪'};
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const target = Array.isArray(pcbs) && pcbs[0];
if (!target || !target.uuid) return {ready, error: '工程没有可打开的PCB文档'};
const tab = await eda.dmt_EditorControl.openDocument(target.uuid);
const activated = typeof tab === 'string'
  ? await eda.dmt_EditorControl.activateDocument(tab)
  : false;
const documentReady = activated
  ? await eda.dmt_EditorControl.waitForDocumentReady(tab, 120000)
  : false;
return {ready, uuid: target.uuid, tab, activated, documentReady};
