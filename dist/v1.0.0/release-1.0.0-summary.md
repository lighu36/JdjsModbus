# 京电建设ModbusAI调试 1.0.0

基于 [modbus-ai-studio](https://github.com/xiaolengWangWang/modbus-ai-studio) v3.2.3 完成自有品牌改名与自建发布链路改造，保留上游协议核心、寄存器检测、AI 诊断、体检导出与自动更新器安全加固。

### 品牌与发布

- 显示名：京电建设ModbusAI调试；程序与安装包前缀：JdjsModbus；Go 模块：jdjsModbus；Fyne AppID：com.jdjs.jdjsmodbus.desktop。
- 更新源切换为自有 GitHub Releases（`lighu36/JdjsModbus`），安装包命名 `JdjsModbus-1.0.0-...`，校验 SHA-256 后替换。
- 数据目录与托盘/窗口/网页标题同步改为自有品牌；保留上游 MIT 版权与署名。

### 兼容性与升级提示

- 本版本为自有品牌首个发行版，建议全新安装；与上游项目的数据目录相互隔离。
- 工作区 JSON、点表 CSV/XLSX 与点检/检测报告格式保持兼容。

### 验证说明

- 上游全平台自动化测试、UI 测试与打包冒烟验收结果沿用 v3.2.3；改名后需在自有仓库重跑验证。
