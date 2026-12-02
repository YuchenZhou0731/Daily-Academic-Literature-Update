# 自定义学术文献推送 Skill

[English](README.en.md)

用自然语言设置研究兴趣，定期筛选文献，并维护可联网检索入库、收藏和记录备注的本地文献库。

它面向希望自行配置文献推送的研究者，主要用于 Codex。Python 工具负责检索、去重和归档；助手筛选后按配置优先阅读全文，再依据实际取得的内容总结；宿主提供定时运行与通知。安装 Skill 本身不会创建后台任务。

## 可以自定义什么

| 配置 | 填写内容 |
|---|---|
| 研究主题 | xxx |
| 篇数 | xxx |
| 推送周期 | xxx |
| 时间与时区 | xxx |
| 期刊范围 | xxx |
| 文献类型与预印本 | xxx |
| 近期范围 | xxx |
| 解读语言 | xxx |
| 研究偏好 | xxx |
| 检索来源 | xxx |
| 接收方式 | xxx |
| 收藏关键词学习 | xxx |
| 交互文献库与端口 | xxx |
| 影响因子标注阈值 | xxx |
| 是否优先阅读全文 | xxx |
| 每篇全文入口尝试上限 | xxx |

所有用户可填写的示例和配置模板值均使用 `xxx`，不预置研究方向、期刊清单或推送偏好。使用前请填写实际内容；数字、布尔值和数组应按对应类型填写，不需要的可选项可设为空字符串或空数组。仍有 `xxx` 时，程序会列出待填写字段并阻止确认或检索。字段名、支持的选项名称和程序版本要求不是占位符。

期刊影响因子只使用带年份和来源的已核验 JIF；未核验的指标明确显示为未知。分区和单位目录仍需另行提供可核验的依据。

## 联网入库、备注与文献总结

- 页面上方输入 DOI、DOI 链接或题名，核对结果后点击“加入文献库”；搜索本身不入库。已有记录显示“已在库中 · 查看”。
- 日报排除已入库和已归档的论文；手动入库、收藏或保存备注也会加入去重名单。取消收藏或清空备注不会使论文重新成为新推荐。
- 每篇的“添加备注”可以展开、编辑、保存和收起。备注仅存本地，库内搜索可匹配；多窗口修改冲突时保留草稿并提示合并。
- 统计分别显示“当前显示、已入库、待筛选候选”。筛选只改变当前显示数量，原始检索缓存不计入已入库总数。
- 文献总结分为研究目标、研究方法、研究结果、研究结论、不足与讨论。开启全文优先后，仅对入选论文尝试合法全文；读完并保存来源证据后才标记已阅读全文。
- 仅取得摘要时，小字标注“未获取全文阅读权限”，并另存实际访问结果。摘要未提供的内容明确说明，作者预印本和期刊终版保留版本区别。

详见[联网搜索与备注](references/library-management.md)、[全文阅读与总结](references/reading.md)。个人备注不自动用于收藏关键词学习，也不作为论文证据。

## 收藏、排序与期刊标注

- 点击 **☆ 收藏** 保存论文，刷新后保留；支持取消收藏、仅看收藏和通过聊天指定论文。
- 从收藏论文的标题和已有摘要提取关键词，用于符合明确主题条件的候选排序；可忽略、恢复或关闭学习。
- 按推送时间、论文发表时间、引用量、期刊名称或影响因子升降序排列，缺失值始终置后。排序选择刷新后保留。
- 按期刊筛选，并可选择 OpenAlex、Scopus 或 Crossref 的引用量单独比较。来源不同的引用量不相加。
- 已核验 JIF 超过设定阈值的论文显示金色标签，附指标年份和来源链接。阈值可配置；程序兼容默认值为 10，模板中仍使用 `xxx`。预印本不套用期刊影响因子。

配置后运行 `python -I -B scripts/digest.py --workspace "xxx" library`。启用交互模式时会返回本机地址；静态页面的备用收藏按钮明确为“复制收藏请求”。本机服务不自动打开浏览器。详见[收藏与学习](references/favorites.md)、[排序与指标](references/bibliometrics.md)。

## 没有使用过 Skill？从这里开始

### 1. 安装

在支持安装 GitHub Skill 的 Codex 中发送：

```text
请使用 skill-installer 安装这个仓库根目录中的 Skill：
https://github.com/YuchenZhou0731/Daily-Academic-Literature-Update
技能名称是 literature-digest-skill。安装后验证文件，不要自动创建定时任务。
```

如果客户端不支持自动安装，可将仓库下载到本地，把仓库根目录作为 `literature-digest-skill` 文件夹放进该客户端的用户 Skill 目录；具体目录以客户端当前设置为准。`SKILL.md` 是入口，`scripts`、`assets` 和 `references` 要一起保留。

需要 Python 3.10 或更高版本。在所选 Python 环境中安装基础依赖：

```text
python -m pip install -r requirements.txt
```

### 2. 用对话设置需求

例如：

> 请使用 $literature-digest-skill 帮我配置文献推送。研究主题：xxx；每次最多篇数：xxx；推送周期：xxx；时间：xxx；时区：xxx；期刊范围：xxx；文献类型：xxx；预印本偏好：xxx；解读语言：xxx；接收方式：xxx；额外要求：xxx。

助手会补问缺失信息、建立独立的私有工作区，并进行一次小规模检索。不要将邮箱、API Key、个人文献记录或运行目录上传到本仓库。

### 3. 先验收，再开启定时

检查检索结果是否符合研究方向，以及日期和证据标注是否准确。需要额外 API Key 时，只在自己的本地终端导入，不发到聊天。

如果宿主支持定时工具，再让助手创建或更新任务。确认固定采集命令可以不经每日重复审批执行；仍需单独核实第一次真正的定时触发和通知。若本机需要保持运行，关机或退出宿主后不能依赖这套本地流程继续执行。

配置中的 `schedule.enabled` 只表达意图，不能替代真实的任务登记。仓库不包含修改全局权限或关闭安全检查的脚本。

### 4. 随时修改

可以继续对助手说：

- “增加主题 xxx。”
- “推送周期改为 xxx，时间改为 xxx，时区改为 xxx，最多 xxx 篇。”
- “期刊范围改为 xxx。”
- “文献类型改为 xxx，预印本偏好改为 xxx。”
- “研究偏好增加 xxx。”
- “把 xxx 加入待精读，全文来源为 xxx。”
- “收藏 DOI 为 xxx 的论文。”
- “忽略收藏中学到的关键词 xxx。”
- “影响因子标注阈值改为 xxx。”
- “按 DOI 或题名 xxx 搜索，核对后加入文献库。”
- “给文献 xxx 保存备注：xxx。”
- “全文优先设为 xxx，每篇最多尝试 xxx 个入口。”

修改配置会保存旧版本；主题和时间变化不会清空历史文献或推送去重记录。

## 文献来源与费用边界

| 来源 | 使用方式 |
|---|---|
| Crossref | 可选择的公开元数据来源，无需 Key；摘要可能缺失 |
| arXiv | 可选公开来源，无需 Key；作为预印本处理 |
| OpenAlex | 用户自行提供 Key；按接口返回的每日额度和运行上限控制请求 |
| Scopus | 用户自行提供 Elsevier Key，实际能力取决于账号接口权限 |

不要求额外的模型 API Key；解读由使用 Skill 的助手完成。脚本不会购买额度，也不会把账号注册成功当作接口授权成功。其他数据库、邮件发送和消息平台不是默认已接通的能力。

Windows 的 Key 使用当前用户 DPAPI 加密；macOS 和 Linux 桌面可使用系统 Keychain / Secret Service，需要额外安装 `requirements-keyring.txt`。无可用系统密钥库的无头环境不支持该 Key 后端；仍可使用无 Key 来源。详见 [来源与密钥](references/sources.md)。

## 手动命令示例

以下在仓库根目录运行。命令中的 `xxx` 代表用户填写的工作区、文件路径或参数；同一个工作区应始终使用同一路径。先将[配置模板](examples/preferences.template.json)复制到私有位置并填写，再配置、检查和手动验收；这些命令不注册定时任务：

```text
python -I -B scripts/workspace.py --workspace "xxx" init
python -I -B scripts/workspace.py --workspace "xxx" configure --patch "xxx" --confirm
python -I -B scripts/workspace.py --workspace "xxx" doctor
python -I -B scripts/digest.py --workspace "xxx" collect
python -I -B scripts/digest.py --workspace "xxx" prepare
```

`prepare` 生成待复核材料。助手审阅标题、摘要和覆盖信息后，编写分析 JSON，再执行 `archive`。仅执行 Python 采集并不会自动产生可信的 AI 解读，也不会自动发送消息。

填写[主题模板](examples/topic.template.json)后，使用其实际文件路径添加主题：

```text
python -I -B scripts/workspace.py --workspace "xxx" topic add --file "xxx"
```

需要 Key 的来源由用户在交互式终端中导入：

```text
python -I -B scripts/workspace.py --workspace "xxx" credential xxx
python -I -B scripts/workspace.py --workspace "xxx" doctor --credentials
```

不要把 Key 放在命令参数、JSON 配置明文或环境变量中。本实现不读取环境变量值，也不采用匿名访问作为认证失败后的静默回退。

## 输出与可靠性

私有工作区保存 `profile.json`、SQLite 状态、收藏和学习记录、来源缓存、筛选包、Markdown/HTML 日报、文献库、已核验期刊指标和精读材料。这些文件由 `.gitignore` 排除；发布仓库只包含代码、说明和占位模板。

- DOI、来源标识和适用时的题名年份用于识别已有论文；归档前再次核对入库状态。归档与发送分开，重试不重新生成日报。
- 仅标题、已读取摘要、已完成全文阅读明确区分。
- 不将索引日期或卷期日期冒充首次在线发表日期。
- 超时、分页上限和失败窗口保留状态，不能据此声称“没有新论文”。
- 关键词匹配用于组织候选，实际入选仍由助手结合研究需求复核。
- 按全文优先配置处理入选论文，也支持用户指定精读；附加文件不等于已经读过全文。

当前文献库界面和精读卡字段标签为中文，日报与解读可选择英文。关键词自动提取主要面向英文标题/摘要，并支持用户配置的种子词。不同客户端的调度和通知能力需要实际适配与验收。

升级前备份私有工作区并停止旧文献库服务，更新代码后使用原工作区重启。首次运行会把旧页面快照中的已存论文及原收藏、阅读队列纳入已有文献；不会把所有原始检索缓存都算作入库。历史日报、推送和精读资料保留。新增配置字段可按需补充，旧配置仍兼容，详见[升级说明](references/library-management.md#upgrade-an-existing-workspace)。

## 测试和进一步说明

```text
python -I -B -X utf8 scripts/run_tests.py
```

测试使用隔离的合成数据，不需要 Key，也不发出联网请求。GitHub Actions 会在 Windows、Linux 和 macOS 上执行测试；通过这些检查不代表每个用户的网络、账号额度和定时通知已验证。

- [首次设置与修改](references/onboarding.md)
- [配置字段与示例](references/configuration.md)
- [来源与密钥](references/sources.md)
- [定时与免重复审批验收](references/scheduling.md)
- [全文阅读与五部分总结](references/reading.md)
- [联网搜索、入库与备注](references/library-management.md)
- [维护这个 GitHub 仓库](docs/github-publishing.md)

## 设计参考

工作流设计参考了 [daily-literature-digest-skill](https://github.com/xuezheng627/daily-literature-digest-skill)、[literature-daily-digest](https://github.com/xczxj666/literature-daily-digest)、[research-radar-paper-vault](https://github.com/xuezheng627/research-radar-paper-vault) 和 [paper-search-mcp](https://github.com/openags/paper-search-mcp) 的公开方案。这里提供独立实现，不打包它们的脚本或服务，也不宣称具有未接入来源的搜索能力。

## 许可证

本项目采用 [MIT License](LICENSE)。
