# 服务密钥台 / 核验试验工位与展柜通告口

使用 Python 3.10 或更新版本，自带标准库即可运行。

## 1. 服务密钥台（原有）

在当前目录记录合成示例的公开指纹与使用确认：

    python3 key_shelf.py stock lab v3 ababababababababababababababababababababababababababababababab
    python3 key_shelf.py acknowledge lab v3 reader1
    python3 key_shelf.py history lab

运行 `python3 key_shelf.py --help` 查看本地数据文件选项。命令把查询或更新结果输出为 JSON。

## 2. 核验试验工位与展柜通告口（`verifier_booth`）

两个核验插件的名字不代表它们实际照看的事实。系统只依据供应商承诺的小型
输入输出样表，在仓库用本地存根照表响应；样表之外的输入一律回答 `unknown`，
即存根的“可签发边界”，绝不猜测供应商内部实现。

### 三项被核查的实际事实

| 事实 | 含义 |
| --- | --- |
| `identity` | 签名指纹是否等于登记架上的公开指纹（作者身份） |
| `integrity` | 内容指纹是否被换过（合成样件完整性） |
| `region` | 工位是否在作者获准的工位范围内 |

### 证据规则（试验工位 `bench`）

- 一天只能揭开 **4 份**实验标签（`ExperimentLedger` 的每日预算，所有委托共享）。
- 仅在**单因子对照**（一对样件只差一项事实）上插件输出发生变化，才记为
  `distinguished`——该插件被试出能独测这项事实。
- 只在多事实共同变化的样件对上变化，记为 `confounded`，不能归因给任一事实。
- 单因子对上插件毫无反应，记为 `not_sensitive`；当天没有任何可用对照则为
  `untested`。
- 存根承诺与已知真值相反时记 `contradicts_labels`。
- 例如作者与内容同时变（双突变 S4）时两个灯都变红，不能证明哪个灯看了身份；
  必须补上身份单因子对 S0/S1、完整性单因子对 S0/S2 才能区分。

### 准入规则（通知席 `desk`）

按顺序核查，任一硬性条件不过即拒绝并给出机器可读原因：

1. 柜台接收范围：只接受当事人通知；展会总公告（`bulletin`）直接拒绝，
   核验再充分也不能放行。
2. 公开日期未到（`not_yet_published`）、实体模拟门关闭（`entity_gate_closed`）。
3. 请求超出现行内容变更范围（`outside_change_scope`）。
4. 样件不在合成目录，或落在存根可签发边界外（`unknown`）——后者只能挂起待确认。
5. 通知所需的每项事实都必须有 `distinguished` 证据覆盖。
6. “正单”要求身份与完整性由**两个不同插件各自独测**；同一插件两项都看不算。

证据不足类原因产生 `pending`（留待确认，可在新的一天补试验），范围/日期类
原因产生 `rejected`。只有全部通过才把通告实体放入展箱。

### 命令

    # 查看样表、合成档真值与存根照表响应
    python3 -m verifier_booth tables
    python3 -m verifier_booth samples
    python3 -m verifier_booth stub identity-reader S6   # 边界外 -> unknown

    # 开新的一天并在 4 份预算内揭标
    python3 -m verifier_booth reset-day 2026-12-03
    python3 -m verifier_booth run-plan S0 S1 S2 S3 S4 --commission prereg
    python3 -m verifier_booth report

    # 通知裁决与展箱
    python3 -m verifier_booth notices
    python3 -m verifier_booth decide N-early     # 只验作者的早到通知
    python3 -m verifier_booth decide N-late      # 兼验内容与区域的迟到展报
    python3 -m verifier_booth case
    python3 -m verifier_booth gate closed

    # 导入一份稍不同的合成样表重做一轮（两个插件其实同看身份）
    python3 -m verifier_booth import-table examples/branch-local-table-c.json
    python3 -m verifier_booth use-table vendor-table-a

    # 完整开馆日叙事（不落盘）：五章覆盖整轮设计、预算争夺、
    # 去掉完整性试验、总公告拒收、备用样表重做
    python3 -m verifier_booth demo

所有命令输出 JSON；持久化状态默认写入 `booth_state.json`，可用 `--state` 改位置。

### 内置合成档（主样表 vendor-table-a）

| 样件 | 与对照 S0 的差异 | 身份 | 完整性 | 区域 |
| --- | --- | --- | --- | --- |
| S0 | 对照 | 真 | 真 | 真 |
| S1 | 仅身份变（外来签名指纹） | 假 | 真 | 真 |
| S2 | 仅内容换过 | 真 | 假 | 真 |
| S3 | 仅工位越界 | 真 | 真 | 假 |
| S4 | 身份与内容同时变（双突变） | 假 | 假 | 真 |
| S5 | 第二作者的全新合格样件 | 真 | 真 | 真 |
| S6 | 目录在册但供应商样表未收录 | 真 | 真 | 真（存根只能答 unknown） |

主样表中 `identity-reader` 独测身份，`content-guard` 独测完整性与区域；
备用样表 `vendor-table-b`（及导入示例 `branch-local-table-c`）里两个插件都只
对身份反应，同一轮实验会得出完整性/区域无独立证据的结论。

### 测试

    python3 -m unittest discover -s tests -v
