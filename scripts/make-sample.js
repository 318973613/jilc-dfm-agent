// Run with: lceda-pro invoke --session <id> --code-file scripts/make-sample.js
// This probe creates a project shell only; API docs state createProject does not initialize documents.
const uuid = await eda.dmt_Project.createProject('CLI Loop Sample', 'cli-loop-sample', undefined, undefined, 'CLI closure verification sample');
if (!uuid) throw new Error('DMT_Project.createProject returned undefined');
await eda.dmt_Project.waitForReady();
return await eda.dmt_Project.getProjectInfo(uuid);
