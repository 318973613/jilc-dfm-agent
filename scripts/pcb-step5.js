const current = await eda.dmt_Project.getCurrentProjectInfo();
const ready = await eda.dmt_Project.getReadyState();
return {currentProjectInfo:current, readyState:ready};
