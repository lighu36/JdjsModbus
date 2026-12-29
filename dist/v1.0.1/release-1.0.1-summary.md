# 京电建设ModbusAI调试 1.0.1

基于 [modbus-ai-studio](https://github.com/xiaolengWangWang/modbus-ai-studio) v3.3.0 同步上游功能，并延续自有品牌与自建发布链路。

### 本版更新

- 合并上游 v3.2.5 → v3.3.0：Windows 智能轮询诊断报文关联修复、单平台发布后更新器回退查找同权威源带 SHA-256 的正式版；搜索寄存器新增无点表快搜、全量点位与现场寻点，全量原始点位支持零值和大结果集，Web 可分页跳转，重复寻点批量重读并修复拆分后的位置偏移；`modbus-cli discover` 新增 `-wait`、`-delta toggle`、`-delta initial`。
- 自动同步工作流增加通用品牌模块导入修正，后续上游新增文件含上游模块路径时也能自动品牌化；品牌图标、显示名、AppID、更新源与安装包前缀全部保留自有版本。

### 品牌与发布

- 显示名：京电建设ModbusAI调试；程序与安装包前缀：JdjsModbus；Go 模块：jdjsModbus；Fyne AppID：com.jdjs.jdjsmodbus.desktop。
- 更新源为自有 GitHub Releases（`lighu36/JdjsModbus`），安装包命名 `JdjsModbus-1.0.1-...`，下载后请核对发布页 `## SHA-256` 校验段；保留上游 MIT 版权与署名。

### 兼容性与升级提示

- 升级前请备份数据目录；Windows 3.0.x 用户如遇自动更新拒绝安装，请手动下载对应版本并保留原有数据目录。
- 工作区 JSON、点表 CSV/XLSX 与点检/检测报告格式保持兼容，与上游项目的数据目录相互隔离。
