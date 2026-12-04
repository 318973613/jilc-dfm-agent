const file = await eda.pcb_ManufactureData.getGerberFile('dfm-agent-gerber');
if (!file) return {fileReturned: false};
await eda.sys_FileSystem.saveFile(file, 'dfm-agent-gerber');
return {fileReturned: true, suggestedName: 'dfm-agent-gerber'};
