const version = await eda.sys_Environment.getEditorCurrentVersion();
if (!version || typeof version !== 'string') throw new Error('runtime version missing or not a string: ' + JSON.stringify(version));
return { version };
