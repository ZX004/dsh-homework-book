# 学习通作业书本（dsh-homework-book）

在 DeepSeek Harness（DSH）界面右上角放一个书本图标，点开就能看学习通**置顶课程**的作业和考试。

![面板预览](assets/screenshot-1.png)

> 非官方插件，与超星/学习通没有关联。插件只读取作业和考试信息，**不会自动提交作业、交卷或修改任何学习通数据**。

> **置顶课程限制：** 当前版本只可靠读取学习通里**已置顶**的课程。未置顶的课程可能无法识别，或读取出错、内容混乱；请先在学习通中置顶你要查看的课程，再点击刷新。该限制计划在后续版本中改进。

## 功能

- 书本图标在右上角，和原生的时钟、三点菜单并排；红色角标显示未完成数量
- 三个作业分组：**未完成**、**已完成 · 还未截止**、**历史**，点标题可折叠/展开
- **考试**单独一栏，放在未完成下面；未完成考试显示剩余时间，已完成考试暗淡显示
- 当前只可靠支持学习通里**已置顶**的课程；未置顶课程可能无法识别或读取混乱
- 面板右上角有刷新按钮：点一下执行一次只读抓取，图标会一直旋转到抓取结束
- 登录失效时，面板里会出现「登录学习通」按钮，点击后弹出一个 Edge 窗口，在窗口里登录即可
- 双击作业或考试行，打开对应的学习通页面
- 面板每 60 秒读取一次本地数据（**不会自动抓取**，抓取只在点击刷新时进行）
- 所有数据、登录态都保存在本机

## 环境要求

| 项 | 说明 |
|---|---|
| DSH | 在 DSH Desktop **0.2.2-rc.5** 上测试；0.1.0 已在 **0.4.0-rc.1** 上通过隔离 profile 安装检查 |
| 系统 | Windows 10/11（脚本默认使用系统自带的 Microsoft Edge） |
| Python | 3.10 及以上 |
| Python 依赖 | `pip install -r scraper/requirements.txt`（需要 `playwright` 和 `lxml`） |
| 网络 | 能访问学习通 |

> 插件本身不提交作业；抓取需要登录你的学习通账号。登录窗口使用独立的 Edge 配置目录，不影响你平时用的浏览器。

## 安装

### 本地目录安装

1. 解压/克隆本仓库，进入 `dsh-homework-book` 目录
2. 打开 DSH 的 **Plugins → Add plugin**，选择这个目录
3. 在插件列表里确认「学习通作业书本」已启用
4. 回到会话页，右上角应该出现书本图标

### 发布到 npm 之后

```sh
dsh plugin --profile <你的profile> add dsh-homework-book
```

DSH Desktop 里建议直接在 Plugins 页面搜索/安装，避免 CLI 和桌面应用同时改同一个 profile。

## 首次使用

1. 先在学习通中置顶要查看的课程；当前只可靠读取置顶课程，未置顶课程可能无法识别或读取混乱
2. 点右上角图标打开面板
3. 第一次还没有数据，点击面板右上角的**刷新按钮**
4. 如果提示登录失效，点面板里的**登录学习通**，在弹出的 Edge 窗口里用手机号 + 密码登录
5. 看到进入个人空间后窗口会自动关闭，插件随后自动抓取一次
6. 以后数据没有变化时不需要重新登录；登录过期时再点登录即可

默认数据目录：

```
%USERPROFILE%\.chaoxing-homework          (Windows)
~/.chaoxing-homework                      (macOS / Linux)
```

其中：

```
.chaoxing-homework/
  data/homework.json     ← 插件读取的数据
  data/storage_state.json ← 学习通登录态（敏感，不要外传）
  profile/               ← 独立 Edge 配置目录（含登录态）
  logs/                  ← 日志
```

## 配置（可选）

默认情况下不需要改任何配置。如果要把数据放到别的位置，或 Python 不在 PATH 里，在 profile 的 `cordis.patch.yml` 里给这一行加 `config`：

```yaml
- insert:
    - id: homework-book
      name: dsh-homework-book
      config:
        homeDir: 'D:/chaoxing-homework'          # 数据根目录
        # dataPath: 'D:/.../data/homework.json'  # 直接指定 homework.json（优先生效）
        # pythonPath: 'C:/Python313/python.exe'  # Python 可执行文件
        # scriptsDir: 'C:/.../scraper'            # 抓取脚本目录（开发时用）
```

也可以设置环境变量 `CX_PYTHON` 指定 Python。

## 数据与隐私

- 抓取脚本只做读取：课程列表、作业列表、作业详情、考试列表；下载作业附件也只用 GET
- 登录 cookie、浏览器 profile、作业数据全部在本机，插件不会上传到任何第三方
- Host 路由（`/homework-book/data`、`/refresh`、`/login`）在注册时都经过 DSH 的连接信任检查
- 不要把 `.chaoxing-homework/`、`scraper/profile/` 或 `storage_state.json` 提交到 Git
- 本项目没有遥测、没有统计上报

## 开发/调试

不通过插件、直接跑抓取脚本时，用 `CX_HOME` 指定数据目录：

```powershell
$env:CX_HOME = "$env:USERPROFILE\.chaoxing-homework"
python scraper/login.py
python scraper/scrape.py --attach
```

```bash
CX_HOME=~/.chaoxing-homework python scraper/login.py
CX_HOME=~/.chaoxing-homework python scraper/scrape.py --attach
```

插件运行时会自动把 `CX_HOME` 设成 `homeDir`，不需要手动设置。

## 已知限制

- 目前只在 Windows + Microsoft Edge 上测试过。Linux/macOS 可以把环境变量 `CX_CHANNEL` 改成 `chromium`，并执行 `playwright install chromium`
- 学习通的页面/接口可能变化，抓取失败时会保留上一次的数据
- 当前只可靠支持置顶课程；未置顶课程可能漏读或内容混乱，请先在学习通中置顶需要查看的课程。只读取置顶课程也有助于降低请求量、避免触发反爬。该限制计划在后续版本中改进
- 自动定时抓取不包含在插件里；需要的话可以自行设定时任务
- 作业的 AI 摘要不在插件界面里（仓库中的 `summary.py` 是独立的复用工具）

## 致谢 / 许可

MIT License。欢迎提 Issue 和 PR。
