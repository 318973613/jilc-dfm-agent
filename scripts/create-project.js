const name = 'DFM-Agent-Third-Attempt';
const uuid = await eda.dmt_Project.createProject(name, name, undefined, undefined, 'Third supervised PCB workflow attempt');
if (typeof uuid !== 'string' || !uuid) throw new Error('createProject failed: ' + JSON.stringify(uuid));
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Project.getProjectInfo(uuid);
if (!info || info.friendlyName !== name) throw new Error('project readback mismatch: ' + JSON.stringify(info));
return { uuid, info };
