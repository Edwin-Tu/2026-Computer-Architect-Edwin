# CP4 MIN RTL 工程補充

## 1. 目標與範圍

此補充將既有 CP4 資料路徑設計落實為 32 位組合執行子系統，支援歷史 MIN、RV32I ADD 與 SLT。交付包含可重建 RTL、獨立參考模型、初步合成與 VCD 工程證據。

## 2. 與既有 CP4 的關係

原單週期報告及五級管線補充保留。原七套公開驗證包含 224,714 項單週期行為及結構檢查，零失敗，另有九項代表性例檢查。原五級管線是軟體模型。

## 3. RTL 執行子系統

介面接收指令、valid、PC 及外部提供的 A／B 運算元。抽取 rs1、rs2、rd，產生 ALU 控制、ALU 結果、有效寫回許可及 PC+4。暫存器檔、取指、資料記憶體、PC 狀態與五級管線均在介面之外。x0 來源值由外部供應。

![圖 1　已驗證的執行子系統](figures/cp4_execution_architecture.png)

<!-- pagebreak -->

## 4. 編碼與控制

歷史 MIN 固定欄位為 `opcode=0001011`、`funct3=000`、`funct7=0000000`，mask 為 `0xFE00707F`，match 為 `0x0000000B`。歷史 MIN 指令字 `0x00B5050B` 與官方 THRESHOLD 完全重疊，兩者無法由此配置區分。官方 MIN 用 `funct3=010`，同暫存器範例 `0x00B5250B` 被本歷史配置拒絕。無可核實的教師例外。

來源說明：歷史配置可由本專案 CP4 的原始模型與本補充核對。現有核准 CP3 文件記載當時功能欄位尚未分配，因此原報告所述的 CP3 功能碼歸屬仍待固定版本佐證。

| 輸出 | 歷史 MIN 設定 | 作用 |
|---|---|---|
| RegWrite／寫回 | 1／valid 且 rd 非零 | 寫回資格排除 x0 及無效交易 |
| ALUSrc／ResultSrc | 0／00 | 外部暫存器運算元，ALU 結果路徑 |
| ALUOp／ALUControl | CUSTOM_MIN 10／MIN 11 | 選擇 MIN 組合結果 |
| 記憶體與控制轉移 | MemRead、MemWrite、Branch、Jump、PCSrc 均為 0 | 無記憶體或分支副作用，PC+4 取低 32 位 |

## 5. 比較器與 ALU

有號 LT 等於減法結果的符號位 XOR 有號減法溢位。MIN 採 `LT ? A : B`，相等時 LT=0 而選 B；僅從等值的結果位元無法區分來源端。SLT 將同一 LT 零延伸成 32 位，ADD 回傳加總的低 32 位。實際寫入許可為 `valid && RegWrite && (rd != 0)`。不支援的指令使 RegWrite 和寫回許可為 0。

## 6. RTL 驗證

| 套件 | 唯一交易 | 結果 |
|---|---|---|
| opcode／funct3／funct7 | 131,072 | 全通過 |
| rs1／rs2／rd | 32,768 | 全通過 |
| 有號邊界 MIN／ADD／SLT | 507 | 全通過 |
| 三個種子的隨機差分 | 12,288 | 全通過 |

由 RTL 與測試台各自新建的 Icarus／Verilator 模擬程式各跑相同 **176,635** 筆，合計 **353,270** 次模擬，對 Python 有號整數 oracle 與彼此比對均無差異。每次交易比較 18 個欄位，合計 6,358,860 個欄位值，欄位比較與交易計數各自統計。五種功能變異皆成功編譯且被偵測。Yosys SAT 涵蓋 129 個自由二態輸入位元且無反例，另有六個可達見證。Icarus 七個 X/Z 選定案例另行執行。

<!-- pagebreak -->

## 7. 合成與比較器共享

同組 A 只支援 ADD／SLT，B 加入 MIN 並重用比較，C 加入 MIN 並分別寫出同式比較。各組固定運算位寬、端口及工具流程。六案通過映射前後 SAT 與定向模擬。

| 可比配置 | A | B | C | B、C 相對 A |
|---|---|---|---|---|
| 純 ALU | 337 | 479 | 479 | +142（42.14%） |
| 整合解碼／ALU／寫回 | 435 | 569 | 569 | +134（30.80%） |

單位是 Yosys generic cell。C 在優化前有兩份結構相同的比較邏輯，Yosys 合併後與 B 在同組的 cell 數相同。字級網表顯示同一位元驅動 SLT LSB 與 MIN MUX；映射後的 LT 節點分析也觀察到兩條結果路徑。新增成本包含選值及結果選擇，整合版也涵蓋指令解碼。統計不提供實體面積、時序、頻率或功耗。

## 8. MIN 與 MAC

MIN 用有號比較選取原運算元，讀兩個邏輯來源，無累加相依。教師 scalar MAC 為 `rd = rd + rs1 × rs2`，低 32 位回繞，舊 rd 是第三個邏輯讀來源。MAC 涉及乘法與加法或融合乘加，接入 ALU 時也要選擇累加來源與結果。未分級的乘加路徑可能有不同時序壓力，實際效果取決於宿主、資源與時序約束。比較限於定性分析。

來源　[教師 MAC v2 README 第 8 至 35、50 至 66、150 至 158 行](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/mac_demo/mac_demo_v2/README.md#L8-L35)。
官方編碼　[教師分配表第 1 至 7 行](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/before-mid-term/custom0_encoding_plan.csv#L1-L7)。
標準指令　[RV32I Base Integer Instruction Set](https://docs.riscv.org/reference/isa/unpriv/rv32.html)。

<!-- pagebreak -->

## 9. VCD 波形

正式包保留一份[標準 VCD](results/wave-a.vcd)，含 11 個案例與 13 條繪圖信號。重播會用 Icarus 生成兩份新 VCD 並比對。時間軸為組合刺激的模擬時間。MIN 選值和 SLT 輸出可由 LT 追查。rd=x0、無效及官方 MIN 均抑制有效寫回，PC 為 FFFFFFFC 時 PC+4 回繞為零。

![圖 2　MIN、SLT 與 ADD](figures/cp4_waveform_min_alu.png)

![圖 3　寫回抑制與 PC+4](figures/cp4_waveform_writeback_pc.png)

<!-- pagebreak -->

## 10. 限制與重現

入口需要 Python 3.11、現有 OSS CAD Suite、C++20 編譯器、Matplotlib 與 Pillow。實測 Icarus 14.0 devel、Verilator 5.053 devel、Yosys 0.69+274 及 MinGW GCC 14.2.0。兩項 C++ 標準輸出與標準錯誤的檔案描述元巨集重定義來自套件 runtime 與 MinGW 標頭，本輪結果無差異。詳見 [RTL 重現說明](README.md)。

```text
python -I -B reproduce.py --suite <OSS-CAD-root> --gxx <g++.exe> --out <output-dir>
```

寫回許可只表示這筆結果可以提交。宿主負責將寫回資料更新至架構狀態。二態 SAT 與選定四態案例各有驗證邊界。組合波形與通用合成數據無法量出處理器 latency、頻率、面積或功耗。

## 11. AI 協助與學生貢獻

2026 年 12 月，OpenAI Codex 協助核對核准來源、撰寫隔離 RTL 及驗證、產生合成與波形證據、編寫與核對本候選。採用既有有號比較及寫回規則，保留歷史編碼。正式包排除了另外增加管線或 MAC RTL 的範圍、私有診斷及建置快取。Codex 協助整合問答摘要及修正圖面與文件，並在隔離副本重新執行原 CP4 模型、雙模擬器、變異、SAT 與綜合驗證。

原 CP4 主報告第 6 節保留學生對走線、接點與方向的審閱、保留歷史編碼的決策，以及學生自行加入的 −7、−12 例。此補充未確認學生手寫新增 RTL，或已審閱、實作、驗證本次候選。學生在 AI 輔助問答中提供回應，複習有號比較、寫回控制、指令編碼、驗證及硬體範圍。ChatGPT 提供提問、技術解釋及修正，Codex 協助文件整合及自動化驗證。

補充期間依核准來源清單追溯工程資產。初期保全掃描曾對混合來源封存做位元雜湊，後續以逐檔白名單重驗技術結論。本報告的來源聲明限於可追溯之資料及本期操作。

