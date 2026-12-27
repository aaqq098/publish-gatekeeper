# Fly.io Hack-mas — Publish Gatekeeper（2026-12-27 晚建）

状态：**Agent 核心已建好并实测通过；尚未部署到 Sprite、未接 Box、未发分享帖、未提交。**
赛期至 2027-01-01 午夜 PST。dong 已注册无卡账号（$1 欢迎额度、未绑卡）。
红线不变：强制绑卡或须新订模型订阅即停。

## 已完成（今晚）
- `publish-gatekeeper/gatekeeper.py`：赛期内新写的 Agent 核心（不复用 AgentGuard 原型代码），纯标准库，本地与 Sprite 同一份代码。
  - 盯 inbox 文件夹（Box connector 的落点）：稿件进 inbox 自动检查
  - 重复发布拦截（指纹对已发布台账）、平台规则拦截（广场/Quora 不带邀请码链接）、收益承诺拦截
  - 每篇生成「确切动作」审批包，批准才放行；被拦的包不能批准绕过
  - 全程审计日志 JSONL，可回放；审计写不了就 fail-closed 拦截
- `publish-gatekeeper/tests/test_gatekeeper.py` 实测通过：干净稿→批准放行、重复稿拦截、邀请码稿拦截、稳赚承诺拦截、审计回放。
- `publish-gatekeeper/inbox/` 两篇示例稿：01 干净稿进审批、02 带邀请码被拦（demo 现场跑 `python3 gatekeeper.py scan`）。

## 还差（按顺序）
1. dong 账号里建 Sprite + 接 Box connector（需 dong 在场走账号步骤；实测 $1 额度与模型订阅怎么接，强制绑卡/新订订阅即停）。
2. 把 gatekeeper.py 放上 Sprite，Box 文件夹指向 inbox，跑通一篇真稿的检查→审批。
3. 录 demo（建议 60 秒：干净稿进审批、邀请码稿被拦、重复稿被拦、审计回放）。
4. 发分享帖 @flydotio（草稿见下，demo 链接填好再发），12-31 前提交留缓冲。

## 分享帖草稿（英文，demo 就绪后发）
Built a Publish Gatekeeper agent for Hack-mas: it watches a Box inbox,
blocks duplicate posts and platform-rule violations before they ship,
and only releases the exact action I approve — with a replayable audit
log. Demo: <link> @flydotio
