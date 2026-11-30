# search-skills

搜索与情报技能集，持续调试完善中。两个技能都是标准 SKILL.md 格式，可供 Claude Code / Codex / Gemini CLI 等支持技能的 AI 工具加载使用，也欢迎用其他 AI 对照调试、提改进意见。

## 技能一览

### stealth-web-fetch（隐身抓取）

`skills/stealth-web-fetch/`

- 五级抓取决策链：普通 fetch → Scrapling Fetcher → StealthyFetcher 直连 → StealthyFetcher + 住宅代理 → CloakBrowser + 住宅代理，逐级升级不跳级
- `stealth_fetch.py`：统一入口脚本，自动选级、失败自动降级/升级切换，输出 JSON 摘要
- `VERIFY.md`：实测验证记录与已知坑（延迟预算、出口 ASN 验法、DOM 与原始响应的区别等）

### freebie-intel-hunter（免费情报猎取）

`skills/freebie-intel-hunter/`

- 每天自动猎取免费且免绑卡的 VPS、API 额度、一级域名与订阅 bug 级羊毛
- 带热点快速追踪与信息搜集整理；核心方法含逆向拆解开源项目（机制说明 / 可复用清单 / 坑与代价 / 整合决定）
- `GAPS.md`：覆盖面评估与缺口登记（哪些品类强、哪些结构性缺失）

## 状态

两个技能均为在用版本，非成品：抓取链的延迟与成功率、情报源的覆盖与去噪都在持续迭代。本仓用于多 AI 交叉调试与完善，改动请保留出处与验证记录。
