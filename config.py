"""
水利预测系统 — 项目配置
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SECRET_KEY = os.environ.get("SECRET_KEY", "water-forecast-system-key-2024")
DEBUG = os.environ.get("DEBUG", "true").lower() == "true"

# 系统信息
SYSTEM_NAME = "水利预测预警信息平台"
SYSTEM_VERSION = "V1.0"
SYSTEM_ORG = "流域水文水资源中心"

# 数据库
DATABASE_PATH = os.path.join(BASE_DIR, "data", "water_forecast.db")
BACKUP_DIR = os.path.join(BASE_DIR, "data", "backups")

# 上传文件
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB

# 预测参数
FORECAST_DEFAULT_PERIODS = 30
FORECAST_MAX_PERIODS = 365
SEASONAL_PERIOD = int(os.environ.get("SEASONAL_PERIOD", "7"))
MIN_TRAINING_QUALITY_SCORE = int(os.environ.get("MIN_TRAINING_QUALITY_SCORE", "60"))
CONFIDENCE_LEVEL = 0.95          # 预测置信水平
MIN_TRAINING_SAMPLES = 30        # 训练最少观测数

# 站点配置
STATIONS = [
    {"id": "station_a", "name": "上游干流水文站"},
    {"id": "station_b", "name": "支流汇入口水文站"},
    {"id": "station_c", "name": "下游控制水文站"},
]

DATA_TYPES = [
    {"id": "flow", "label": "径流量", "unit": "m³/s"},
    {"id": "water_level", "label": "水位", "unit": "m"},
    {"id": "rainfall", "label": "降水量", "unit": "mm"},
]

MODELS = [
    {"id": "auto", "label": "回测择优", "desc": "按时间留出验证集，以 RMSE 和 MAE 选择误差较小的模型"},
    {"id": "sarima", "label": "SARIMA", "desc": "季节性差分自回归移动平均模型，适合强周期性水文数据"},
    {"id": "holt_winters", "label": "Holt-Winters", "desc": "指数平滑法，适合趋势稳定的数据序列"},
    {"id": "naive", "label": "季节性基线", "desc": "以上一周期同时段值为预测，作为参照"},
]

# 频率分析：重现期（年）
FREQUENCY_RETURN_PERIODS = [2, 5, 10, 20, 50, 100, 200]

# 趋势检验显著性水平
TREND_SIGNIFICANCE_LEVEL = 0.05

# 缺测插补
IMPUTATION_METHODS = [
    {"id": "linear", "label": "线性插值", "desc": "按相邻有效观测线性内插，适合平稳渐变序列"},
    {"id": "time", "label": "时间加权插值", "desc": "按时间间隔加权内插，缺测段较长时更稳健"},
    {"id": "spline", "label": "三次样条插值", "desc": "平滑曲线插值，适合有起伏的连续序列"},
    {"id": "seasonal", "label": "季节均值插补", "desc": "用多年同期均值替代，保留季节规律"},
    {"id": "ffill", "label": "前向填充", "desc": "用最近有效观测值延续，仅适合短期缺测"},
]
IMPUTATION_MAX_GAP = 30           # 允许插补的最大连续缺测天数

# 集成预测
ENSEMBLE_WEIGHT_MODES = [
    {"id": "equal", "label": "等权平均", "desc": "各模型权重相同"},
    {"id": "median", "label": "中位数", "desc": "取各模型预测的中位数，抗离群"},
    {"id": "inverse_mae", "label": "按 MAE 反比加权", "desc": "回测误差小的模型权重更大"},
    {"id": "inverse_rmse", "label": "按 RMSE 反比加权", "desc": "以 RMSE 衡量并加权"},
    {"id": "best", "label": "回测最优", "desc": "只采用回测误差最小的单一模型"},
]

# 日志保留条数
LOG_RETENTION_LIMIT = 2000

# 示例数据生成（默认近两年，少量）
DEMO_DATA_DEFAULTS = {
    "stations": ["station_a", "station_b", "station_c"],
    "start_date": None,  # 由服务按"去年初至今"动态计算
    "end_date": None,    # 默认截至今日
}
