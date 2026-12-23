# <img src="extension/icons/48.png" width="36" alt=""> ChMe

在同一个 Chrome 窗口中，按 **Control + Q**（Mac 上的 `⌃Q`）回到刚才看的标签页，再按一次切回来。没有弹窗。只有一个看过的标签页时，按键不会切走。

## 安装

1. 如果在用 Recent Tabs，先在 `chrome://extensions/shortcuts` 解除它的 `Ctrl+Q` 绑定，或停用该扩展。
2. 用 Chrome 121 或更高版本打开 `chrome://extensions/`，开启「开发者模式」。
3. 点击「加载已解压的扩展程序」，选择本项目的 [extension](./extension/) 文件夹。无需构建。
4. 到 `chrome://extensions/shortcuts` 确认 ChMe 已绑定 `⌃Q`，如果为空就手动按下 Control + Q。

修改代码后，在 `chrome://extensions/` 中重新加载 ChMe 即可。

## 切换规则

按最近激活时间选取仍然打开的标签页。后台新开的标签在第一次被选中前会被跳过。ChMe 仅申请 `storage` 权限，在 `chrome.storage.session` 中临时记录这些标签的编号，激活或关闭后移除。不读取网址、标题或网页内容。

首次安装或重新加载扩展前就已打开的标签只能根据 Chrome 提供的时间排序，可能包含从未看过的后台页。

## 打包与发布

运行 `python3 scripts/package.py` 可根据清单版本生成 `dist/ChMe-<版本号>.zip`。只需 Python 3.9 或更高版本。ZIP 根目录包含清单、后台脚本和图标。详见[隐私说明](./PRIVACY.md)。

推送到 `main` 或创建拉取请求时，[GitHub Actions](https://github.com/JhonSmith0x7b/chme/actions/workflows/chme.yml) 会打包并测试解压后的扩展，成功后可直接下载 ZIP。推送 `v0.1.2` 这样的三段式版本标签会把包内版本自动改为 `0.1.2`，不回写源码。未开启商店提交时，标签也只触发测试和打包。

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

接下来从要发布的提交创建并推送更高版本的标签，例如 `git tag v0.1.2` 和 `git push origin v0.1.2`。测试通过后，工作流通过[商店 API v2](https://developer.chrome.com/docs/webstore/using-api) 上传已测试的 ZIP 并提交审核。请勿同时在后台替换草稿。审核通过后按商店现有的可见性设置发布。工作流显示 `PENDING_REVIEW` 时仍在等待审核。

## 测试

安装 Python Playwright 1.58.0 和配套的 Chromium 后，运行 `python3 -m unittest discover -s tests -v`。测试在临时浏览器配置中验证快捷键注册和切换行为，用模拟响应验证送审流程，不连接商店。
