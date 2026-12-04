const f = await eda.pcb_ManufactureData.getGerberFile('quickstart-gerber');
if (!f) return {fileReturned:false};
const details = {fileReturned:true, name:f.name, type:f.type, size:f.size, constructor:f.constructor?.name};
if (typeof f.arrayBuffer === 'function') {
 const ab = await f.arrayBuffer(); details.byteLength = ab.byteLength;
}
return details;
