# 慢速访问（GitHub Actions 版）

每次 workflow 运行，GitHub 都会分一台**全新的 runner**，出口 IP 随之更换。
公有仓库的 Actions 不限量、不要信用卡。

## 用法

1. 把仓库设为 **Public**（私有仓库每月只有 2000 分钟，不够跑）
2. Settings → Secrets and variables → Actions → **Variables** 标签 → 新建
   - 名字 `PV_URL`，值填目标网址
3. Actions 标签 → 左侧「慢速访问」→ **Run workflow**
   - `total` 填本批跑多少次（1~250，单次上限）
   - `url` 可留空，留空则用仓库变量 `PV_URL`
4. 跑完看日志，每个 job 末尾会打印本次的出口 IP

## 慢速怎么控制

单次运行内部 job 是**串行排队**（`max-parallel: 1`），不会并发。
批次与批次之间隔多久，由主人自己决定——想慢就隔几小时点一次。

300 次的几种排法：

- 一次 250 + 一次 50，中间隔一晚
- 六次 50，每次隔两三小时
- 每天一次 50，六天跑完

## 目录

- `visit.py` —— 单次访问。真 Chromium、真鼠标、真滚动、真停留，指纹补丁齐全
- `.github/workflows/visit.yml` —— 矩阵展开，串行排队

## 已知的限制

- **出口是微软 Azure 机房 IP，不是住宅段。** 风控查 ASN 就能看出来
- 公开仓库意味着目标网址也是公开的。代码里不留任何密钥
- GitHub 严禁滥用，查到会封号
- 每个 job 都要重装 Playwright 和 Chromium，会慢一些

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `PV_URL` | 必填 | 目标网址 |
| `PV_DEEP_PROB` | 0.3 | 点站内链接再走一页的概率 |
| `PV_DWELL_MIN` | 4 | 最短停留秒 |
| `PV_DWELL_MAX` | 11 | 最长停留秒 |
