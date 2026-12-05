# Windows 桌面验证指南（路径 B）

默认采用离线写回：`.eprj2` 生成 `fixed.eprj2` 后进入桌面复验；`.eprj3` 文件夹工程生成完整的 `fixed.eprj3` 目录，状态保持**待桌面验证**。

## 新手最短步骤

1. 安装 Python 3.10+（勾选加入 PATH）和嘉立创EDA专业版 4.1.118+，解压本项目。
2. 打开命令提示符，进入项目目录，运行 `python -m pip install -e .`。
3. 运行 `scripts\desktop\run_windows.bat "D:\PCB工程\我的工程.eprj2"`（默认 `-Mode offline`，中文和空格路径保留双引号）。EPRJ3 可传工程目录或目录内的 `.eprj3` 索引文件，详见下节。
4. EPRJ2 按提示完成 Gerber 保存；EPRJ3 离线完成后需要在桌面客户端手动复验，不会自动运行原生 DRC 或导出 Gerber。
5. 打开打印的 `desktop_verify_report.json`，查看状态、前后原生 DRC 数量与文件哈希；需要反馈时发送该报告。

## 1. 安装准备

1. 安装 Python 3.10 或更高版本。安装程序第一页勾选 **Add python.exe to PATH**；安装后重新打开“命令提示符”。
2. 安装嘉立创EDA专业版桌面客户端，并确认版本至少为 **4.1.118**。客户端自带 CLI；启动脚本会从 PATH 和常见安装目录查找 `lceda-pro`。
3. 下载并解压本项目。在开始菜单打开“命令提示符”，进入项目文件夹，例如：

   ```bat
   cd /d "C:\Users\你的名字\Downloads\dfm-agent"
   py -m pip install -e .
   ```

   如果电脑上没有 `py` 命令，可用 `python -m pip install -e .`。

   [截图占位：Python 安装时勾选 PATH；命令提示符显示安装成功]

### 找到 `lceda-pro.exe`

通常不需要手动查找，启动器会先检查 PATH，再检查常见安装目录。如果提示找不到 CLI：

1. 打开文件资源管理器，进入 `C:\Program Files`、`C:\Program Files (x86)` 或地址栏输入 `%LOCALAPPDATA%\Programs`，在右上角搜索框搜索 `lceda-pro.exe`。也可以在“此电脑”中搜索，等待搜索完成。
2. 找到后按住 **Shift** 并右键该文件，选择“复制为路径”。确认复制的是 `lceda-pro.exe`，不是桌面客户端的其他启动程序。
3. 运行时加上 `-CliPath`，并保留引号，例如：

   ```bat
   scripts\desktop\run_windows.bat "D:\PCB工程\我的工程.eprj2" -CliPath "C:\Program Files\嘉立创EDA专业版\lceda-pro.exe"
   ```

路径里有中文或空格时也要用双引号括起来。若搜索不到该文件，请启动客户端确认安装完成；仍找不到时重新安装或更新嘉立创EDA专业版。

## 2. 运行验证

### EPRJ3 文件夹工程

可传包含 `.eprj3` 索引的工程目录，或直接传索引文件；两者都以整个所在工程目录为复制范围：

```bat
scripts\desktop\run_windows.bat "D:\PCB工程\文件夹工程" -OutputDirectory "D:\验证结果"
scripts\desktop\run_windows.bat "D:\PCB工程\文件夹工程\主板.eprj3" -OutputDirectory "D:\验证结果"
```

输出目录必须位于输入工程目录之外。程序复制整个文件夹到 `working-copy`，另在 `backup` 保留完整的修改前备份，在工作副本上运行离线检查和写回，生成 `working-copy\fixed.eprj3` **目录**。目录中的索引、原理图、库和其他文件一起保留；写回复用 `dfm_agent/writer/eprj3.py`，仅处理支持的 LINE 线宽和 VIA 外径。原工程、工作副本和备份保持原内容。包含符号链接的工程会被拒绝。

EPRJ3 即使指定 `-Mode cli` 也使用离线写回，不连接桌面 CLI。报告的 `project.format` 为 `eprj3`，`writeback_mode` 为 `offline`，并记录原工程、完整副本、备份、修复目录的路径和 SHA-256。目录哈希由相对路径、空目录和文件内容生成。正常完成离线写回后的总状态为 `partial`；`drc_before`、`drc_after`、`export_gerber` 状态均为 `pending_desktop_verification`，原生 DRC 数量为 `null`，不表示通过或零违规。

请在客户端分别打开工作副本和修复目录内的 `.eprj3` 索引，核对 PCB 并运行原生 DRC；确认后从修复工程导出 Gerber。离线检查和写回复检不能作为桌面原生 DRC 成功的证据。此自动流程完成后仍保持待桌面验证，不会自动补写桌面验证结论。

### EPRJ2 文件工程

在命令提示符运行下面的命令，把最后一项替换成你的 `.eprj2` 工程路径：

```bat
scripts\desktop\run_windows.bat "D:\PCB工程\我的工程.eprj2"
```

需要把结果放到指定位置时：

```bat
scripts\desktop\run_windows.bat "D:\PCB工程\我的工程.eprj2" -OutputDirectory "D:\PCB工程\验证结果"
```

程序会打印中文进度，并在输出位置创建一个带时间的文件夹，里面有未修改的工作副本、`working-copy\fixed.eprj2`、`check-before.json`、`fix-result.json` 和 `desktop_verify_report.json`。桌面分别打开未修改副本和 fixed.eprj2，运行原生 `PCB_Drc.checkDetailed`，Gerber 从 fixed.eprj2 导出。报告记录原工程、副本、修复文件 SHA-256，以及原生 DRC 前后数量；离线 check 结果另存，不能与原生 DRC 混作同一种计数。不要在验证过程中改动原工程。

保留原来的客户端 CLI 写回路线时，显式选择：

```bat
scripts\desktop\run_windows.bat "D:\PCB工程\我的工程.eprj2" -Mode cli
```

[截图占位：命令提示符中的步骤进度、输出文件夹中的副本与报告]

仅 `-Mode cli` 会在副本修改前备份，并提示在嘉立创EDA专业版按 **Ctrl+S**，回到命令提示符按回车。两种模式的 Gerber 保存对话框都需要把文件存到程序提示的 `gerber` 子文件夹；报告记录实际发现的文件名、完整路径和字节数。离线模式结束后会关闭流程自行创建的客户端会话。

[截图占位：客户端打开工作副本；Ctrl+S；Gerber 保存对话框中选择输出目录]

## 3. 把结果发回来

运行结束时，命令提示符会打印报告路径。把 `desktop_verify_report.json` 发回即可；如果流程失败，请同时复制命令提示符中从“失败”开始的错误和“下一步”提示。报告可能把无法识别的 DRC 数量记为 `null`，这表示客户端返回结构无法安全计数，不代表零违规。

请不要发送原工程或项目备份，除非后续排查明确需要它们。`-DryRun` 只生成本地检查报告，不会启动客户端或修改工程。

## 常见报错

| 提示或现象 | 常见原因 | 处理方法 |
|---|---|---|
| 没有找到 Python | Python 未安装，或没有加入 PATH | 安装 Python 3.10+，勾选“Add Python to PATH”，重新打开命令提示符。 |
| 找不到工程文件 | 路径拼错、文件被移动，或路径带空格但没有引号 | 复制完整路径并用双引号括起；输入应为 `.eprj2` 文件，或含 `.eprj3` 索引的目录及其索引文件。 |
| 没有找到 `lceda-pro` CLI | CLI 不在 PATH 或自动搜索的目录 | 按上文找到 `lceda-pro.exe`，用 `-CliPath "完整路径"` 指定。 |
| 无法读取客户端版本 / 版本低于要求 | 找到的不是 CLI、CLI 启动失败，或客户端版本过旧 | 在命令提示符运行 `"完整路径\lceda-pro.exe" --help`；确认显示版本号，必要时更新客户端。 |
| 工程未就绪 / 没有可打开的 PCB | 客户端尚未加载工程、工程没有 PCB，或打开超时 | 查看客户端是否弹窗或报错；手动打开工作副本并激活 PCB 后重试。 |
| 确认后工程副本与修改前备份内容相同 | 客户端没有保存到流程打开的工作副本 | 按报告里的 `working_copy_path` 核对当前项目位置，再按 **Ctrl+S**；原工程不要作为保存目标。 |
| DRC 计数为 `null` | 客户端返回的数据没有可确认的违规列表 | 这不代表零违规；保留报告中的 DRC 原始结果并发回排查。流程会停止自动修改。 |
| Gerber 文件未观察到 | 保存对话框未完成，或文件存到了其他目录 | 在客户端保存对话框中选择命令提示的 `gerber` 文件夹，完成保存后等待流程结束。 |
| 拒绝访问 / 无法创建输出目录 | 输出位置权限不足、磁盘空间不足或文件被占用 | 关闭占用工程的程序，换到自己有写入权限且空间充足的位置，并用 `-OutputDirectory "D:\验证结果"` 指定。 |

如果表格没有覆盖你的错误，把报告 JSON 和命令提示符里完整的失败原因、下一步提示一起发回。报告中的工程路径可能含有你的 Windows 用户名，分享前可以先检查并遮掉个人信息。
