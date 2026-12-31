# index-tr-daily · 指数全收益数据每日采集

GitHub Actions 每天自动采集 4 条全收益指数，CSV 提交回本仓库。零依赖（Python 标准库 + curl），零密钥。

## 数据

| 文件 | 指数 | 主源 | 备用源 | 历史起点 |
|---|---|---|---|---|
| `data/spx_tr.csv` | 标普500 全收益 | FT Markets (SPXTR:REU) | — | 1988-01-04 |
| `data/ndx_tr.csv` | 纳指100 全收益 | FT Markets (XNDX:NAS) | FRED NASDAQXNDX（官方） | 1999-03-04 |
| `data/spg1200hc_tr.csv` | 标普全球1200医疗保健 TR | FT Markets (TRSPG120035:REU) | — | 2007-01-05 |
| `data/csi_divlv100_tr.csv` | 中证红利低波100全收益 (H20955) | 中证指数官网 | — | 2004-01-01 |

格式：两列 `date,close`，UTF-8，按日期升序。`data/status.json` 记录每源最近采集状态。

注意：纳指若切到 FRED 备用源，与 FT 存在约一日的日期标注差异（长期复合一致）；本仓库按"先到先存、新值覆盖"合并，长期分析无影响。

## 部署（约 5 分钟，一次性）

1. GitHub 新建仓库（公开或私有均可），把本目录全部文件上传（保留 `.github/workflows/` 路径）
2. 仓库 Settings → Actions → General → Workflow permissions → 勾选 **Read and write permissions** → Save
3. Actions 页 → `daily-index-tr` → **Run workflow** 手动跑一次，绿色即成功
4. 之后每天 UTC 22:30（北京时间 06:30）自动运行；连续失败 GitHub 会发邮件

## 下载（大陆网络）

raw.githubusercontent.com 大陆直连不稳定，用镜像：

```
https://gh-proxy.com/https://raw.githubusercontent.com/<你的用户名>/<仓库名>/main/data/spx_tr.csv
```

或你本机科学上网后直接 raw 下载。下载后可在「指数回归通道分析」网站用 **导入CSV补全** 功能上传，自动校验+增量合并。

## 可靠性

- 行数护栏：合并后行数 < 旧×0.95 拒绝写入
- 原子写：tmp + rename，不留半截文件
- 失败保护：单源失败保留旧 CSV；全失败 workflow 变红触发邮件
- 幂等：重复运行只覆盖同日值，不产生重复行