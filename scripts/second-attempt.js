// Create an isolated project and explicitly initialize a PCB via createBoard.
const name = 'CLI Closure Second Attempt ' + Date.now();
const uuid = await eda.dmt_Project.createProject(name, 'cli-closure-second-attempt-' + Date.now(), undefined, undefined, 'CLI closure verification');
if (!uuid) throw new Error('DMT_Project.createProject returned undefined');
await eda.dmt_Project.waitForReady();
const boardName = await eda.dmt_Board.createBoard();
if (!boardName) throw new Error('DMT_Board.createBoard returned undefined');
await eda.dmt_Project.waitForReady();
return { projectUuid: uuid, project: await eda.dmt_Project.getProjectInfo(uuid), boardName, boards: await eda.dmt_Board.getAllBoardsInfo() };
