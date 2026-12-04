try {
 const result = await eda.pcb_Drc.checkDetailed();
 const arr = Array.isArray(result) ? result : (result?.items || result?.details || result?.results || []);
 const counts = {};
 for (const x of arr) { const k = x.ruleName || x.ruleType || x.rule || x.type || 'unknown'; counts[k] = (counts[k] || 0) + 1; }
 return {resultShape: Array.isArray(result) ? 'array' : typeof result, total:arr.length, counts, first20:arr.slice(0,20), result: arr.length > 20 ? undefined : result};
} catch (e) { return {error:e.message, name:e.name, code:e.code, stack:e.stack}; }
