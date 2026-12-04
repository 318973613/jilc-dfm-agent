const ready = await eda.dmt_Project.waitForReady(undefined, 120000);
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const target = Array.isArray(pcbs) && pcbs[0];
if (!target) return {ready, error:'No PCB document available'};
const tab = await eda.dmt_EditorControl.openDocument(target.uuid);
const activated = tab ? await eda.dmt_EditorControl.activateDocument(tab) : false;
return {ready, uuid:target.uuid, tab, activated};
