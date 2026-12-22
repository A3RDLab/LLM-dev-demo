## ADDED Requirements

### Requirement: 浏览器直开

系统 SHALL 使用单文件 HTML 展示 SZ-001 的受理来话、执行时间线、参数与回填结果。

#### Scenario: 离线演练

- **WHEN** 学员双击页面并留空 API Key 后开始
- **THEN** 无需服务器、CDN 或模型请求，显示两轮工具调用及一轮示例话术，明确标注离线回放

### Requirement: 限定当前案例

页面 SHALL 仅支持 lookup_access、lookup_outage、lookup_order，参数只允许 case_id 为 SZ-001。快照必须与实验 4 的 Python 工具返回值一致。

#### Scenario: 证据不足或查询越界

- **WHEN** 模型请求另一编号、传入额外参数、请求未知工具或未收齐三项证据便结束
- **THEN** 显示错误并停止，不把未核实的内容作为最终建议

### Requirement: 流式工具调用

在线模式 SHALL 按 SSE 事件和工具下标拼接响应。先追加 assistant 消息，再使用每项对应的 tool_call_id 回填实际结果。

#### Scenario: 一轮包含两项工具请求

- **WHEN** 告警和在途单的参数分多个片段传入
- **THEN** 两个工具各自保留参数并回填一次，下一轮可检视完整历史。证据齐备后仅起草待审话术

### Requirement: 控制与保密

页面 SHALL 支持最大轮次、停止、清空和重跑。只用纯文本显示动态结果，密钥只用于模型请求鉴权，不写入存储、轨迹和错误摘要。

#### Scenario: 停止再运行

- **WHEN** 用户中途停止并清空后重新开始
- **THEN** 旧请求不能更新新时间线。新一轮从当前来话开始，不继承此前的工具消息
