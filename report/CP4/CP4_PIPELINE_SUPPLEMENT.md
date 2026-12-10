# CP4｜MIN 五級管線架構補充設計

## 1. 目的與課程依據

將本組 CP1–CP3 定義、並由 CP4 單週期正式版沿用的有號 MIN，延伸為具有明確資料與控制邊界的五級 RV32I 教學架構。本文件供架構分析與設計級驗證。CP4 原有單週期版本仍是正式基準。

W11 涉及單週期處理器與控制，W12 要求自訂指令的 datapath 圖及簡短說明（既有課程平台紀錄）。官方行事曆將 CP4 排在 datapath 整合、CP5 排在 Pipeline 基礎、CP6 排在 Hazard、Forwarding、Stall 與 Bubble。期中後說明模板要求分析五級行為、功能單元重用、時脈週期、MEM、rd 寫回、控制與 critical path。公開資料支持本補充設計，未建立五級實作為 CP4 交付義務。CP5 的模擬器實作與 CP6 的 hazard 主題屬後續階段。

## 2. 架構語意與編碼

`rd = signed(rs1) < signed(rs2) ? rs1 : rs2`。來源與結果為 32 位元，輸出保留被選來源的原始位元。相等時選 rs2。rd 可與任一來源相同，運算取得該指令應讀取的舊值。x0 讀值固定為 0，待寫 rd 為 x0 時抑制寫入。

| 配置 | opcode [6:0] | funct3 [14:12] | funct7 [31:25] |
|---|---|---|---|
| 本組歷史 MIN | 0001011 | 000 | 0000000 |
| 官方 MIN | 0001011 | 010 | 0000000 |
| 官方 THRESHOLD | 0001011 | 000 | 0000000 |

歷史解碼條件為 `(instr & 0xFE00707F) == 0x0000000B`。rs1 為 [19:15]、rs2 為 [24:20]、rd 為 [11:7]。例如 `min x10,x10,x11` 在本組配置為 `0x00B5050B`，官方 MIN 同一組索引為 `0x00B5250B`。本組歷史指令字與官方 THRESHOLD 完全碰撞，共用解碼器在單一配置下無法區分兩種語意。本設計保留歷史編碼，與官方配置不相容，且無法與官方 THRESHOLD 共用同一套解碼。現有證據未能核實官方例外。

## 3. 五級執行路徑

| 級 | MIN 行為 |
|---|---|
| IF | PC 讀取 32 位指令，平行計算 PC+4。Next-PC MUX 預設選 PC+4，較舊 EX 轉向可覆寫。IF/ID 捕捉指令、PC、PC+4。 |
| ID | 解出欄位、完整比對歷史編碼、讀兩個來源並產生主控。ID/EX 鎖存 operands、索引、rd 與控制。 |
| EX | 必要時轉送 A/B，ALUSrc 選 B，ALU Control 選 MIN。signed LT 驅動 32 位 MUX，將 A 或 B 作為 ALUResult。 |
| MEM | MemRead=0、MemWrite=0。Data Memory 閒置。EX/MEM 的 ALUResult、rd 和 WB 控制經 MEM 送入 MEM/WB，維持級序與固定完成位置。 |
| WB | ResultSrc=00 選 ALUResult。valid、RegWrite、rd≠0 共同許可 Register File 更新。回寫資料也供 MEM/WB 轉送。 |

算術在 EX 完成，MEM 是結果傳送，WB 產生架構暫存器效果。本模型約定所有有效指令至 WB 依序退休，寫 x0 與分支仍有退休事件。

<!-- page -->

## 圖 1｜完整資料路徑

![圖 1。五級 MIN 資料路徑](figures/MIN_FIVE_STAGE_DATAPATH.svg)

青色為有效資料，紫色為控制或轉送，灰色為未使用或無效，橘色為停滯或清除。圖 1 以資料束表示跨級傳遞，圖 2 展開欄位。R 為 EX 至 IF 的轉向介面，W 為 WB 至 Register File 的回寫介面。寬度標記以 bit 為單位。

## 4. 管線暫存器

| 邊界 | 資料與控制欄位 | 後級用途與 MIN 閒置欄位 |
|---|---|---|
| IF/ID | instr、PC、PC+4 各 32，valid 1 | ID 解碼指令。PC、PC+4 供分支、跳躍目標與 link 傳送，MIN 閒置。rd 位於 instr 內。 |
| ID/EX | A、B、PC、PC+4、imm 各 32，rs1、rs2、rd 各 5，valid 1。ALUOp、ALUSrc、Branch、Jump、MemRead、MemWrite、ResultSrc、RegWrite。 | EX 用來源索引轉送，用 A/B 運算。PC、PC+4、imm 對 MIN 閒置。rd、記憶體控制和 WB 控制繼續傳遞。基底若支援 JALR 或多種 branch，另需 EX 目標基底及分支類型，MIN 不使用。 |
| EX/MEM | ALUResult、store data、PC+4 各 32，rd 5，valid 1。MemRead、MemWrite、ResultSrc、RegWrite。 | MEM 使用記憶體控制，MIN 兩者關閉。store data 為 store 使用，PC+4 為 link 使用。MIN 鎖存 ALUResult、rd 和 WB 控制。 |
| MEM/WB | ALUResult、read data、PC+4 各 32，rd 5，valid 1。ResultSrc、RegWrite。 | WB 選 ALUResult、read data 或 PC+4。MIN 僅選 ALUResult。rd、有效與寫回控制同拍到達。 |

valid=0 表示 bubble，其餘 payload 不影響架構狀態。旁路與副作用都需 valid。軟體模型以空槽表達無效，且只保存所模擬指令所需欄位。模型的 PC 標籤保留到 WB 供退休追蹤。

<!-- page -->

## 圖 2｜管線暫存器與控制傳遞

![圖 2。管線暫存器與控制傳遞](figures/MIN_PIPELINE_CONTROL.svg)

## 5. 控制訊號、時序與驗證

### 5.1 控制訊號

| 訊號 | MIN | 來源、傳遞與消耗 |
|---|---|---|
| RegWrite | 1 | ID 主控。經 ID/EX、EX/MEM、MEM/WB，供轉送資格與 WB 寫入閘。 |
| ALUSrc | 0 | ID 主控。經 ID/EX 供 EX Operand MUX，選已轉送的 B。 |
| MemRead、MemWrite | 0、0 | ID 主控。經 ID/EX、EX/MEM，MEM 消耗。MemRead 亦供 load-use 判斷。 |
| ResultSrc | 00 | ID 主控。經 ID/EX、EX/MEM、MEM/WB。00=ALU、01=Data Memory、10=PC+4。 |
| Branch、Jump | 0、0 | ID 主控。經 ID/EX，在 EX 與有效條件一起解析。 |
| PCSrc／redirect | 0 | EX 局部衍生 `valid ∧ (Jump ∨ (Branch ∧ Taken))`，同拍回送 IF 與清除控制。較舊指令仍可使全域 redirect 為 1。 |
| ALUOp | CUSTOM_MIN | ID 主控新增符號類別，經 ID/EX 供 EX ALU decoder。 |
| ALUControl | MIN | EX ALU decoder 新增選項，EX 本地消耗。 |
| RF_WE | 視 rd 及 valid | WB 局部衍生 `valid && RegWrite && rd != 0`。 |

布林控制各 1 位，ResultSrc 2 位。ALUOp 與 ALUControl 為符號，位寬由實體控制編碼決定。主控擴充完整 MIN 欄位匹配，ALU decoder 擴充 MIN 運算選項，既有分支、記憶體與寫回介面沿用。

<!-- page -->

## 圖 3｜EX 運算細部

![圖 3。EX 運算細部與轉送介面](figures/MIN_PIPELINE_EX_DETAIL.svg)

### 5.2 硬體重用與時序路徑

沿用 PC、取指、Register File、一般暫存器運算元選擇、管線暫存器、ALUResult 經 MEM 的路徑與 WB MUX。若既有 SLT 暴露正確的 signed LT，直接重用條件。若無可用條件，補有號比較器。兩值符號不同時負值較小，符號相同時可用無號順序比較。截斷減法的符號位在跨符號溢位時可能錯誤。

MIN 額外需要一個 32 位 2:1 MUX，依 LT 選 A 或 ALUB，並擴充 ALU result selector。比較與選值同在 EX 內；架構提案維持單次 EX、既有記憶體使能及既有 WB 路徑。無額外級、專用多週期功能單元、專用記憶體操作或新寫回路徑。

基底 ADD 的代表路徑為管線暫存器 clock-to-Q → forwarding MUX → 運算元選擇 → 加法器 → ALU 結果選擇 → EX/MEM setup。MIN 對應路徑改為有號比較 → 被選 operand MUX → ALU 結果選擇。資料亦由 operands 直接進入選值 MUX，須與 LT 控制到達時間一併考量。若比較沿用減法器，carry/overflow 修正及額外 MUX 可能增加 EX 延遲。若 EX 超過其他級與控制回授路徑，時脈週期須相應放寬，即使總級數維持五級。此為組合路徑推論，沒有合成、布局繞線、延遲、面積、功耗或頻率量測。

<!-- page -->

## 圖 4｜週期與 hazard 範例

![圖 4。獨立、相依、停滯與清除](figures/MIN_PIPELINE_TIMING.svg)

### 5.3 週期分析

每列從指定起始週期逐拍列出。MEM 與 WB 仍會處理有效 MIN。記憶體分離且固定單拍，分支在 EX 解析，順序取指，WB 先於同拍 ID 讀取可見。理論時序如下。

| 情境 | 指令與逐拍級序 | 完成與代價 |
|---|---|---|
| 單一 MIN | c1–5：IF ID EX MEM WB | c5。含填充與排空。 |
| 三條獨立 MIN | 第 1／2／3 條各於 c1／c2／c3 開始，依序 IF ID EX MEM WB | c5、c6、c7。 |
| ADD → MIN | ADD c1–5：IF ID EX MEM WB。MIN c2–6：IF ID EX MEM WB | c4 EX/MEM → EX。 |
| MIN → ADD | MIN c1–5：IF ID EX MEM WB。ADD c2–6：IF ID EX MEM WB | c4 EX/MEM → EX。 |
| MIN → 相依 MIN | 前者 c1–5：IF ID EX MEM WB。後者 c2–6：IF ID EX MEM WB | c4 EX/MEM → EX。 |
| LW → 相依 MIN | LW c1–5：IF ID EX MEM WB。MIN c2–7：IF ID HOLD EX MEM WB | c4 EX bubble，c5 MEM/WB → EX。 |
| MIN 寫 x0 | MIN c1–5：IF ID EX MEM WB。讀 x0 的 MIN c2–6：IF ID EX MEM WB | c5 退休且抑制寫入，沒有 x0 轉送。 |
| 已取分支之後的 MIN | BEQ c1–5：IF ID EX MEM WB。錯路 MIN c2 IF、c3 ID 清除；c3 錯路 IF 丟棄。目標 c4–8：IF ID EX MEM WB | c3 EX 轉向，錯路兩槽失效。 |

隔離指令從 IF 到 WB 經五級。N 條獨立且無中斷指令理論上用 N+4 拍，填滿後可每拍完成一條。這是理想模型的 latency 與 throughput 分析，與實體模擬器的效能量測分開。

<!-- page -->

### 5.4 Hazard 與模型範圍

MIN 的 RAW hazard 與一般雙來源暫存器 ALU 指令相同。逐一檢查實際讀取的來源。候選須 valid、RegWrite=1、rd≠0 且 rd 等於來源。優先採用 EX/MEM 中較新的已就緒結果。LW 的 EX/MEM ALUResult 是有效位址，載入值要等到 MEM/WB；MEM/WB 轉送架構寫回值（含載入資料）。若較新的相符 LW 尚未就緒，保持 PC 與 IF/ID 一拍，向 ID/EX 插入 bubble，禁止採用較舊的匹配值。模型用 None 表示無效槽，並在 EX 轉送入口以斷言檢查 interlock。生產者 WB 同拍進 ID 時，ID 可讀更新後的值。EX taken redirect 優先，清除兩槽較年輕工作，較舊指令照常前進。MIN 自身沒有控制轉向。

參考模型只包含 MIN、ADD、LW、BEQ，採順序發射、對齊字取指與測試提供的固定資料記憶體。支援這些驗證所需的有限 forwarding、stall、flush。資料記憶體無 store，未建模 cache、變動延遲、跳躍、完整 RV32I、例外、CSR、interrupt 或 RTL 時序。圖與暫存器規格呈現一般教學架構介面，軟體模型只實作測試範圍。後續 CP6 的完整子系統不在此實作範圍。

### 5.5 設計級驗證

執行公開驗證的管線套件，七個測試方法均通過。包含 81 組邊界 operand pairs、10,000 組 seed 0x5A 隨機 operand pairs、32,768 組暫存器欄位排列、17 組固定欄位單位元變異、12 組有預期週期與事件的情境，以及獨立的暫存器／bubble／flush 逐拍檢查。另以 seed 0x20265A 驗證 500 個各含 32 個程式位置的程式，實際退休數隨分支而異。

MIN 實作以符號位與無號順序判斷，參考使用 Python signed unpack 加上 min。循序模型直接解讀抽象指令，與管線模型比較全部 32 個暫存器、最終 PC 與依序退休 PC，並以執行前獨立的字典快照核對記憶體。隔離負對照確認原地修改可被偵測。SVG 幾何檢查通過 57 條有向連線與 5 處隔離交叉，並核對機器可讀規格。軟體驗證的結論限於此模型及測資。

公開驗證說明見 [verification/README.md](verification/README.md)。在正式交付目錄執行 `python -I -B verification/run_verification.py`，可重跑軟體模型功能測試與 SVG 結構檢查。渲染像素檢查另行執行，相關紀錄屬未隨附的內部驗證資料。費曼說明及 5 Whys 見單週期主報告 §7。

### 5.6 技術來源

- 官方課程快照 `46c099c29b5bc51fe7b33edc4db2b33c392ac9b1`，README 行事曆 L126–132 與五級問題 L144–166。 [課程 README](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/README.md#L126-L166)
- 同版 HOMEWORK L226–230、統一編碼表 L1–7，以及後續 CP5 指南 L1–25。另參照既有課程平台 W11 與 W12 紀錄，以及本組 CP1–CP3 規格與經獨立設計級技術審查的 CP4 單週期報告。該審查涵蓋歷史編碼下的設計、軟體模型測試及工程圖。 [MIN 規格](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/HOMEWORK.md#L226-L230) · [官方編碼](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/before-mid-term/custom0_encoding_plan.csv#L1-L7) · [CP5 指南](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/top2_4_demo/ripes/ASSIGNMENT.md#L1-L25)
- RV32I 的暫存器、指令格式、比較與分支語意。 [RISC-V RV32I 規格](https://docs.riscv.org/reference/isa/unpriv/rv32.html)

## 6. AI 使用說明

- 學生貢獻：學生在初次審閱時對部分走線、接點及箭頭提出疑問，請 AI 查證並修正已證實的缺陷，並親自檢視修訂後的兩份報告與六張圖。學生確認認同 MIN 資料路徑、ALU、控制訊號與五級管線設計，完成技術理解檢視，並閱讀及理解軟體模型驗證結果與適用範圍。學生確認了解歷史與官方配置的差異，為維持既有實作的一致性，決定沿用歷史編碼。ChatGPT 建議以 −7 與 −12 為輸入。學生判定 LT、選擇端及預期結果，並親自在 VS Code 將這組例子加入單週期 Markdown 報告的執行例表。
- AI 協作：開發時，OpenAI Codex 協助來源查核及管線設計，產製圖面、報告、軟體模型及測試。ChatGPT 在單週期設計階段協助檢視架構、控制、圖文與驗證方法。修訂時，Codex 詳查圖面錯誤、實際修改檔案、重製圖面及報告，並執行自動化驗證。另一個 Codex 工作階段曾獨立執行設計級技術審查，核對歷史編碼下的架構、軟體模型及圖面。模型結果僅適用於所列指令與測資，未涵蓋 RTL 或實體驗證。圖面缺陷的確認與實際修復由 Codex 進行。費曼說明及 5 Whys 依學生的檢查歷程與引導問答整理，包含 AI 協助的文字與技術驗證。 [課程 AI 揭露規定 §7.3](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/HOMEWORK.md#L415-L423)
