const ids = await eda.dmt_Project.getAllProjectsUuid();
if (!Array.isArray(ids)) throw new Error('project list not array: ' + JSON.stringify(ids));
const found = [];
for (const id of ids) { const info = await eda.dmt_Project.getProjectInfo(id); if (info?.friendlyName === 'DFM-Agent-Third-Attempt') found.push({id, info}); }
return {found};
