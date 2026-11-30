# stealth_fetch.py 实测验收记录

- 日期：2026-11-29（EST 上午，技能固化时执行）
- 脚本：`~/workspace/custom-skills/stealth-web-fetch/stealth_fetch.py`
- 出口验活（各轮回读）：23.246.184.30，Canada Montreal，GoCodeIT **AS835，proxy=false、hosting=false**，与 2026-11-28/29 基线一致
- 生产链路未动：freebie-radar 的 linuxdo-bridge 与 start-chain.sh 全程未改

## 三项指定验收

| # | 命令口径 | 结果 | 关键数字 |
|---|---|---|---|
| 1 | auto 抓福利 RSS `https://linux.do/c/welfare/36.rss` | ✅ 过，Scrapling 主路一次成功 | 200，RSS 25 条，尝试 12.16 秒，总 14.27 秒，正文 84,566 字节 |
| 2 | `--engine cloak` 抓同一 RSS | ✅ 过 | 200，RSS 25 条，尝试 10.24 秒，总 11.72 秒，正文 89,721 字节。修复后复跑：尝试 5.36 秒，与第三轮实测的 4.7 秒同量级 |
| 3 | auto 抓首页 `https://linux.do/` | ✅ 过（走自动切换路径） | Scrapling 尝试 240 秒超时（本次慢于 207–221 秒基线），auto 自动切 Cloak：200 真页面，主题行 30，Cloak 尝试 39.05 秒，总 281.0 秒 |

## 附加复测（修标记口径后）

| 命令口径 | 结果 | 关键数字 |
|---|---|---|
| `--engine cloak` 抓首页 | ✅ 200 真页面 | 主题行 30、/t/ 链接 87，尝试 32.7 秒，正文 877,889 字节 |

## 验收中踩到的新坑（已修或已记录）

1. **Scrapling 首页耗时方差大**：基线 207–221 秒，但本次 240 秒默认超时内没跑完。auto 的自动切换兜住了；若强制单跑 Scrapling 首页，`--timeout` 给到 300 秒以上。SKILL.md 的预算口径已按此修正。
2. **ipify 会限流**：连续回读时 api.ipify.org 返回 429（Too Many Requests），一度让出口验活失败（脚本不阻断抓取，只把该轮 exit 记为 null）。已加回退回读源 icanhazip.com、ifconfig.me/ip，复测即验通。
3. **CloakBrowser 存哪种正文影响标记**：存原始响应文本时 /t/ 链接数为 0（渲染后 DOM 里才是 87）。脚本已改：HTML 页面存渲染后 DOM，XML/RSS 才存原始响应体。
4. **RSS 正文里也含 /t/ 链接**（复测 topic_links=29），所以订阅源的真页面标记以 rss_items 为准，topic_links 只对 HTML 页面有意义。
