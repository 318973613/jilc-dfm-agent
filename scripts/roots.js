const paths = await eda.sys_FileSystem.getProjectsPaths();
if (!Array.isArray(paths) || paths.length === 0) throw new Error('No allowed project paths returned: ' + JSON.stringify(paths));
return paths;
