#!/usr/bin/env node
/* Build the software-copyright operation manual from verified project behavior. */

const fs = require("fs");
const path = require("path");
const {
  AlignmentType,
  BorderStyle,
  Document,
  Footer,
  Header,
  HeadingLevel,
  ImageRun,
  PageBreak,
  PageNumber,
  Packer,
  Paragraph,
  ShadingType,
  Table,
  TableCell,
  TableOfContents,
  TableRow,
  TextRun,
  VerticalAlign,
  WidthType,
} = require("docx");

const ROOT = path.resolve(__dirname, "..");
const SHOTS = path.join(ROOT, "deliverables", "说明书", "界面截图");
const OUTPUT = path.join(ROOT, "deliverables", "说明书", "水利预测预警系统V1.0_操作手册.docx");
const GOLD = "C9A44D";
const DARK = "103B3D";
const BLUE = "2E6F95";
const LIGHT = "F5F2EA";
const GRID = "D9D3C6";
const RED = "B03A2E";

const borders = {
  top: { style: BorderStyle.SINGLE, size: 4, color: GRID },
  bottom: { style: BorderStyle.SINGLE, size: 4, color: GRID },
  left: { style: BorderStyle.SINGLE, size: 4, color: GRID },
  right: { style: BorderStyle.SINGLE, size: 4, color: GRID },
  insideHorizontal: { style: BorderStyle.SINGLE, size: 3, color: GRID },
  insideVertical: { style: BorderStyle.SINGLE, size: 3, color: GRID },
};

function run(text, opts = {}) {
  return new TextRun({ text, font: opts.font || "宋体", size: opts.size || 21, bold: !!opts.bold, color: opts.color || "222222", italics: !!opts.italics });
}

function para(text = "", opts = {}) {
  return new Paragraph({
    children: Array.isArray(text) ? text : [run(text, opts)],
    alignment: opts.align || AlignmentType.JUSTIFIED,
    spacing: { before: opts.before || 0, after: opts.after === undefined ? 120 : opts.after, line: opts.line || 360 },
    indent: opts.indent === false ? undefined : { firstLine: opts.firstLine === undefined ? 420 : opts.firstLine },
    keepNext: !!opts.keepNext,
    pageBreakBefore: !!opts.pageBreakBefore,
  });
}

function heading(text, level = 1, pageBreakBefore = false) {
  return new Paragraph({
    text,
    heading: level === 1 ? HeadingLevel.HEADING_1 : level === 2 ? HeadingLevel.HEADING_2 : HeadingLevel.HEADING_3,
    pageBreakBefore,
    keepNext: true,
  });
}

function step(n, text) {
  return new Paragraph({
    children: [run(`（${n}）`, { bold: true, color: DARK }), run(text)],
    spacing: { after: 90, line: 330 },
    indent: { left: 420, hanging: 420 },
  });
}

function label(text) {
  return para([run(text, { bold: true, color: DARK })], { indent: false, before: 80, after: 80, line: 300, keepNext: true });
}

function callout(title, text, color = BLUE) {
  return new Table({
    width: { size: 9354, type: WidthType.DXA },
    columnWidths: [9354],
    borders,
    rows: [new TableRow({ children: [new TableCell({
      width: { size: 9354, type: WidthType.DXA },
      shading: { fill: "EEF5F5", type: ShadingType.CLEAR },
      margins: { top: 120, bottom: 120, left: 180, right: 180 },
      children: [para([run(`${title}：`, { bold: true, color }), run(text)], { indent: false, after: 0, line: 320 })],
    })] })],
  });
}

function table(headers, rows, widths) {
  const makeCell = (text, width, header = false) => new TableCell({
    width: { size: width, type: WidthType.DXA },
    verticalAlign: VerticalAlign.CENTER,
    shading: header ? { fill: "E9E4D8", type: ShadingType.CLEAR } : undefined,
    margins: { top: 80, bottom: 80, left: 100, right: 100 },
    children: [para([run(String(text), { bold: header, color: header ? DARK : "222222", size: 19 })], { indent: false, after: 0, line: 280 })],
  });
  return new Table({
    width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA },
    columnWidths: widths,
    borders,
    rows: [
      new TableRow({ tableHeader: true, children: headers.map((h, i) => makeCell(h, widths[i], true)) }),
      ...rows.map(row => new TableRow({ children: row.map((v, i) => makeCell(v, widths[i], false)) })),
    ],
  });
}

function screenshot(file, caption) {
  const imagePath = path.join(SHOTS, file);
  if (!fs.existsSync(imagePath)) throw new Error(`Missing screenshot: ${imagePath}`);
  return [
    new Paragraph({
      children: [new ImageRun({ data: fs.readFileSync(imagePath), transformation: { width: 600, height: 400 }, type: "png" })],
      alignment: AlignmentType.CENTER,
      spacing: { before: 120, after: 80 },
      keepNext: true,
    }),
    new Paragraph({
      children: [run(caption, { size: 18, color: "666666" })],
      alignment: AlignmentType.CENTER,
      spacing: { after: 160, line: 260 },
    }),
  ];
}

function pb() {
  return new Paragraph({ children: [new PageBreak()] });
}

const body = [];

// Cover
body.push(
  new Paragraph({ spacing: { before: 900, after: 500 }, alignment: AlignmentType.CENTER, children: [
    new ImageRun({ data: fs.readFileSync(path.join(ROOT, "static", "brand-icon.png")), transformation: { width: 88, height: 88 }, type: "png" }),
  ] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 280 }, children: [run("水利预测预警系统", { font: "黑体", size: 52, bold: true, color: DARK })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 800 }, children: [run("V1.0", { font: "Arial", size: 30, bold: true, color: GOLD })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 1200 }, children: [run("操 作 手 册", { font: "黑体", size: 42, bold: true, color: "222222" })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 180 }, children: [run("软件简称：水情预测预警信息平台", { size: 22 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 180 }, children: [run("开发单位：流域水文水资源中心", { size: 22 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 1100, after: 0 }, children: [run("文档日期：2026 年 8 月", { size: 21, color: "555555" })] }),
  pb(),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 300 }, children: [run("目录", { font: "黑体", size: 34, bold: true, color: DARK })] }),
  new TableOfContents("", { hyperlink: true, headingStyleRange: "1-3" }),
  pb(),
);

body.push(heading("1、系统建设原则", 1));
body.push(label("数据真实性原则"));
body.push(para("系统把实测数据、插补结果和预测结果分开保存。实测数据必须记录来源；缺测插补仅供预览和导出，不写回观测表；预测结果只进入预测档案，不得替代主管部门发布的正式水情资料。"));
body.push(label("可追溯原则"));
body.push(para("文件导入记录来源名称、提供单位、经办人、总行数、入库行数、拒绝行数及校验问题。数据导入、模型预测、预警规则维护、参数修改和数据库备份等关键操作均形成系统日志，便于事后核查。"));
body.push(label("稳定性与边界原则"));
body.push(para("系统采用 Flask 与 SQLite 组成轻量化 Web 应用，业务数据统一存放在 data 目录。当前版本未内置账号登录和权限管理，适用于单机或受控局域网环境；如需通过公网访问，应由部署单位增加反向代理、访问认证、HTTPS 与网络边界防护。"));
body.push(label("易用性原则"));
body.push(para("左侧导航按照总览、数据管理、分析研判、预测预警和系统维护分组。页面中的站点、数据类型和日期条件保持统一，操作结果采用指标、表格和图形组合展示，减少跨页面核对成本。"));
body.push(label("可扩展原则"));
body.push(para("测站、数据类型、预测周期、季节周期、质量阈值和置信水平等采用配置或数据库参数管理。分析、训练、插补、集成和报告功能分别封装在独立服务模块中，便于后续增加算法或外部接口。"));

body.push(heading("2、系统概要说明", 1, true));
body.push(heading("2.1 软件基本信息", 2));
body.push(table(["项目", "内容"], [
  ["软件全称", "水利预测预警系统"],
  ["软件简称", "水情预测预警信息平台"],
  ["版本号", "V1.0"],
  ["开发语言与框架", "Python 3.9、Flask 3.x"],
  ["数据库", "SQLite 文件型数据库"],
  ["主要用途", "水文观测数据管理、质量检查、统计分析、趋势与频率研判、预测预警及档案留存"],
], [2200, 7154]));
body.push(heading("2.2 适用对象", 2));
body.push(para("本系统面向水文、水资源和防汛业务人员，用于整理径流量、水位和降水量观测资料，识别缺测与异常情况，开展趋势、频率和相关性分析，并利用单模型或多模型集成方法形成预测参考。系统也可用于内部业务演示、教学训练和分析流程验证。"));
body.push(heading("2.3 功能组成", 2));
body.push(table(["业务分组", "功能模块", "主要输出"], [
  ["总览", "首页看板", "历史数据量、站点数、覆盖天数、预测次数、预警状态、年度月均演变"],
  ["数据管理", "观测数据、质量检查、缺测插补", "来源可追溯的实测序列、质量评分、缺口清单、插补导出文件"],
  ["分析研判", "统计分析、趋势检验、频率分析、数据对比", "统计图表、Mann-Kendall 结果、Sen 斜率、重现期设计值、跨站对比"],
  ["预测预警", "单模型预测、集成预测、预测档案、预警规则、预警记录", "回测指标、预测区间、越限提示、历史档案与确认记录"],
  ["系统", "测站管理、训练档案、系统管理、系统介绍", "测站资料、训练评价、备份记录、参数及操作日志"],
], [1500, 2600, 5254]));
body.push(heading("2.4 数据组织", 2));
body.push(para("当前版本共建立 12 张业务表：stations、hydrological_data、forecast_records、data_imports、model_training_records、alert_rules、alert_records、system_logs、system_settings、backup_records、ensemble_records 和 imputation_records。测站编号与数据类型是各模块关联的主要标识。"));
body.push(callout("注意", "本系统没有将插补值写回 hydrological_data，也没有将预测值混入实测序列。软著材料中的功能描述应保持这一边界。", RED));

body.push(heading("3、安装与启动", 1, true));
body.push(heading("3.1 运行环境", 2));
body.push(table(["类别", "建议配置"], [
  ["操作系统", "Windows 10/11、macOS 或主流 Linux 发行版"],
  ["Python", "3.9 及以上版本"],
  ["浏览器", "Chrome、Edge 或 Firefox 的近年版本，建议分辨率不低于 1366×768"],
  ["依赖库", "Flask、NumPy、Pandas、OpenPyXL、Statsmodels、SciPy、Gunicorn、ReportLab、PyPDF"],
  ["数据存储", "项目 data 目录可读写，并预留数据库与备份空间"],
], [2200, 7154]));
body.push(heading("3.2 首次安装", 2));
body.push(step(1, "将项目文件复制到目标计算机，确认根目录内存在 app.py、config.py、requirements.txt、models、services、templates 和 static。"));
body.push(step(2, "打开终端并进入项目根目录。执行 python3 -m venv venv 创建虚拟环境。Windows 可使用 py -m venv venv。"));
body.push(step(3, "激活虚拟环境。macOS/Linux 执行 source venv/bin/activate；Windows 执行 venv\\Scripts\\activate。"));
body.push(step(4, "执行 pip install -r requirements.txt 安装依赖。依赖安装完成后，不需要另外安装数据库服务。"));
body.push(heading("3.3 启动与访问", 2));
body.push(step(1, "在已激活虚拟环境的终端中执行 python app.py。"));
body.push(step(2, "终端出现服务启动信息后，在浏览器访问 http://127.0.0.1:5000。"));
body.push(step(3, "首次启动会自动创建 data/water_forecast.db，并写入三个初始测站。系统不会自动生成观测数据。"));
body.push(callout("访问说明", "当前版本不显示登录页。进入地址后直接打开系统看板，这是项目实际实现，不应在操作手册中编写用户名或密码。"));
body.push(heading("3.4 停止与重新启动", 2));
body.push(para("在运行服务的终端中按 Ctrl+C 停止程序。重新启动时再次进入项目目录、激活虚拟环境并执行 python app.py。停止服务不会删除数据库；恢复访问后会继续读取原有数据。"));

body.push(heading("4、系统操作说明", 1, true));
body.push(heading("4.1 界面布局与导航", 2));
body.push(para("系统左侧为固定导航区，右侧为业务工作区。导航分为总览、数据管理、分析研判、预测预警和系统五组。单击菜单后，系统在当前页面加载对应功能；窄屏设备可使用左上角菜单按钮展开或收起导航。"));
body.push(...screenshot("01_dashboard.png", "图 4-1 系统看板与左侧功能导航"));

body.push(heading("4.2 首页看板", 2, true));
body.push(label("功能简介"));
body.push(para("首页集中显示历史数据量、监测站点数、数据覆盖天数、预测次数、未确认预警和启用规则，并按照所选测站、数据类型和年份展示年度月均演变。右侧显示预警状态、最近预警和测站覆盖情况。"));
body.push(label("操作步骤"));
body.push(step(1, "打开系统地址或单击左侧“首页看板”。"));
body.push(step(2, "在“年度月均演变”右上方选择测站、数据类型和年份，图表自动刷新。"));
body.push(step(3, "查看右侧预警状态；需要处理时单击“记录”进入预警记录页面。"));
body.push(step(4, "使用页面下方功能导航可快速进入录入观测、质量检查、预测档案等常用页面。"));
body.push(callout("判读提示", "首页数据来自数据库实时汇总。若历史数据为 0，应先录入或导入观测数据；不要将空白图表视为程序故障。"));
body.push(...screenshot("01_dashboard.png", "图 4-2 首页看板统计指标和图表"));

body.push(heading("4.3 观测数据管理", 2, true));
body.push(heading("4.3.1 数据查询、导入和导出", 3));
body.push(para("“观测数据”页面承担批量导入、条件查询、CSV 导出和单条删除。批量文件支持 CSV、XLSX、XLS，最大 16 MB。导入前必须填写数据来源名称。"));
body.push(step(1, "单击“观测数据”，在查询条件中选择站点、类型及起止日期，再单击“查询”。不设置条件时显示最近数据。"));
body.push(step(2, "批量导入时单击“导入实测数据”，选择文件，填写数据来源名称；提供单位和导入人员可按实际情况填写。"));
body.push(step(3, "单击“校验并导入”。系统按行检查站点编号、数据类型、日期和数值，页面提示入库数及拒绝数。"));
body.push(step(4, "需要留存数据时单击“导出数据”，系统按当前站点和类型条件生成 CSV 文件。"));
body.push(step(5, "删除单条记录前核对站点、类型、日期和数值，单击该行“删除”并确认。删除操作不可在页面内撤销，建议先备份。"));
body.push(...screenshot("02_data.png", "图 4-3 观测数据查询、导入与数据列表"));
body.push(heading("4.3.2 导入文件字段", 3));
body.push(table(["字段名", "是否必填", "填写规则", "示例"], [
  ["station_id", "是", "必须是测站管理中已有编号", "station_a"],
  ["data_type", "是", "flow、water_level 或 rainfall", "flow"],
  ["record_date", "是", "有效日期，不能晚于当前日期", "2026-08-01"],
  ["value", "是", "数值；径流量和降水量不能为负数", "58.20"],
  ["remark", "否", "观测说明或异常情况", "汛期加密监测"],
], [1700, 1300, 4300, 2054]));
body.push(heading("4.3.3 手工录入", 3));
body.push(step(1, "在首页功能导航中单击“录入观测”，或在观测数据页面进入新增数据。"));
body.push(step(2, "依次选择监测站点和数据类型，填写监测日期与监测数值。"));
body.push(step(3, "确认数据来源；默认值为“人工观测录入”，应按实际来源修改。备注可填写观测方式、工况或复核情况。"));
body.push(step(4, "单击“保存记录”。同一站点、同一类型、同一日期已有记录时，系统按唯一约束更新该日数值和来源。"));
body.push(...screenshot("03_data_add.png", "图 4-4 水文观测数据手工录入页面"));

body.push(heading("4.4 数据质量检查", 2, true));
body.push(para("质量检查用于评估选定序列的完整性和可用性，输出观测数、缺测天数、覆盖率、异常数、疑似停报信息和质量评分，同时保留文件导入档案。"));
body.push(step(1, "单击“质量检查”，选择监测站点和数据要素。"));
body.push(step(2, "单击“执行检查”。系统按序列起止日期识别缺测、重复、异常和长时间停报情况。"));
body.push(step(3, "查看质量评分和检查结论。若评分低于训练要求，应先核查来源、修正错误记录或处理短缺口，再执行预测。"));
body.push(step(4, "在页面下方查看文件导入档案，核对来源、经办人、入库数、拒绝数和校验问题。"));
body.push(...screenshot("04_quality.png", "图 4-5 数据质量评分、问题清单与来源档案"));

body.push(heading("4.5 缺测检测与插补", 2, true));
body.push(para("该模块检测连续缺测区间，支持线性插值、时间加权插值、三次样条插值、季节均值和前向填充五种方法。系统允许自动处理的最大连续缺测长度为 30 天。"));
body.push(step(1, "选择监测站点、数据类型和插补方法。"));
body.push(step(2, "单击“检测并插补”，查看观测数、缺测天数、覆盖率、缺口段数和可插补状态。"));
body.push(step(3, "检查缺口起止日期、长度以及插补前后曲线。超过 30 天的连续缺口会保留为未插补状态。"));
body.push(step(4, "单击“交叉验证对比方法”，比较各方法误差；结合序列规律选择方法，不应只依据单一指标。"));
body.push(step(5, "单击“导出插补结果 CSV”保存结果。导出文件可用于后续分析，但系统不会把插补值写回观测表。"));
body.push(...screenshot("06_imputation_result.png", "图 4-6 缺测区间检测、插补预览与导出"));

body.push(heading("4.6 统计分析", 2, true));
body.push(para("统计分析按测站、数据类型和年份生成月度统计、综合指标雷达图、月均值与极值混合图、跨站堆叠图和相关性图。"));
body.push(step(1, "单击“统计分析”，选择测站、数据类型和年份。"));
body.push(step(2, "单击“生成分析”。系统读取所选年度观测序列并刷新各图表。"));
body.push(step(3, "先核对图例和单位，再读取月均值、月峰值、月变幅及相关关系。某年度无数据时，应改选有数据年份。"));
body.push(...screenshot("08_analysis_result.png", "图 4-7 统计分析图表展示"));

body.push(heading("4.7 水文趋势检验", 2, true));
body.push(para("趋势检验采用 Mann-Kendall 非参数检验并进行结修正，同时计算 Kendall tau、标准化 Z、双侧 p 值和 Sen 斜率，并展示年度均值演变、自相关与序列特征值。显著性水平默认为 0.05。"));
body.push(step(1, "选择监测站点和数据类型，单击“执行趋势检验”。"));
body.push(step(2, "查看顶部结论。p 值小于 0.05 表示趋势达到默认显著性水平；Sen 年化斜率表示单位时间的变化量。"));
body.push(step(3, "结合年度演变图和自相关图核对结果。强自相关可能影响趋势解释，不能只看斜率正负。"));
body.push(step(4, "在结果表中查看样本量、S、tau、Z、p 值和 Sen 斜率，并记录所用测站、要素和时间范围。"));
body.push(...screenshot("10_trend_result.png", "图 4-8 Mann-Kendall 趋势检验与 Sen 斜率结果"));

body.push(heading("4.8 水文频率分析", 2, true));
body.push(para("频率分析从逐年数据提取年最大值或年最小值，拟合皮尔逊Ⅲ型理论频率曲线，并计算 2、5、10、20、50、100、200 年重现期设计值。系统至少需要 5 年的年极值序列。"));
body.push(step(1, "选择测站和数据类型。洪水分析选择“年最大”，枯水分析选择“年最小”。"));
body.push(step(2, "单击“执行频率分析”。若有效年份不足 5 年，页面会明确提示数据不足，此时不能生成设计值。"));
body.push(step(3, "数据满足条件时，查看频率曲线、经验频率点和重现期设计值表，并核对单位。"));
body.push(step(4, "频率结果属于统计估算，应结合资料系列长度、一致性和工程规范复核后使用。"));
body.push(...screenshot("11_frequency.png", "图 4-9 水文频率分析参数页面"));
body.push(callout("示例说明", "系统自带示例数据不足 5 个完整年份，因此只能用于演示数据管理、趋势、插补和预测，不能据此形成有效的频率设计值。", RED));

body.push(heading("4.9 数据对比分析", 2, true));
body.push(para("数据对比包含多站点对比、多年同期对比和综合指标雷达三种方式，用于比较相同要素在不同测站或不同年份的变化。"));
body.push(step(1, "在“多站点对比”页签中选择数据类型、起止日期和两个以上测站，单击“生成对比”。"));
body.push(step(2, "在“多年同期对比”页签中选择测站、要素并输入以逗号分隔的年份，单击“生成”。"));
body.push(step(3, "在“综合指标雷达”页签选择要素和年份，生成各测站综合指标雷达图。"));
body.push(step(4, "如图表为空，先确认所选日期范围、年份和测站均有该类型观测数据。"));
body.push(...screenshot("13_compare.png", "图 4-10 多站点、多年同期和综合指标对比入口"));

body.push(heading("4.10 单模型预测", 2, true));
body.push(heading("4.10.1 参数设置", 3));
body.push(para("单模型预测支持回测择优、SARIMA、Holt-Winters 和季节性基线。预测步长范围为 1～365 天，页面默认 90 天；验证集长度可由系统自动确定，也可人工填写。"));
body.push(step(1, "选择测站和数据类型。接口至少需要 10 条有效记录；若数据质量评分低于默认阈值 60 分，系统拒绝训练并提示先处理数据。"));
body.push(step(2, "选择预测模型。选择“回测择优”时，系统根据时间留出验证集比较候选模型；指定模型时仍保留回测指标供核对。"));
body.push(step(3, "填写预测步长和验证集长度，单击“执行预测”。运算期间不要连续重复点击。"));
body.push(...screenshot("15_forecast.png", "图 4-11 单模型预测参数配置"));
body.push(heading("4.10.2 结果判读", 3));
body.push(step(1, "查看风险等级、预测均值、峰值、谷值、波动率、越限天数和选用模型。"));
body.push(step(2, "查看留出集回测结果。MAE、RMSE、MAPE 越小通常表示误差越低；NSE 越接近 1 越好，NSE 为负说明模型不如以观测均值作为基准。"));
body.push(step(3, "结合去年同期对比、预测曲线和 95% 区间判断不确定性。置信区间不是安全边界，也不等同于预警阈值。"));
body.push(step(4, "预测完成后系统自动保存预测档案和训练档案，并按启用的预警规则检查预测值是否越限。"));
body.push(...screenshot("16_forecast_result.png", "图 4-12 单模型预测、回测指标与风险研判结果"));

body.push(heading("4.11 多模型集成预测", 2, true));
body.push(para("集成预测组合 SARIMA、Holt-Winters 和季节性基线，支持等权平均、中位数、MAE 反比加权、RMSE 反比加权和回测最优五种策略。系统使用成员预测离散度构造成员区间。"));
body.push(step(1, "选择站点、数据类型、集成策略和预测步长，单击“执行集成预测”。"));
body.push(step(2, "查看有效成员数、成员权重、预测均值、峰值、谷值和数据质量。某成员训练失败时，系统以可用成员继续计算并在结果中反映。"));
body.push(step(3, "对照成员曲线、集成曲线和回测指标。等权不表示各模型性能相同；误差加权策略应以留出集结果为依据。"));
body.push(step(4, "结果自动进入历史集成记录。正式研判时应保留策略、成员、时间范围和数据版本。"));
body.push(...screenshot("18_ensemble_result.png", "图 4-13 多模型权重、集成曲线和回测指标"));

body.push(heading("4.12 预测档案", 2, true));
body.push(para("预测档案保存每次单模型预测的站点、类型、模型、步长、预测均值和执行时间。可按站点、类型、模型筛选，并进入详情或导出报告。"));
body.push(step(1, "单击“预测档案”，设置筛选条件后单击“查询”。"));
body.push(step(2, "单击“详情”查看预测日期、预测值、区间、参数和误差指标。"));
body.push(step(3, "单击“报告”导出预测报告。导出后核对文件名、测站、要素、模型和生成时间。"));
body.push(step(4, "确认记录无保留价值后方可单击“删除”。删除预测档案不会删除原始观测数据。"));
body.push(...screenshot("19_records.png", "图 4-14 预测档案筛选、详情、报告与删除"));

body.push(heading("4.13 预警规则与预警记录", 2, true));
body.push(heading("4.13.1 新增预警规则", 3));
body.push(step(1, "进入“预警规则”，单击“新增规则”。"));
body.push(step(2, "选择监测站点和数据类型，填写能反映用途的规则名称。"));
body.push(step(3, "选择规则类型。上限预警在数值大于阈值时触发；下限预警在数值小于阈值时触发。"));
body.push(step(4, "填写阈值，选择信息、警告或严重级别，设置启用状态，并填写规则依据或适用期。"));
body.push(step(5, "单击“创建规则”。返回规则列表后再次核对站点、类型、方向、阈值和状态。"));
body.push(...screenshot("21_alert_add.png", "图 4-15 新增预警规则配置"));
body.push(heading("4.13.2 规则维护与预警确认", 3));
body.push(step(1, "在规则列表中使用“编辑”修改阈值、级别或启用状态；删除前确认相关规则已经停用且不再需要。"));
body.push(step(2, "系统可检查当前实测值和预测值。预测越限时记录首次预计越限日期；实测越限按当前观测值生成记录。"));
body.push(step(3, "进入“预警记录”，核对触发时间、测站、要素、实际值、阈值和消息。"));
body.push(step(4, "业务人员完成核查或处置后单击“确认”，形成闭环。确认表示已处理，不代表原始预警条件失效。"));
body.push(...screenshot("20_alert_rules.png", "图 4-16 预警规则列表及维护操作"));

body.push(heading("4.14 测站管理", 2, true));
body.push(para("系统首次启动创建 station_a、station_b、station_c 三个测站。初始地理位置和所属水系为“待维护”，正式使用前应替换为实际资料。"));
body.push(step(1, "单击“测站管理”，查看站点编号、名称、位置、水系、描述和数据量。"));
body.push(step(2, "单击某站点“编辑”，填写站点名称、地理位置、所属水系和站点描述。"));
body.push(step(3, "单击“保存修改”。站点编号是跨表关联标识，当前页面只修改站点资料，不修改编号。"));
body.push(...screenshot("24_station_edit.png", "图 4-17 测站基础信息编辑"));

body.push(heading("4.15 模型训练档案", 2, true));
body.push(para("训练档案记录每次预测对应的训练集、验证集、样本数、质量评分、候选模型状态和 MAE、RMSE、MAPE、NSE 等指标，用于追溯模型选择依据。"));
body.push(step(1, "单击“训练档案”，按照批次查看训练时间、站点和数据类型。"));
body.push(step(2, "核对选用模型、训练区间和验证区间，确认时间留出顺序没有颠倒。"));
body.push(step(3, "比较候选模型评价指标。出现“通过”只表示模型完成该批次评估，不等同于预测结论已通过业务审查。"));
body.push(...screenshot("25_training.png", "图 4-18 训练区间、验证区间和候选模型指标"));

body.push(heading("4.16 系统管理", 2, true));
body.push(heading("4.16.1 系统参数", 3));
body.push(para("系统参数页面可保存系统名称、季节周期、训练最低质量分、预测置信水平和默认预测步长，并在页面中回显。当前版本的集成预测会读取数据库中的季节周期；单模型预测的质量阈值、置信水平和页面默认步长仍以 config.py 及页面内置值为准。正式调整这些参数时，应同步修改部署配置并重启服务，随后用一组固定数据验证结果。"));
body.push(heading("4.16.2 数据库备份", 3));
body.push(step(1, "在“备份说明”中填写备份用途，例如“汛前参数调整前”。"));
body.push(step(2, "单击“立即备份数据库”。系统在 data/backups 目录生成备份文件并建立备份记录。"));
body.push(step(3, "在备份记录中核对文件名、大小和时间；可下载到外部介质。删除备份前应确认已有其他可用副本。"));
body.push(heading("4.16.3 示例数据与日志", 3));
body.push(step(1, "仅在演示或测试环境使用“生成示例数据”。该操作生成三个测站、三类要素的近两年示例序列，并包含少量缺测和异常点。"));
body.push(step(2, "正式库已有业务数据时，不建议生成示例数据，以免示例值覆盖相同站点、类型和日期的记录。"));
body.push(step(3, "操作日志支持按模块和关键词查询。清理日志时填写需要保留的最近条数，再执行清理。"));
body.push(...screenshot("26_system.png", "图 4-19 系统参数、数据库备份、数据维护和操作日志"));

body.push(heading("4.17 系统介绍", 2, true));
body.push(para("系统介绍页面汇总软件定位、技术组成、数据真实性约束、分析方法和使用边界。首次使用人员应先阅读该页，了解预测结果仅供辅助研判、插补值不回写等基本规则。"));
body.push(...screenshot("27_about.png", "图 4-20 系统介绍与使用边界"));

body.push(heading("5、推荐业务操作流程", 1, true));
body.push(table(["阶段", "操作", "检查要点"], [
  ["1. 基础配置", "维护测站资料，核对系统参数", "站点名称、位置、水系与业务实际一致"],
  ["2. 数据入库", "手工录入或文件导入", "来源名称必填；拒绝行完成复核"],
  ["3. 质量控制", "执行质量检查和缺测检测", "先纠正错误，再决定是否导出插补序列"],
  ["4. 分析研判", "统计、趋势、频率和对比分析", "时间范围、单位、样本量满足方法要求"],
  ["5. 预测", "单模型回测或集成预测", "质量分、留出集指标、区间和同比结果共同判读"],
  ["6. 预警", "配置阈值、执行检查、确认记录", "阈值有依据，预警处置闭环留痕"],
  ["7. 归档", "导出报告，保存预测与训练档案", "记录数据版本、参数、模型和执行时间"],
  ["8. 维护", "数据库备份和日志检查", "重要操作前后均有可恢复备份"],
], [1500, 3000, 4854]));
body.push(callout("建议", "正式预测前依次完成“来源核对—质量检查—异常复核—回测比较—结果研判”。模型输出不应脱离实测资料和业务背景单独使用。"));

body.push(heading("6、常见问题与处理", 1, true));
body.push(table(["现象", "可能原因", "处理方法"], [
  ["浏览器无法打开 127.0.0.1:5000", "服务未启动、端口占用或终端已关闭", "重新激活虚拟环境并运行 app.py；检查 5000 端口"],
  ["页面图表为空", "所选测站、类型或年份无数据", "先在观测数据中查询可用范围，再调整条件"],
  ["导入失败", "缺少必填列、来源名称为空、日期或站点编号无效", "按导入模板修正并查看导入档案中的校验问题"],
  ["部分行未入库", "行级校验未通过", "按拒绝原因逐行修正，不要直接忽略拒绝记录"],
  ["不能执行预测", "记录少于 10 条或质量分低于阈值", "补充有效资料，处理缺测与异常后重新检查"],
  ["频率分析提示数据不足", "完整年极值序列少于 5 年", "补充历史资料；示例数据不满足频率分析要求"],
  ["模型 NSE 为负", "模型对留出集的解释能力不足", "比较其他模型、调整资料范围并核查季节周期，不强行采用"],
  ["数据库异常或误操作", "文件损坏、空间不足或误删", "停止写入，从系统管理下载的备份恢复；保留故障文件用于核查"],
], [2500, 2800, 4054]));

body.push(heading("7、系统设计策略与数据安全说明", 1, true));
body.push(heading("7.1 处理流程", 2));
body.push(para("系统的主要处理链路为：测站维护 → 实测数据录入或导入 → 行级校验与来源归档 → 质量检查 → 统计与趋势研判 → 时间留出回测 → 全量训练与预测 → 阈值检查 → 预测、训练和预警档案留存。缺测插补作为旁路输出，只形成预览和导出文件。"));
body.push(heading("7.2 备份与恢复要求", 2));
body.push(para("数据库文件位于 data/water_forecast.db。正式运行时应定期使用系统管理中的备份功能，并把重要备份复制到项目目录之外。恢复前先停止服务，核对备份日期和文件完整性，再由维护人员替换数据库文件。任何恢复操作都应保留原故障文件和操作记录。"));
body.push(heading("7.3 使用限制", 2));
body.push(para("当前版本不包含用户登录、角色权限、操作审批和公网安全接入能力；不应直接暴露在不可信网络。预测、频率和趋势分析结果属于辅助信息，正式防汛调度、工程设计和行政决策应以经审核的实测资料、现行技术规范及主管部门发布信息为准。"));

body.push(heading("附录 A、软著材料提交前检查", 1, true));
body.push(step(1, "确认封面中的软件全称、版本号和申请表完全一致；如申请人名称与项目配置不同，应在提交前统一修改。"));
body.push(step(2, "打开 Word，更新目录和全部域，确认目录页码、页眉页脚和总页数显示正常。"));
body.push(step(3, "检查所有界面截图均为本软件实际页面，截图中的软件名称、版本和功能与源程序一致。"));
body.push(step(4, "检查说明书中没有登录、权限、云端服务等当前版本不存在的功能。"));
body.push(step(5, "将 Word 另存为 PDF 后逐页检查截图清晰度、表格跨页、标题孤行、空白页和页码连续性。"));
body.push(step(6, "与源程序鉴别材料共同提交时，确保二者的软件全称、简称、版本号、开发完成日期和开发单位口径一致。"));
body.push(callout("提交前必做", "本手册已按当前项目功能编制。申请人名称、开发完成日期和权利取得方式属于登记主体信息，仍需由申请人依据真实情况最终确认。", RED));

const footer = new Footer({ children: [
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [run("第 ", { size: 18, color: "666666" }), new TextRun({ children: [PageNumber.CURRENT], font: "宋体", size: 18, color: "666666" }), run(" 页  共 ", { size: 18, color: "666666" }), new TextRun({ children: [PageNumber.TOTAL_PAGES], font: "宋体", size: 18, color: "666666" }), run(" 页", { size: 18, color: "666666" })],
  }),
] });

const header = new Header({ children: [
  new Paragraph({
    border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: "A9A39A" } },
    children: [run("水利预测预警系统 V1.0", { size: 18, color: DARK }), run("    操作手册", { size: 18, color: "666666" })],
    alignment: AlignmentType.RIGHT,
    spacing: { after: 80 },
  }),
] });

const doc = new Document({
  creator: "流域水文水资源中心",
  title: "水利预测预警系统 V1.0 操作手册",
  subject: "计算机软件著作权登记操作说明文档",
  description: "依据项目实际功能和操作手册模板编制",
  settings: { updateFields: true },
  styles: {
    default: { document: { run: { font: "宋体", size: 21, color: "222222" }, paragraph: { spacing: { line: 360, after: 120 } } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: "黑体", size: 32, bold: true, color: DARK }, paragraph: { spacing: { before: 240, after: 180 }, outlineLevel: 0, keepNext: true } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: "黑体", size: 27, bold: true, color: DARK }, paragraph: { spacing: { before: 200, after: 140 }, outlineLevel: 1, keepNext: true } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: "黑体", size: 23, bold: true, color: BLUE }, paragraph: { spacing: { before: 160, after: 100 }, outlineLevel: 2, keepNext: true } },
    ],
  },
  sections: [{
    properties: {
      page: {
        size: { width: 11906, height: 16838 },
        margin: { top: 1134, right: 1276, bottom: 1134, left: 1276, header: 520, footer: 520 },
      },
      titlePage: false,
    },
    headers: { default: header },
    footers: { default: footer },
    children: body,
  }],
});

fs.mkdirSync(path.dirname(OUTPUT), { recursive: true });
Packer.toBuffer(doc).then(buffer => {
  fs.writeFileSync(OUTPUT, buffer);
  console.log(OUTPUT);
});
