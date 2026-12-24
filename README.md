# <img src="extension/icons/48.png" width="36" alt=""> ChMe

在同一个 Chrome 窗口中，轻按 **Control + Q**（Mac 上的 `⌃Q`）回到刚才看的标签页，再按一次切回来。想找更早的标签页时，按住 Control 继续选择。

| 操作 | 效果 |
| --- | --- |
| 短按 Ctrl + Q | 直接切回上一页，不显示浮窗 |
| 按下 Ctrl + Q 后保持 Ctrl 约 145 毫秒 | 弹出最近使用的标签列表，默认选中上一页。Q 可以先松开 |
| 保持 Ctrl 再按 Q | 下移一项，到底后回到第一项。快速按第二次 Q 可提前打开列表 |
| 保持 Ctrl 按 Shift + Q | 反向选择 |
| 松开 Ctrl | 激活选中的标签页 |
| Esc | 取消，留在原页 |

选择期间列表顺序固定。按键移动的是高亮项，确认时才会真正切页。切到其他标签、离开当前窗口或关闭被选中的标签会取消选择。如果浏览器漏发了松键事件，连续 5 秒没有操作会自动收起。若网页连 Ctrl 按下也没收到，且始终没有后续按键，等待时间缩短为 1.2 秒。超时收起不会切页。

### 0.3.0 的浮窗实现

- 获得键盘焦点的网页或子框架负责长按计时。从后台收到快捷键开始计算 145 毫秒，补载或焦点重试沿用同一截止时间。后台会额外等待 60 毫秒兜底。松开 Ctrl、取消或提前选页后，迟到的计时通知不会重新打开浮窗。
- 保留当前窗口的完整候选顺序。浮窗最多显示 7 行，上下各预留 2 行，最多复用 11 行。窗口变矮时自动减少可见行数，保持选中项可见。图标按需加载，行被复用后不会显示上一项迟到的图标。

## 安装

1. 如果在用 Recent Tabs，先在 `chrome://extensions/shortcuts` 解除它的 `Ctrl+Q` 绑定，或停用该扩展。
2. 用 Chrome 121 或更高版本打开 `chrome://extensions/`，开启「开发者模式」。
3. 点击「加载已解压的扩展程序」，选择本项目的 [extension](./extension/) 文件夹。无需构建。
4. 到 `chrome://extensions/shortcuts` 确认 ChMe 已绑定 `⌃Q` 和 `⌃⇧Q`。长按交互以 Control 为准。

首次安装或重新加载 ChMe 后，快捷键会检查当前网页的监听器。若普通网页尚未加载新版脚本，ChMe 会尝试在该页补载，无需先刷新所有标签。如果第一次短按在脚本加载前就已结束，浮窗可能短暂出现后自动收起，留在当前页。再按一次即可。遇到网站访问限制时，请先检查扩展的网站权限。

测试浮窗时，请在同一窗口依次访问两个普通网站，点击网页正文，先按下 Ctrl，紧接着按 Q 并保持 Ctrl。Chrome 的扩展管理页和默认新标签页只支持直接切换。能否显示浮窗取决于按键时所在的页面，列表中仍然可以选中这些内置页。

## 切换规则

按最近激活时间选取仍然打开的标签页。后台新开的标签在第一次被选中前会被跳过。只有一个看过的标签页时，按键不会切走。

浮窗在允许扩展运行且页面获得焦点的 HTTP 和 HTTPS 网页中显示。刚切换到另一页时，如果网页尚未接到键盘焦点，ChMe 会在长按判定期间重试。即使按下 Ctrl 时焦点还没进入网页，网页收到快捷键命令后也能显示浮窗，并在松开 Ctrl 时确认。连续选页时，后台直接通知浮窗更新高亮。

按住 Q 时会过滤系统自动重复。浏览器没有转发 Q 松键事件时，ChMe 只能按命令间隔判断。第一次追加的 Q 如果恰好落在可能开始自动重复的时间段，会多等 65 毫秒确认。此时极快的连按可能合并，松开 Ctrl 会立即确认当前选择。

当键盘焦点一直停在地址栏、进入 Chrome 内置页或 Chrome 网上应用店，或扩展脚本无法运行时，ChMe 无法确认 Ctrl 是否按住。此时直接切换一次，不显示浮窗。为防止长按来回闪烁，1.5 秒内再次收到无法确认的命令时，ChMe 会用 120 毫秒区分再次短按和自动重复，并在切回普通网页后复查 Ctrl 状态，避免漏掉紧接着的长按。

首次安装或重新加载扩展前就已打开的标签只能根据 Chrome 提供的时间排序，可能包含从未看过的后台页。

## 权限

- `storage` 用会话内存标记还没看过的后台标签，激活或关闭后清除。
- `tabs` 提供当前窗口的标题、网址和上次激活时间。列表只展示标题与主机名。
- `favicon` 从 Chrome 内部的图标服务读取站点图标，缺少图标时显示首字母。
- `activeTab` 和 `scripting` 用于在用户触发快捷键且当前网页缺少监听器时补载扩展自带的浮窗脚本。
- HTTP 和 HTTPS 网页中的内容脚本负责判断按键、取消选择和显示浮窗。它不读取网页正文、表单输入或记录按键历史。所有处理在本机完成，详见[隐私说明](./PRIVACY.md)。

## 打包与发布

运行 `python3 scripts/package.py` 可根据清单版本生成 `dist/ChMe-<版本号>.zip`。只需 Python 3.9 或更高版本。ZIP 根目录包含清单、后台脚本、浮窗脚本和图标。

推送到 `main` 或创建拉取请求时，[GitHub Actions](https://github.com/JhonSmith0x7b/chme/actions/workflows/chme.yml) 会打包并测试解压后的扩展，成功后可直接下载 ZIP。推送 `v0.2.1` 这样的三段式版本标签会把包内版本自动改为 `0.2.1`，不回写源码。未开启商店提交时，标签也只触发测试和打包。

### 首次上架

1. 在 [Chrome 网上应用店开发者后台](https://chrome.google.com/webstore/devconsole/) 创建条目，上传首版 ZIP，填写商店详情和隐私声明，设置分发范围，提交审核。仅供自己使用时可选[私有分发](https://developer.chrome.com/docs/webstore/cws-dashboard-distribution)，确认受信任的测试人员名单。
2. 从商店安装已发布版本，Chrome 会[自动检查更新](https://developer.chrome.com/docs/extensions/develop/concepts/extensions-update-lifecycle)。本地加载的开发版需自行重新加载。

### 开启后续版本自动送审

1. 启用 Chrome Web Store API，在开发者后台[关联 Google 服务账号](https://developer.chrome.com/docs/webstore/service-accounts)。该账号可以管理发布者的所有条目。
2. 配置 [GitHub Actions 的 Workload Identity Federation](https://github.com/google-github-actions/auth#workload-identity-federation-through-a-service-account)，向本仓库对应的身份授予该服务账号的 `roles/iam.workloadIdentityUser`。无需导出密钥。在提供方限制仓库、推送事件和版本标签，条件示例如下。

   ```text
   assertion.repository_id == '1508248990' && assertion.repository_owner_id == '15826416' && assertion.event_name == 'push' && assertion.ref.startsWith('refs/tags/v')
   ```

3. 在仓库 Settings → Secrets and variables → Actions → Variables 中配置以下变量。最后再启用 `CWS_ENABLED`。

| 变量 | 值 |
| --- | --- |
| `GCP_WIF_PROVIDER` | 以 `projects/` 开头的身份提供方完整资源名 |
| `GCP_SERVICE_ACCOUNT` | 关联的服务账号邮箱 |
| `CWS_PUBLISHER_ID` | 开发者后台中的发布者 ID |
| `CWS_EXTENSION_ID` | 商店分配的 32 位扩展 ID |
| `CWS_ENABLED` | `true` |

接下来从要发布的提交创建并推送更高版本的标签，例如 `git tag v0.2.1` 和 `git push origin v0.2.1`。测试通过后，工作流通过[商店 API v2](https://developer.chrome.com/docs/webstore/using-api) 上传已测试的 ZIP 并提交审核。请勿同时在后台替换草稿。审核通过后按商店现有的可见性设置发布。工作流显示 `PENDING_REVIEW` 时仍在等待审核。

## 测试

安装 Python Playwright 1.58.0 和配套的 Chromium 后，运行 `python3 -m unittest discover -s tests -v`。测试在临时浏览器配置中验证快捷键注册和切换行为，用模拟响应验证送审流程，不连接商店。
