# 水情预测预警信息平台

Water Regime Forecast & Early Warning System — 基于 Python 的水文数据管理、趋势研判与风险预警平台。

## 功能模块

| 模块 | 页面 | 说明 |
|------|------|------|
| **首页看板** | `/` | 核心指标、预警状态、测站覆盖、类型占比、年度演变、最近预警 |
| **数据管理** | `/data` | 多站点实测数据录入、CSV/Excel 导入（来源登记 + 行级校验）、导出、删除 |
| **质量检查** | `/quality` | 缺测、重复、异常点、覆盖率、设备疑似停报检查与质量评分 |
| **缺测插补** | `/imputation` | 连续缺口检测、五种方法交叉验证对比、插补预览与导出（不写回观测表） |
| **统计分析** | `/analysis` | 雷达图、混合图、堆叠面积、气泡相关性分析 |
| **趋势检验** | `/trend` | Mann-Kendall 检验、Sen's slope、年度演变、自相关、水文特征值（Cv/Cs/Ck） |
| **频率分析** | `/frequency` | 年极值序列、皮尔逊III型频率曲线、重现期设计值（2~200 年一遇） |
| **数据对比** | `/compare` | 多站点堆叠对比、多年同期分析、水位-流量关系曲线 |
| **单模型预测** | `/forecast` | 时间留出回测 + 全量训练，MAE/RMSE/MAPE/NSE，95% 置信区间 |
| **集成预测** | `/ensemble` | 等权 / 中位数 / MAE·RMSE 反比加权 / 回测最优五种组合策略 |
| **预测档案** | `/records` | 历史预测筛选、详情回看、报告导出 |
| **预警研判** | `/alerts` | 实测/预测上下限越限检查、首次预计越限日期、确认闭环 |
| **训练档案** | `/training` | 训练区间、验证区间、质量分与候选模型评价指标 |
| **测站管理** | `/stations` | 监测站点信息维护 |
| **系统管理** | `/system` | 操作日志、数据库在线备份、全局参数设置、示例数据生成 |

## 预测与分析方法

- **SARIMA** — 季节性差分自回归移动平均模型，阶数 (1,1,1)(1,1,1,s)
- **Holt-Winters** — 指数平滑法，适合趋势稳定序列
- **Naive Seasonal** — 季节性基线（参照下限）
- **回测择优** — 相同时间留出集比较候选模型，按 RMSE、MAE 选择
- **集成预测** — 成员模型按策略加权组合，以成员离散度构造成员区间
- **Mann-Kendall** — 非参数趋势检验（含结修正），配合 Sen's slope 斜率估计
- **皮尔逊III型频率曲线** — Wilson-Hilferty 近似离均系数，估算各重现期设计值

## 数据真实性约束

- 系统不在启动时自动生成观测数据；**示例数据**仅在系统管理页由用户主动点击生成（默认近两年，三测站，含少量缺测与异常点，便于体验质量检查、缺测插补与异常检测）。
- 导入数据必须登记来源名称，保留文件名、提供单位、经办人与校验结果。
- 缺测插补值仅用于预览与导出，不写回观测表；训练中的短缺口插值同样不回写。
- 预测结果与训练档案分开保存，预测值不会混入实测数据。

## 启动

```bash
cd water-forecast
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
# http://127.0.0.1:5000
```

## 接口一览（`/api/*`，共 40+）

| 分类 | 接口 |
|------|------|
| 仪表盘 | `GET /api/dashboard`、`GET /api/stats`、`GET /api/stations/status` |
| 序列 | `GET /api/data/<station>/<type>`、`GET /api/detailed-stats/<station>/<type>` |
| 趋势 | `GET /api/trend/<station>/<type>`、`GET /api/analysis/full/<station>/<type>` |
| 频率 | `GET /api/frequency/<station>/<type>?extreme=max\|min` |
| 季节 | `GET /api/seasonal-profile/<station>/<type>`、`GET /api/heatmap/<station>/<type>/<year>` |
| 异常 | `GET /api/anomalies/<station>/<type>?method=iqr\|zscore\|sigma3` |
| 关系 | `GET /api/rating-curve/<station>`、`GET /api/correlation/<station>` |
| 预测 | `POST /api/forecast`、`POST /api/multi-forecast`、`POST /api/ensemble-forecast` |
| 插补 | `POST /api/imputation/preview`、`POST /api/imputation/compare`、`POST /api/imputation/export` |
| 预警 | `GET /api/alert-summary`、`POST /api/alert-check` |
| 档案 | `GET /api/records`、`POST /api/records/delete/<id>`、`GET /api/forecast/<id>/export` |
| 系统 | `GET/POST /api/system/settings`、`GET /api/system/logs`、`POST /api/system/backup`、`GET /api/system/status`、`POST /api/data/demo` |

## 项目结构

```
water-forecast/
├── app.py                       # Flask 主应用（页面 + 40+ API + 操作日志）
├── config.py                    # 配置（预测/频率/插补/集成/示例参数）
├── models/
│   ├── __init__.py              # 预测模型（SARIMA / Holt-Winters / Naive）
│   └── database.py              # SQLite 数据层（11 张表 + 40+ 查询函数）
├── services/
│   ├── data_quality.py          # 导入校验与序列质量评价
│   ├── training.py              # 时间回测、模型评价与训练流程
│   ├── analysis.py              # 趋势检验、P-III 频率、特征值、异常检测
│   ├── imputation.py            # 缺测检测与五种插补方法
│   ├── ensemble.py              # 多模型集成预测
│   ├── reporting.py             # 文本/CSV 报告生成
│   └── demo.py                  # 示例数据生成
├── static/style.css             # 水务台账风界面样式
├── templates/                   # 23 个页面模板
└── README.md
```

## 许可与说明

本系统为内部业务示范与教学用途开发；预测结果仅作研判参考，正式决策请以实测资料与主管部门发布为准。
