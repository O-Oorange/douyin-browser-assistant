# Douyin Browser Assistant

一个使用 Playwright 同步 API 编写的抖音页面导航辅助脚本。

## 功能

- 使用 Edge 持久化浏览器配置启动抖音
- 搜索指定关键词
- 选择“发布时间：半年内”
- 切换到单列视频模式
- 使用 `X` 键打开或关闭评论区
- 使用终端命令切换下一视频

点赞和评论发送需由用户在浏览器中逐条人工完成。

## 安装

```powershell
pip install -r requirements.txt
playwright install msedge
```

如果 Edge 已经安装，Playwright 提示 `msedge is already installed` 时无需重复安装。

## 运行

```powershell
python .\douyin_browser.py
```

也可以通过环境变量提供搜索关键词：

```powershell
$env:SEARCH_KEYWORD="关键词"
python .\douyin_browser.py
```

浏览器登录状态保存在本地 `douyin_user_data` 目录中。该目录可能包含敏感会话数据，已被 `.gitignore` 排除，请勿上传或分享。

